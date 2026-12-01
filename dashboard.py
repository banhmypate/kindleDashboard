#!/usr/bin/env python3
"""Tạo ảnh dashboard (thời tiết + tin tức) cho màn hình Kindle.

Chạy một lần:      python dashboard.py
Chạy dạng máy chủ: python dashboard.py --serve      (tự cập nhật và phát ảnh qua HTTP)
Xem thử, không mạng: python dashboard.py --demo

Cần: Python 3.8+ và Pillow (pip install pillow). Thời tiết lấy từ Open-Meteo (không cần khóa API).
"""
import argparse, json, math, os, socket, threading, time
import urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw, ImageFont

DEVICES = {"pw2": (758, 1024), "pw3": (1072, 1448), "basic": (600, 800)}
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

FONT_R = ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]
FONT_B = ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]

# Mã thời tiết WMO -> (mô tả, biểu tượng)
WMO = {0: ("Trời quang", "sun"), 1: ("Ít mây", "partly"), 2: ("Mây rải rác", "partly"),
       3: ("Nhiều mây", "cloud"), 45: ("Sương mù", "fog"), 48: ("Sương mù", "fog"),
       51: ("Mưa phùn nhẹ", "rain"), 53: ("Mưa phùn", "rain"), 55: ("Mưa phùn dày", "rain"),
       56: ("Mưa phùn lạnh", "rain"), 57: ("Mưa phùn lạnh", "rain"),
       61: ("Mưa nhẹ", "rain"), 63: ("Mưa vừa", "rain"), 65: ("Mưa to", "rain"),
       66: ("Mưa lạnh", "rain"), 67: ("Mưa lạnh", "rain"),
       71: ("Tuyết nhẹ", "snow"), 73: ("Tuyết", "snow"), 75: ("Tuyết dày", "snow"), 77: ("Tuyết hạt", "snow"),
       80: ("Mưa rào nhẹ", "rain"), 81: ("Mưa rào", "rain"), 82: ("Mưa rào mạnh", "rain"),
       85: ("Mưa tuyết", "snow"), 86: ("Mưa tuyết lớn", "snow"),
       95: ("Dông", "storm"), 96: ("Dông, mưa đá", "storm"), 99: ("Dông, mưa đá lớn", "storm")}


def wmo(code):
    return WMO.get(code, ("Không rõ", "cloud"))


def font(size, bold=False):
    for p in (FONT_B if bold else FONT_R):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kindle-dash/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


# ---------------------------------------------------------------- dữ liệu
def fetch_weather(cfg):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
           "&hourly=temperature_2m,precipitation_probability"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&timezone=auto&forecast_days=5") % (cfg["lat"], cfg["lon"])
    return json.loads(http_get(url))


def fetch_news(cfg):
    if not cfg["rss"]:
        return []
    try:
        root = ET.fromstring(http_get(cfg["rss"]))
        titles = [i.findtext("title", "").strip() for i in root.iter("item")]
        return [t for t in titles if t][:cfg["headlines"]]
    except Exception as e:
        print("Không lấy được tin tức:", e)
        return []


def demo_data():
    hours = [round(27 + 6 * math.sin((h - 9) / 24 * 2 * math.pi), 1) for h in range(24)]
    pops = [10, 10, 10, 15, 20, 20, 25, 30, 30, 35, 40, 50, 60, 60, 55, 50, 40, 30, 25, 20, 20, 15, 10, 10]
    base = datetime.now()
    return {"utc_offset_seconds": 25200,
            "current": {"temperature_2m": 27.3, "apparent_temperature": 30.1, "relative_humidity_2m": 78,
                        "weather_code": 2, "wind_speed_10m": 11.5},
            "hourly": {"temperature_2m": hours, "precipitation_probability": pops},
            "daily": {"time": [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)],
                      "weather_code": [2, 61, 63, 3, 0],
                      "temperature_2m_max": [31, 29, 28, 30, 32],
                      "temperature_2m_min": [23, 22, 21, 22, 24],
                      "precipitation_probability_max": [40, 70, 80, 30, 10]}}


DEMO_NEWS = ["Đây là dòng tin mẫu số một, dùng để xem trước cách ngắt dòng trên màn hình Kindle",
             "Tin mẫu thứ hai ngắn hơn", "Tin mẫu thứ ba, đủ dài để xuống dòng và kiểm tra việc cắt bớt chữ ở cuối",
             "Tin mẫu thứ tư", "Tin mẫu thứ năm"]


# ---------------------------------------------------------------- vẽ
def draw_icon(d, cx, cy, r, kind, ink=0):
    w = max(2, int(r / 8))

    def sun(x, y, rr):
        d.ellipse([x - rr * .5, y - rr * .5, x + rr * .5, y + rr * .5], outline=ink, width=w)
        for i in range(8):
            a = i * math.pi / 4
            d.line([x + math.cos(a) * rr * .72, y + math.sin(a) * rr * .72,
                    x + math.cos(a) * rr * .98, y + math.sin(a) * rr * .98], fill=ink, width=w)

    def cloud(x, y, rr):
        parts = [(x - rr * .35, y + rr * .1, rr * .3), (x, y - rr * .1, rr * .4), (x + rr * .4, y + rr * .12, rr * .28)]
        for px, py, pr in parts:
            d.ellipse([px - pr - w, py - pr - w, px + pr + w, py + pr + w], fill=ink)
        d.rectangle([x - rr * .35, y + rr * .1, x + rr * .4, y + rr * .4 + w], fill=ink)
        for px, py, pr in parts:
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=255)
        d.rectangle([x - rr * .35, y + rr * .1, x + rr * .4, y + rr * .4], fill=255)

    if kind == "sun":
        sun(cx, cy, r)
    elif kind == "partly":
        sun(cx + r * .25, cy - r * .25, r * .8)
        cloud(cx - r * .1, cy + r * .1, r * .9)
    elif kind == "cloud":
        cloud(cx, cy, r)
    elif kind == "fog":
        for i in range(3):
            y = cy - r * .3 + i * r * .3
            d.line([cx - r * .6, y, cx + r * .6, y], fill=ink, width=w)
    else:
        cloud(cx, cy - r * .2, r)
        if kind == "rain":
            for i in range(3):
                x = cx - r * .35 + i * r * .35
                d.line([x, cy + r * .35, x - r * .12, cy + r * .7], fill=ink, width=w)
        elif kind == "snow":
            for i in range(3):
                x = cx - r * .35 + i * r * .35
                d.ellipse([x - w, cy + r * .5 - w, x + w, cy + r * .5 + w], fill=ink)
        elif kind == "storm":
            d.line([cx + r * .05, cy + r * .3, cx - r * .15, cy + r * .55, cx + r * .1, cy + r * .55,
                    cx - r * .1, cy + r * .85], fill=ink, width=w)


def text_right(d, xr, y, text, f, fill=0):
    d.text((xr - d.textlength(text, font=f), y), text, font=f, fill=fill)


def text_center(d, xc, y, text, f, fill=0):
    d.text((xc - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


def wrap(d, text, f, maxw, maxlines):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if d.textlength(t, font=f) > maxw and cur:
            lines.append(cur)
            cur = word
        else:
            cur = t
    if cur:
        lines.append(cur)
    if len(lines) > maxlines:
        lines = lines[:maxlines]
        while d.textlength(lines[-1] + "…", font=f) > maxw and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines


def render(cfg, data, news):
    W, H = cfg["width"], cfg["height"]
    k = W / 758
    S = lambda v: int(v * k)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    now = datetime.now(timezone(timedelta(seconds=data.get("utc_offset_seconds", 25200))))
    m = S(36)

    # Đầu trang
    d.text((m, S(22)), "%s, %s" % (WEEKDAYS[now.weekday()], now.strftime("%d/%m/%Y")), font=font(S(32), True), fill=0)
    d.text((m, S(64)), cfg["city"], font=font(S(20)), fill=90)
    text_right(d, W - m, S(70), "Cập nhật %s" % now.strftime("%H:%M"), font(S(18)), 90)
    d.line([m, S(100), W - m, S(100)], fill=0, width=2)

    # Hiện tại
    cur = data["current"]
    desc, kind = wmo(cur["weather_code"])
    draw_icon(d, m + S(62), S(195), S(62), kind)
    d.text((S(190), S(110)), "%.0f°" % cur["temperature_2m"], font=font(S(104), True), fill=0)
    d.text((S(190), S(228)), desc, font=font(S(26), True), fill=0)
    d.text((S(190), S(262)), "Cảm giác %.0f°   Ẩm %d%%   Gió %.0f km/h" % (
        cur["apparent_temperature"], cur["relative_humidity_2m"], cur["wind_speed_10m"]), font=font(S(19)), fill=70)

    # Biểu đồ nhiệt độ hôm nay (đường) và khả năng mưa (cột)
    d.text((m, S(312)), "Hôm nay theo giờ", font=font(S(22), True), fill=0)
    text_right(d, W - m, S(318), "đường: nhiệt độ, cột: khả năng mưa", font(S(15)), 110)
    temps = data["hourly"]["temperature_2m"][:24]
    pops = data["hourly"]["precipitation_probability"][:24]
    x0, x1, y0, y1 = m + S(20), W - m - S(20), S(368), S(468)
    lo, hi = min(temps), max(temps)
    span = max(hi - lo, 1)
    pts = [(x0 + (x1 - x0) * i / 23, y1 - (y1 - y0) * (t - lo) / span) for i, t in enumerate(temps)]
    bb, bw = S(516), (x1 - x0) / 24 * .6
    for i, p in enumerate(pops):
        x = x0 + (x1 - x0) * i / 23
        d.rectangle([x - bw / 2, bb - S(34) * p / 100, x + bw / 2, bb], fill=170)
    d.line(pts, fill=0, width=max(2, S(3)))
    h = now.hour
    d.ellipse([pts[h][0] - S(6), pts[h][1] - S(6), pts[h][0] + S(6), pts[h][1] + S(6)], fill=0)
    d.text((pts[temps.index(hi)][0] - S(14), pts[temps.index(hi)][1] - S(26)), "%.0f°" % hi, font=font(S(17)), fill=0)
    d.text((pts[temps.index(lo)][0] - S(14), pts[temps.index(lo)][1] + S(6)), "%.0f°" % lo, font=font(S(17)), fill=0)
    for hh in (0, 6, 12, 18, 23):
        text_center(d, x0 + (x1 - x0) * hh / 23, bb + S(6), "%dh" % hh, font(S(16)), 90)

    # 5 ngày tới
    d.line([m, S(556), W - m, S(556)], fill=170, width=1)
    dy = data["daily"]
    colw = (W - 2 * m) / 5
    for i in range(5):
        xc = m + colw * (i + .5)
        day = datetime.strptime(dy["time"][i], "%Y-%m-%d")
        label = "Hôm nay" if i == 0 else SHORT[day.weekday()]
        text_center(d, xc, S(572), label, font(S(20), True), 0)
        draw_icon(d, xc, S(642), S(30), wmo(dy["weather_code"][i])[1])
        text_center(d, xc, S(690), "%.0f° / %.0f°" % (dy["temperature_2m_max"][i], dy["temperature_2m_min"][i]), font(S(20)), 0)
        text_center(d, xc, S(720), "mưa %d%%" % dy["precipitation_probability_max"][i], font(S(16)), 100)

    # Tin tức
    if news:
        d.line([m, S(758), W - m, S(758)], fill=0, width=2)
        d.text((m, S(770)), "Tin mới", font=font(S(22), True), fill=0)
        y = S(806)
        f = font(S(19))
        for t in news:
            lines = wrap(d, t, f, W - 2 * m - S(16), 2)
            if y + S(25) * len(lines) > H - S(34):
                break
            d.ellipse([m, y + S(9), m + S(6), y + S(15)], fill=0)
            for ln in lines:
                d.text((m + S(16), y), ln, font=f, fill=0)
                y += S(25)
            y += S(8)
    text_center(d, W / 2, H - S(26), "Dữ liệu: Open-Meteo", font(S(14)), 140)
    return img


# ---------------------------------------------------------------- chạy
def build(cfg, out, demo=False):
    data = demo_data() if demo else fetch_weather(cfg)
    news = DEMO_NEWS[:cfg["headlines"]] if demo and cfg["rss"] else ([] if demo else fetch_news(cfg))
    img = render(cfg, data, news)
    tmp = out + ".tmp"
    img.save(tmp, format="PNG")
    os.replace(tmp, out)
    print("Đã tạo %s lúc %s" % (out, datetime.now().strftime("%H:%M:%S")))


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "IP-may-tinh"


def serve(cfg, out, port, interval, demo):
    def loop():
        while True:
            try:
                build(cfg, out, demo)
            except Exception as e:  # giữ ảnh cũ nếu lỗi mạng
                print("Lỗi cập nhật, giữ ảnh cũ:", e)
            time.sleep(interval)
    threading.Thread(target=loop, daemon=True).start()
    folder = os.path.dirname(os.path.abspath(out))
    handler = partial(SimpleHTTPRequestHandler, directory=folder)
    print("Kindle tải ảnh tại: http://%s:%d/%s  (cập nhật mỗi %d phút)" % (lan_ip(), port, os.path.basename(out), interval // 60))
    ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()


def main():
    ap = argparse.ArgumentParser(description="Tạo ảnh dashboard cho Kindle")
    ap.add_argument("--city", default="Hà Nội")
    ap.add_argument("--lat", type=float, default=21.0285)
    ap.add_argument("--lon", type=float, default=105.8542)
    ap.add_argument("--device", choices=DEVICES, default="pw2", help="pw2 (758x1024), pw3 (1072x1448), basic (600x800)")
    ap.add_argument("--rss", default="https://vnexpress.net/rss/tin-moi-nhat.rss", help="địa chỉ RSS, để trống để tắt tin tức")
    ap.add_argument("--headlines", type=int, default=5)
    ap.add_argument("--out", default="dashboard.png")
    ap.add_argument("--serve", action="store_true", help="chạy máy chủ HTTP và tự cập nhật")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--interval", type=int, default=1800, help="giây giữa hai lần cập nhật (mặc định 1800)")
    ap.add_argument("--demo", action="store_true", help="dùng dữ liệu mẫu, không cần mạng")
    a = ap.parse_args()
    cfg = dict(city=a.city, lat=a.lat, lon=a.lon, rss=a.rss, headlines=a.headlines,
               width=DEVICES[a.device][0], height=DEVICES[a.device][1])
    if a.serve:
        serve(cfg, a.out, a.port, a.interval, a.demo)
    else:
        build(cfg, a.out, a.demo)


if __name__ == "__main__":
    main()
