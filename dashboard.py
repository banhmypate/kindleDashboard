#!/usr/bin/env python3
"""Tạo ảnh dashboard (thời tiết, lịch âm và tin tức) cho màn hình Kindle.

Chạy một lần:      python dashboard.py
Chạy dạng máy chủ: python dashboard.py --serve      (tự cập nhật và phát ảnh qua HTTP)
Xem thử, không mạng: python dashboard.py --demo

Cần: Python 3.8+ và Pillow (pip install pillow). Thời tiết lấy từ Open-Meteo (không cần khóa API).
"""
import argparse, json, math, os, socket, threading, time
import urllib.request, xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw, ImageFont

DEVICES = {"pw2": (758, 1024), "pw3": (1072, 1448), "basic": (600, 800)}
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
SHORT_WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
NEWS_CATEGORIES = ("TIN THỜI SỰ", "TIN THẾ GIỚI", "TIN KHOA HỌC CÔNG NGHỆ")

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
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except HTTPError as e:
            if e.code not in (408, 429) and not 500 <= e.code < 600:
                raise
            error = e
        except (URLError, TimeoutError) as e:
            error = e

        if attempt == 2:
            raise error
        delay = 2 ** (attempt + 1)
        print("Lỗi kết nối, thử lại sau %d giây: %s" % (delay, error))
        time.sleep(delay)


# ---------------------------------------------------------------- dữ liệu
def fetch_weather(cfg):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min&forecast_days=4"
           "&timezone=auto") % (cfg["lat"], cfg["lon"])
    return json.loads(http_get(url))


def fetch_air_quality(cfg):
    url = ("https://air-quality-api.open-meteo.com/v1/air-quality?latitude=%s&longitude=%s"
           "&current=us_aqi,pm2_5,pm10&timezone=auto") % (cfg["lat"], cfg["lon"])
    try:
        current = json.loads(http_get(url))["current"]
        if any(current.get(key) is None for key in ("us_aqi", "pm2_5", "pm10")):
            print("Không lấy được chất lượng không khí: dữ liệu AQI hoặc bụi mịn không đầy đủ")
            return None
        return current
    except Exception as e:
        print("Không lấy được chất lượng không khí:", e)
        return None


def fetch_news(cfg):
    feeds = [feed.strip() for feed in cfg["rss"].split(",") if feed.strip()]
    categories = []
    for category, feed in zip(NEWS_CATEGORIES, feeds):
        try:
            root = ET.fromstring(http_get(feed))
            titles = [item.findtext("title", "").strip() for item in root.iter("item")]
            categories.append((category, [title for title in titles if title][:cfg["headlines"]]))
        except Exception as e:
            print("Không lấy được RSS %s: %s" % (feed, e))
            categories.append((category, []))
    categories.extend((category, []) for category in NEWS_CATEGORIES[len(categories):])
    return categories


def demo_data():
    today = datetime.now().date()
    return {"utc_offset_seconds": 25200,
            "current": {"temperature_2m": 27.3, "apparent_temperature": 30.1, "relative_humidity_2m": 78,
                        "weather_code": 2, "wind_speed_10m": 11.5},
            "daily": {"time": [(today + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(4)],
                      "weather_code": [2, 61, 3, 0],
                      "temperature_2m_max": [31, 29, 30, 32],
                      "temperature_2m_min": [23, 22, 22, 24]}}


DEMO_AIR = {"us_aqi": 42, "pm2_5": 10.2, "pm10": 18.4}
DEMO_NEWS = [
    ("TIN THỜI SỰ", ["Tin mẫu về sự kiện nổi bật trong ngày"]),
    ("TIN THẾ GIỚI", ["Tin mẫu về diễn biến quốc tế mới nhất"]),
    ("TIN KHOA HỌC CÔNG NGHỆ", ["Tin mẫu về công nghệ mới và xu hướng số"]),
]


def lunar_date(date, timezone_hours=7):
    """Trả về (ngày, tháng, năm âm, tháng nhuận) theo lịch âm Việt Nam."""
    def jd_from_date(day, month, year):
        a = (14 - month) // 12
        y = year + 4800 - a
        m = month + 12 * a - 3
        jd = day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
        if jd < 2299161:
            jd = day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
        return jd

    def new_moon(k):
        t = k / 1236.85
        t2, t3 = t * t, t * t * t
        dr = math.pi / 180
        jd = (2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3
              + 0.00033 * math.sin((166.56 + 132.87 * t - 0.009173 * t2) * dr))
        mean = (359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3) * dr
        anomaly = (306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3) * dr
        f = (21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3) * dr
        correction = ((0.1734 - 0.000393 * t) * math.sin(mean) + 0.0021 * math.sin(2 * mean)
                      - 0.4068 * math.sin(anomaly) + 0.0161 * math.sin(2 * anomaly)
                      - 0.0004 * math.sin(3 * anomaly) + 0.0104 * math.sin(2 * f)
                      - 0.0051 * math.sin(mean + anomaly) - 0.0074 * math.sin(mean - anomaly)
                      + 0.0004 * math.sin(2 * f + mean) - 0.0004 * math.sin(2 * f - mean)
                      - 0.0006 * math.sin(2 * f + anomaly) + 0.0010 * math.sin(2 * f - anomaly)
                      + 0.0005 * math.sin(2 * anomaly + mean))
        delta_t = 0.001 + 0.000839 * t + 0.0002261 * t2 - 0.00000845 * t3
        if t < -11:
            delta_t -= 0.000025 * t2
        return jd + correction - delta_t

    def new_moon_day(k):
        return int(new_moon(k) + 0.5 + timezone_hours / 24)

    def sun_longitude(day_number):
        t = (day_number - 0.5 - timezone_hours / 24 - 2451545.0) / 36525
        t2 = t * t
        dr = math.pi / 180
        mean = 357.52910 + 35999.05030 * t - 0.0001559 * t2 - 0.00000048 * t2 * t
        longitude = 280.46645 + 36000.76983 * t + 0.0003032 * t2
        omega = 125.04 - 1934.136 * t
        apparent = (longitude + (1.914600 - 0.004817 * t - 0.000014 * t2) * math.sin(mean * dr)
                    + (0.019993 - 0.000101 * t) * math.sin(2 * mean * dr)
                    + 0.000290 * math.sin(3 * mean * dr) - 0.00569
                    - 0.00478 * math.sin(omega * dr))
        return int(apparent / 30) % 12

    def month_11(year):
        k = int((jd_from_date(31, 12, year) - 2415021) / 29.530588853)
        day = new_moon_day(k)
        if sun_longitude(day) >= 9:
            day = new_moon_day(k - 1)
        return day

    def leap_month_offset(start):
        k = int((start - 2415021.076998695) / 29.530588853 + 0.5)
        previous, month = 0, 1
        arc = sun_longitude(new_moon_day(k + month))
        while arc != previous and month < 14:
            previous = arc
            month += 1
            arc = sun_longitude(new_moon_day(k + month))
        return month - 1

    day_number = jd_from_date(date.day, date.month, date.year)
    k = int((day_number - 2415021.076998695) / 29.530588853)
    start = new_moon_day(k + 1)
    if start > day_number:
        start = new_moon_day(k)
    a11, b11 = month_11(date.year), 0
    if a11 >= start:
        lunar_year, a11, b11 = date.year, month_11(date.year - 1), a11
    else:
        lunar_year, b11 = date.year + 1, month_11(date.year + 1)
    lunar_day = day_number - start + 1
    diff = int((start - a11) / 29)
    lunar_month, leap = diff + 11, 0
    if b11 - a11 > 365:
        leap_offset = leap_month_offset(a11)
        if diff >= leap_offset:
            lunar_month = diff + 10
            if diff == leap_offset:
                leap = 1
    if lunar_month > 12:
        lunar_month -= 12
    if lunar_month >= 11 and diff < 4:
        lunar_year -= 1
    return lunar_day, lunar_month, lunar_year, leap


def air_quality_label(aqi):
    if aqi <= 50:
        return "Tốt", "Không khí tốt, sinh hoạt ngoài trời bình thường."
    if aqi <= 100:
        return "Trung bình", "Người nhạy cảm nên hạn chế gắng sức ngoài trời."
    if aqi <= 150:
        return "Kém", "Nhóm nhạy cảm nên giảm thời gian ở ngoài trời."
    if aqi <= 200:
        return "Xấu", "Hạn chế hoạt động ngoài trời; đeo khẩu trang khi cần."
    if aqi <= 300:
        return "Rất xấu", "Tránh hoạt động ngoài trời, đóng cửa nếu có thể."
    return "Nguy hại", "Ở trong nhà và hạn chế tiếp xúc không khí ngoài trời."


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


def render(cfg, data, air, news):
    W, H = cfg["width"], cfg["height"]
    k = W / 758
    S = lambda v: int(v * k)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    now = datetime.now(timezone(timedelta(seconds=data.get("utc_offset_seconds", 25200))))
    m = S(36)

    # Ngày dương và âm lịch
    d.text((m, S(15)), "%s, %s" % (WEEKDAYS[now.weekday()], now.strftime("%d/%m/%Y")),
           font=font(S(28), True), fill=0)
    text_right(d, W - m, S(22), cfg["city"], font(S(20)), 90)
    lunar_day, lunar_month, lunar_year, is_leap = lunar_date(now)
    can = ["Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý"]
    chi = ["Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi"]
    year_name = can[(lunar_year + 6) % 10] + " " + chi[(lunar_year + 8) % 12]
    lunar_label = "Âm lịch: %d/%d%s (%s)" % (
        lunar_day, lunar_month, " nhuận" if is_leap else "", year_name)
    d.text((m, S(62)), lunar_label, font=font(S(19), True), fill=0)
    text_right(d, W - m, S(66), "Cập nhật %s" % now.strftime("%H:%M"), font(S(17)), 90)
    d.line([m, S(100), W - m, S(100)], fill=0, width=2)

    # Hiện tại
    cur = data["current"]
    desc, kind = wmo(cur["weather_code"])
    draw_icon(d, m + S(62), S(195), S(62), kind)
    d.text((S(190), S(110)), "%.0f°" % cur["temperature_2m"], font=font(S(96), True), fill=0)
    d.text((S(190), S(216)), desc, font=font(S(24), True), fill=0)
    d.text((m, S(276)), "Cảm giác %.0f°   Ẩm %d%%   Gió %.0f km/h" % (
        cur["apparent_temperature"], cur["relative_humidity_2m"], cur["wind_speed_10m"]),
        font=font(S(17)), fill=70)

    # Dự báo ba ngày tiếp theo
    forecast_x = S(445)
    d.line([S(425), S(112), S(425), S(294)], fill=170, width=1)
    d.text((forecast_x, S(116)), "3 NGÀY TỚI", font=font(S(18), True), fill=0)
    daily = data.get("daily", {})
    forecast_dates = daily.get("time", [])[1:4]
    for i, date_text in enumerate(forecast_dates):
        y = S(151 + i * 47)
        day = datetime.strptime(date_text, "%Y-%m-%d")
        day_label = "%s %s" % (SHORT_WEEKDAYS[day.weekday()], day.strftime("%d/%m"))
        draw_icon(d, S(463), y + S(14), S(17), wmo(daily["weather_code"][i + 1])[1])
        d.text((S(487), y), day_label, font=font(S(16), True), fill=0)
        text_right(d, W - m, y, "%.0f°/%.0f°" % (
            daily["temperature_2m_max"][i + 1], daily["temperature_2m_min"][i + 1]),
            font(S(16)), 70)
    if not forecast_dates:
        d.text((forecast_x, S(160)), "Chưa có dự báo", font=font(S(16)), fill=90)

    if air is None:
        d.text((m, S(316)), "Chất lượng không khí: chưa có dữ liệu", font=font(S(20), True), fill=0)
        d.text((m, S(346)), "Khuyến cáo: hiện chưa thể đánh giá chất lượng không khí.", font=font(S(18)), fill=70)
    else:
        aqi = air["us_aqi"]
        quality, advice = air_quality_label(aqi)
        d.text((m, S(316)), "Không khí: AQI %d - %s   PM2.5 %.1f   PM10 %.1f µg/m³" % (
            aqi, quality, air["pm2_5"], air["pm10"]), font=font(S(19), True), fill=0)
        advice_lines = wrap(d, "Khuyến cáo: " + advice, font(S(18)), W - 2 * m, 2)
        for i, line in enumerate(advice_lines):
            d.text((m, S(346) + i * S(24)), line, font=font(S(18)), fill=70)

    # Tin tức
    d.line([m, S(400), W - m, S(400)], fill=0, width=2)
    d.text((m, S(416)), "Tin mới", font=font(S(27), True), fill=0)
    y = S(460)
    category_font = font(S(17), True)
    headline_font = font(S(22))
    section_bottom = H - S(38)
    for index, (category, titles) in enumerate(news):
        remaining_sections = len(news) - index - 1
        d.line([m, y, W - m, y], fill=190, width=1)
        y += S(8)
        d.text((m, y), category, font=category_font, fill=85)
        y += S(23)
        titles = titles or ["Chưa có tin mới"]
        for title in titles:
            lines = wrap(d, title, headline_font, W - 2 * m - S(20), 2)
            item_height = S(26) * len(lines) + S(5)
            if y + item_height > section_bottom - remaining_sections * S(43):
                break
            for line in lines:
                d.text((m, y), line, font=headline_font, fill=0)
                y += S(26)
            y += S(5)

    text_center(d, W / 2, H - S(26), "Thời tiết & AQI: Open-Meteo  |  Tin: VnExpress", font(S(14)), 140)
    return img


# ---------------------------------------------------------------- chạy
def build(cfg, out, demo=False):
    data = demo_data() if demo else fetch_weather(cfg)
    air = DEMO_AIR if demo else fetch_air_quality(cfg)
    news = DEMO_NEWS if demo and cfg["rss"] else (
        [(category, []) for category in NEWS_CATEGORIES] if demo else fetch_news(cfg))
    img = render(cfg, data, air, news)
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
    ap.add_argument("--rss", default="https://vnexpress.net/rss/thoi-su.rss,https://vnexpress.net/rss/the-gioi.rss,https://vnexpress.net/rss/khoa-hoc-cong-nghe.rss",
                    help="địa chỉ RSS thời sự, thế giới, khoa học công nghệ (phân cách bằng dấu phẩy)")
    ap.add_argument("--headlines", type=int, default=1,
                    help="số tiêu đề lấy từ mỗi mục RSS (mặc định 1)")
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
