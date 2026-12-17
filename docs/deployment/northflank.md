# Trạng thái triển khai Smart Homestay trên Northflank

Cập nhật ngày 18/12/2026. Tài liệu này ghi trạng thái hạ tầng đã chuẩn bị. Website production chưa được phát hành và hiện chưa có URL công khai.

## Hạ tầng đã có

- Team Northflank đang dùng gói Free và vùng Europe - West.
- Add-on `smarthomestay-postgres` đã chạy PostgreSQL 16. Bảng điều khiển hiển thị 0,2 vCPU, 512 MB RAM và ổ NVMe 6 GB.
- Secret Group `smarthomestay-production` đã tạo trong môi trường `Default`, dùng cho build và runtime.
- Secret Group đã liên kết với add-on PostgreSQL. Bí danh `DATABASE_URL` trỏ tới biến kết nối `POSTGRES_URI` do Northflank cấp.
- Secret Group đang giữ `APP_ENV=production`, múi giờ, các khóa ứng dụng ngẫu nhiên và khóa HMAC. Giá trị bí mật chỉ nằm trong Northflank, không ghi vào tài liệu hoặc mã nguồn.
- Chưa thêm thông tin xác thực SePay, VNPT, Zalo hoặc SMS vì chưa có thông tin tích hợp để cấu hình.

## Vì sao chưa tạo web service

1. Nhánh `main` của `ThuNgan216/SmartHomestay` chưa có `Dockerfile` và `start.sh` ở thư mục gốc. Hai tệp này hiện có trong `release_github`, nhưng thư mục đó chưa được đồng bộ lên GitHub.
2. Mã nguồn hiện tại chưa thể khởi động ở production. `app/config.py` chặn cấu hình adapter giả lập, còn `app/adapters/registry.py` vẫn nạp adapter giả lập và chủ động dừng khi môi trường không bật `/sandbox`.
3. Vì vậy, tạo một dịch vụ công khai lúc này sẽ dẫn tới build sai phiên bản hoặc ứng dụng dừng khi khởi động. Chưa có URL production để kiểm tra từ thiết bị ngoài mạng nội bộ.

## Điều kiện trước khi phát hành

- Đồng bộ đúng phiên bản mã nguồn hiện tại lên nhánh triển khai của GitHub, kèm `Dockerfile`, `start.sh`, migration và dependency cần thiết. Không đưa `.env`, cơ sở dữ liệu demo, ảnh giấy tờ hoặc khóa bí mật vào GitHub.
- Hoàn thiện và kiểm thử kho adapter production theo nhà cung cấp đã chọn. Không đặt nhãn provider là adapter thật nếu registry vẫn gọi adapter giả lập.
- Điền thông tin nhà cung cấp trực tiếp vào Secret Group trên Northflank. Không gửi API key hoặc mật khẩu qua chat.
- Giữ `DATABASE_URL` lấy từ add-on PostgreSQL 16. Khi dịch vụ khởi động, `start.sh` chạy `alembic upgrade head` trước, rồi chỉ tạo dữ liệu nền nếu cơ sở dữ liệu chưa có homestay.
- Tạo web service từ đúng nhánh và Dockerfile, gắn Secret Group, lắng nghe cổng `PORT` do nền tảng cấp và bật public port sau khi ứng dụng khởi động ổn định.
- Kiểm tra migration, log khởi động, health check, HTTPS, luồng đặt phòng và quyền truy cập từ điện thoại dùng mạng di động.

## Trạng thái hiện tại

| Hạng mục | Trạng thái |
| --- | --- |
| PostgreSQL 16 | Đã chạy trên Northflank |
| Secret Group production | Đã tạo và liên kết database |
| Đồng bộ mã nguồn deploy lên GitHub | Chưa hoàn tất |
| Adapter production và cấu hình nhà cung cấp | Chưa sẵn sàng |
| Web service | Chưa tạo |
| Migration trên database Northflank | Chưa chạy từ ứng dụng |
| Public URL, HTTPS và kiểm thử thiết bị ngoài | Chưa có |
