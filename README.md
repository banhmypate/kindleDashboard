# Dashboard Kindle tự cập nhật qua GitHub (chỉ hiện khi không đọc sách)

Cách hoạt động
- GitHub Actions lên lịch chạy mỗi 30 phút (phút 07 và 37 UTC), tạo `dashboard.png` và đăng lên GitHub Pages. Máy tính của bạn không cần bật. Lịch của GitHub là best effort, có thể bị trễ hoặc bỏ lượt; lỗi kết nối tạm thời sẽ được thử lại tối đa 3 lần.
- Dashboard hiển thị thời tiết hiện tại cùng dự báo 3 ngày tới, chỉ số AQI kèm khuyến cáo, ngày âm lịch cạnh ngày dương và tin tức; không vẽ biểu đồ.
- Tin tức chia thành ba mục: thời sự, thế giới và khoa học công nghệ, lấy từ RSS VnExpress. Có thể đổi các nguồn theo thứ tự bằng tham số `--rss`, ngăn cách nhiều địa chỉ bằng dấu phẩy.
- Kindle (đã jailbreak, có KUAL) chạy nền một script lắng nghe sự kiện của máy:
  - Khi bạn đánh thức Kindle, nó tải ảnh mới qua Wi-Fi.
  - Khi Kindle vào chế độ chờ (ngừng đọc, hết giờ hoặc bấm nút nguồn), nó vẽ dashboard lên màn hình E Ink.
- Giao diện Kindle vẫn chạy bình thường nên đọc sách không bị ảnh hưởng.

Chưa thử trên máy Kindle thật. Hãy làm đúng thứ tự và thử bằng "Test" trước.

## 1. Đưa lên GitHub
1. Tạo tài khoản GitHub, tạo kho mới (repository) công khai (Public), nhánh chính tên `main`.
2. Tải lên kho: `dashboard.py` và thư mục `.github/workflows/dashboard.yml` (giữ nguyên đường dẫn).
3. Sửa thành phố và tọa độ trong `dashboard.yml` (dòng `--city --lat --lon`).
4. Vào Settings, Pages, mục Source chọn "GitHub Actions".
5. Vào tab Actions, chọn "Update Kindle dashboard", bấm "Run workflow". Khi xong, mở `https://TENBAN.github.io/TENREPO/dashboard.png` bằng trình duyệt để xem ảnh.

Lưu ý: kho công khai nên ảnh ai biết địa chỉ cũng xem được. GitHub có thể tự tắt lịch chạy nếu kho không có hoạt động nào trong khoảng 60 ngày; khi đó vào tab Actions bật lại.

## 2. Cài lên Kindle (cần jailbreak và KUAL)
1. Chép `kindle/extensions/dashboard` vào thư mục `extensions` trên Kindle.
2. Mở `dashboard.conf` bằng trình soạn thảo giữ kết thúc dòng LF (Notepad++ hoặc VS Code), sửa `URL`.
3. Mở KUAL, Dashboard, "Test: fetch and show now". Thấy ảnh là tải và vẽ đều ổn (bấm Home để quay lại).
4. Chọn "Start (show when idle)". Sau đó cho Kindle vào chế độ chờ để xem dashboard.
5. "Stop" để tắt. Sau khi khởi động lại máy, cần bấm Start lại.

## Nếu có sự cố
- Không tải được ảnh: máy cũ có thể không xác minh được HTTPS. Script đã dùng `curl -k` nếu máy có curl; nếu máy chỉ có wget bản đơn giản thì cần cách khác (báo lại để chỉnh).
- Dashboard bị màn hình chờ của Kindle đè mất: tăng `DELAY` trong `dashboard.conf` (ví dụ 4 hoặc 6).
- Không có phản ứng khi vào chế độ chờ: tên sự kiện `goingToScreenSaver` có thể khác trên firmware của bạn; báo lại số firmware.
- Dữ liệu hiển thị là lúc bạn đánh thức máy gần nhất, vì máy ngủ thì không tải được.
- Chạy thử trên máy tính: `python dashboard.py --demo` hoặc `--serve`.
