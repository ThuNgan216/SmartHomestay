# Hướng dẫn Chạy Demo, Kiểm thử PostgreSQL & Nghiệm thu Đầu-Cuối (Quickstart): Smart Homestay

**Tính năng**: `001-smart-homestay-booking`  
**Tài liệu tham chiếu**: [spec.md](./spec.md) | [data-model.md](./data-model.md) | [rest-api.md](./contracts/rest-api.md) | [external-providers.md](./contracts/external-providers.md)

---

## 1. Chế độ Môi trường & Nguyên tắc An toàn

- **`APP_ENV=development` hoặc `APP_ENV=test`**:
  - Cho phép dùng các Adapter giả lập (`*_PROVIDER=mock`), giao diện `/sandbox`, đồng hồ tua nhanh `SimulatedClock` và trang mô phỏng webhook thanh toán.
  - Có thể chạy demo nhanh bằng **SQLite** (đã cấu hình `WAL` + `busy_timeout = 5000ms` + retry khi `BEGIN IMMEDIATE` gặp `SQLITE_BUSY`), và chạy bộ kiểm thử tranh chấp đặt trùng đồng thời trên **PostgreSQL 16 (`EXCLUDE USING gist`)**.
- **`APP_ENV=production`**:
  - Bắt buộc dùng **PostgreSQL 16** và các Adapter tích hợp thật.
  - Toàn bộ đường dẫn `/sandbox`, `/api/v1/sandbox/*`, đồng hồ tua nhanh và webhook giả bị gỡ bỏ hoàn toàn khỏi ứng dụng (`404`); ứng dụng sẽ từ chối khởi động nếu còn bất kỳ cấu hình giả lập nào trong `.env`.

---

## 2. Thiết lập Chạy Demo & Chạy Kiểm thử (Sau Khi Triển khai Mã nguồn)

1. Khởi tạo môi trường ảo Python 3.11 và cài đặt thư viện:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Khởi tạo cấu hình phát triển cục bộ (`APP_ENV=development`):
   ```powershell
   Copy-Item .env.example .env
   alembic upgrade head
   python -m app.cli seed-demo
   uvicorn app.main:app --reload --port 8000
   ```
3. Chạy bộ kiểm thử tự động (bao gồm kiểm thử không tạo tệp tạm CCCD trên đĩa, khôi phục `scheduled_jobs` sau khởi động lại, và kiểm thử đặt trùng đồng thời trên PostgreSQL qua biến `TEST_POSTGRES_DSN`):
   ```powershell
   ruff check .
   mypy app
   pytest -v
   # Khi kiểm chứng bài test đặt trùng đồng thời trên PostgreSQL 16:
   $env:TEST_POSTGRES_DSN="postgresql+psycopg://postgres:postgres@localhost:5432/smarthomestay_test"
   pytest tests/integration/test_pg_concurrency.py -v
   ```

---

## 3. Thiết lập SePay nhận chuyển khoản thật

1. Trong Secret Group của Northflank (hoặc `.env` cục bộ không đưa lên Git), đặt `PAYMENT_PROVIDER=sepay`, `SEPAY_BANK_CODE=MB`, số tài khoản nhận tiền và tên chủ tài khoản. Khi chọn nhà cung cấp này, ứng dụng dùng giờ thật và tắt `/sandbox` để không thể xác nhận giao dịch bằng nút giả lập.
2. Tạo webhook trong SePay với sự kiện **Có tiền vào**, chọn đúng tài khoản MB đã liên kết, định dạng JSON và phương thức **HMAC-SHA256**. URL nhận webhook là `https://<tên-miền-công-khai>/api/v1/webhooks/payments/sepay`.
3. Sao chép Secret Key HMAC của webhook vào `SEPAY_WEBHOOK_HMAC_SECRET` trong Secret Group. Đặt `SEPAY_WEBHOOK_AUTH_MODE=hmac_sha256`. Không gửi khóa này trong chat, không commit vào `.env`.
4. QR tạo theo từng lệnh thu, điền sẵn số tiền và mã chuyển khoản. Một số ứng dụng ngân hàng vẫn cho sửa nội dung hoặc số tiền, nên hệ thống chỉ xác nhận khi webhook khớp đúng tài khoản nhận, mã lệnh và số tiền đã chốt. Thanh toán thật sẽ chuyển tiền vào tài khoản ngân hàng đã liên kết.
5. Dùng chức năng **Gửi thử** của SePay để kiểm tra kết nối webhook. Chỉ thực hiện giao dịch thật khi đã xác nhận đúng tài khoản nhận và số tiền. SePay yêu cầu endpoint công khai HTTPS và phản hồi `200` với `{"success": true}`.

**Lưu ý trạng thái hiện tại**: adapter SePay đã sẵn sàng cho thanh toán, nhưng ứng dụng chưa đủ điều kiện chạy `APP_ENV=production` cho đến khi các nhà cung cấp thật còn lại được cấu hình. Không đưa dịch vụ công khai vào production chỉ với SePay nếu startup guard còn phát hiện adapter giả lập.

---

## 4. Kịch bản Nghiệm thu Nhanh Các Điểm Trọng yếu

### 4.1. Ví dụ A — Chỉ cần cọc 50% để nhận mã, mở cửa lần đầu mới phát sinh thu 50% còn lại & Dọn trễ `15:25`
1. Đặt đồng hồ thử nghiệm lúc `11:10`, đặt gói `3 giờ` (`12:00–15:00`, giá `400.000đ`), xác nhận nội quy, gửi ảnh kiểm tra chức năng **đọc ngày sinh trên CCCD để kiểm tra tuổi** (ảnh `> 2 MB` vẫn chỉ xử lý trong RAM, không sinh tệp tạm) và **chỉ mới thanh toán cọc `200.000đ`** (chưa trả `200.000đ` còn lại).
2. Tua tới `11:45`: Dù chưa trả 50% còn lại, vì đã nhận cọc và khóa đã đồng bộ, Worker thực thi job `DELIVER_CHECKIN_CODE` gửi mã 6 chữ số cho khách (lượt đặt vẫn chưa tính là check-in và chưa hiện nút `Thanh toán 50% còn lại`; thử bấm mở khóa lúc `11:50` → **Từ chối**).
3. Tua tới **`12:00`** (phòng đang `READY`): Job `ACTIVATE_ACCESS_CODE` kích hoạt mã sang **`ACTIVATED`** (mã đã có thể mở cửa), **nhưng vì khách chưa mở cửa nên chưa ghi nhận check-in, chưa phát sinh khoản 50% còn lại và chưa hiện nút `Thanh toán 50% còn lại`**. Thử nhập **sai mã** trên ổ khóa ảo lúc `12:01` → **Từ chối** và kiểm tra lượt đặt **vẫn chưa tính là check-in**.
4. Tua tới **`12:03`**, khách nhập **đúng mã 6 chữ số** của lượt đặt để mở cửa lần đầu trên ổ khóa ảo:
   - Cửa **Mở thành công**, đúng tại mốc **`12:03`** hệ thống mới ghi nhận **check-in thành công lần đầu**, phòng chuyển sang `OCCUPIED`.
   - Đúng lúc **`12:03`**, trang khách mới hiện nút **`Thanh toán 50% còn lại`**, gửi thông báo nhắc thanh toán và cả trang khách lẫn trang quản lý hiển thị trạng thái **`Chờ thanh toán`**.
   - Giữ nguyên chưa bấm thanh toán `200.000đ` còn lại, thử bấm mở cửa thêm nhiều lần lúc `13:30` và `14:45` → **Cửa vẫn mở bình thường** và hệ thống **chỉ có đúng 1 yêu cầu thanh toán phần còn lại** (không tạo lặp yêu cầu hay gửi lặp thông báo).
5. Tua tới `15:00`: Phòng chuyển sang `Chờ dọn` (`CLEANING_PENDING`). Giả lập gạt công tắc **Khóa mất mạng WiFi** rồi tua tới `15:15`: Thử mở cửa bằng mã cũ → **Ổ khóa vẫn tự từ chối mở cửa** nhờ hạn `15:15` chạy theo đồng hồ RTC nội bộ của khóa.
6. Bật lại mạng khóa và tua tới `15:25`, nhân viên xác nhận đã dọn xong → Phòng chuyển sang `READY` đúng lúc `15:25`.

### 4.2. Ví dụ B & Khôi phục Tác vụ Khi Khởi động Lại
1. Đặt gói `Qua đêm` (`22:00` → `11:00` hôm sau), chỉ thanh toán cọc 50%. Kiểm tra lịch phòng khóa tới hết `11:15` sáng hôm sau (15 phút đệm).
2. Giả lập dừng tiến trình máy chủ trước `21:45`, tua mốc thời gian qua `21:47` rồi khởi động lại máy chủ → Kiểm tra bảng `scheduled_jobs` tự động chạy bù gửi mã đúng 1 lần cho khách ngay khi đã có cọc và khóa đồng bộ (và nếu thử chạy lại job hoặc hủy lượt đặt trước khi bật lại máy chủ thì tuyệt đối không gửi mã lặp hay cấp mã cho lượt đã hủy).

### 4.3. Ví dụ C — Mã tạm `16:00–16:10`, Nhật ký Không Đuôi Số & Khóa `/sandbox`
1. Khách gửi yêu cầu `Bỏ quên đồ` cho khung `16:00–16:10`. Quản lý có quyền duyệt → hệ thống giữ đúng khung `[16:00, 16:10)` (không cộng thêm đệm thừa) và đồng bộ mã tạm 6 số.
2. Quản lý có quyền `temp_code:view` bấm xem mã sau khi khóa đạt `SYNCED`; mở trang `Nhật ký thao tác` kiểm tra bản ghi chỉ hiển thị tên quản lý, hành động `TEMP_CODE_VIEWED`, thời điểm và mã yêu cầu `request_code` (**hoàn toàn không có bất kỳ chữ số nào của mã cửa, kể cả 2 số đuôi**).
3. Lúc `16:05`, quản lý có quyền `temp_code:revoke` bấm `Hoàn tất` → Mã chuyển sang `REVOKED`, không mở được cửa ngay lập tức, và khung `16:05–16:10` được giải phóng sau khi khóa xác nhận thu hồi.

### 4.4. Chính sách Hủy cọc (`24h`/`12h`), Trả sớm thu hồi mã & Công nợ `OVERDUE_DEBT` (`FR-049` – `FR-051`)
1. Thử hủy cọc tại các mốc biên: đúng `24h` (hoàn `100%` cọc), đúng `12h` (hoàn `50%` cọc), `< 12h` & `NO_SHOW` (`0%` hoàn và không tự động thu thêm 50% còn lại).
2. Khi khách bấm `Báo trả phòng sớm`, kiểm tra mã khách bị thu hồi ngay (`REVOKED`), nhân viên mở cửa bằng `STAFF_CLEANING_PIN`; nếu khách còn nợ 50% còn lại thì lượt đặt chuyển `OVERDUE_DEBT`, khóa `debt_blocked = TRUE` và tự mở khóa ngay sau khi tất toán; kiểm tra ẩn danh hóa dữ liệu cá nhân khi tua đồng hồ qua **12 tháng** sau trả phòng.
