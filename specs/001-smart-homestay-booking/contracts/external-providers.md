# Hợp đồng Tích hợp Ngoài & Phương án Giả lập (Ports & Adapters): Smart Homestay (Bản Hiệu chỉnh)

Tài liệu này quy định hợp đồng giao tiếp với các dịch vụ/thiết bị bên ngoài, đảm bảo chạy thử trọn vẹn bằng dữ liệu giả lập ở môi trường phát triển/kiểm thử và xác định rõ yêu cầu kỹ thuật khi đấu nối thiết bị thật ở môi trường Production.

---

## 1. Quy tắc Khóa Môi trường (`Environment Guard`)

- Chế độ giả lập (`*_PROVIDER=mock`, giao diện `/sandbox`, đồng hồ tua nhanh `SimulatedClock` và endpoint bắn webhook giả) **CHỈ** được phép hoạt động khi `APP_ENV` là `development` hoặc `test`.
- Khi `APP_ENV=production`:
  - Ứng dụng không gắn router `/sandbox` và `/api/v1/sandbox/*`.
  - Bộ kiểm tra khởi động (`startup_guard`) sẽ dừng tiến trình ngay lập tức nếu phát hiện `SimulatedClock` được bật hoặc bất kỳ biến `*_PROVIDER` nào vẫn để giá trị `mock`.

---

## 2. Đặc tả Các Cổng Tích hợp (`Ports`)

### 2.1. `CccdAgeReaderPort` (Đọc Ngày sinh trên CCCD để Kiểm tra Tuổi — Thuần trong RAM)
- **Phương thức**: `read_dob_from_ram_buffer(image_bytes: memoryview | bytearray, sandbox_scenario: str | None = None) -> CccdDobReadResult`
- **Đầu ra**: `{ "readable": bool, "date_of_birth": date | None }`
- **Bảo đảm không chạm đĩa**: Tầng HTTP đọc trực tiếp `request.stream()` vào `bytearray` trong RAM (giới hạn cứng `<= 4 MB`, không qua `UploadFile` / `SpooledTemporaryFile`), truyền vào `CccdAgeReaderPort`, tính tuổi theo ngày hiện tại (`Asia/Ho_Chi_Minh`) và xóa trắng bộ đệm trong khối `finally`.
- **Chế độ giả lập (`MockCccdAgeReaderAdapter`)**: Mô phỏng 4 trường hợp qua header `X-Sandbox-Cccd-Scenario` (`adult_over_18`, `adult_exact_18_today`, `under_18`, `blurry_unreadable`) vẫn đi qua đúng luồng đọc stream RAM 100%.
- **Khi tích hợp thật (`RealCccdAgeReaderAdapter`)**: Giải mã trực tiếp mã QR gắn trên mặt trước CCCD gắn chip Việt Nam từ buffer ảnh trên RAM để lấy trường ngày sinh `DDMMYYYY`, kết hợp gọi dự phòng dịch vụ OCR đọc vùng ngày sinh trên CCCD qua HTTPS với chế độ không lưu trữ ảnh (`no-retention`).

### 2.2. `PaymentGatewayPort` (Xác thực Webhook & Đối chiếu Lệnh thu)
- **Phương thức**:
  - `create_checkout_session(intent_code: str, booking_code: str, purpose: str, amount_vnd: int, expires_at: datetime | None) -> CheckoutSession`
  - `verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> VerifiedWebhookPayload`
- **Dữ liệu chuẩn hóa sau xác thực (`VerifiedWebhookPayload`)**:
  - `provider_txn_id`: Mã giao dịch duy nhất từ cổng thanh toán.
  - `intent_code` & `booking_code`: Mã lệnh thu và mã lượt đặt đính kèm trong nội dung/tham chiếu thanh toán.
  - `reported_purpose`: Loại khoản thu (`DEPOSIT_50`, `REMAINING_50`, `EXTENSION_FEE`).
  - `amount_vnd`: Số tiền thực tế khách đã chuyển.
  - `provider_paid_at`: Thời điểm khách thực sự hoàn tất thanh toán phía ngân hàng/cổng (tách biệt hoàn toàn với thời điểm máy chủ nhận webhook).
- **Chế độ giả lập (`MockPaymentGatewayAdapter`)**: Trang thanh toán giả lập ký HMAC chuẩn trên `raw_body`, cho phép kiểm thử đầy đủ: thanh toán đúng, sai chữ ký, lặp webhook, lệch số tiền/loại khoản thu, khách trả đúng hạn nhưng webhook đến trễ (khi phòng còn trống vs khi phòng đã cấp cho khách khác), và khách trả tiền muộn sau khi hết hạn giữ chỗ.
- **Khi tích hợp SePay (`SePayPaymentAdapter`)**:
  - Tạo ảnh QR động VietQR từ `https://vietqr.app/img` với số tài khoản, mã ngân hàng, số tiền và `intent_code` do máy chủ tạo. QR điền sẵn số tiền và nội dung chuyển khoản; ứng dụng ngân hàng có thể cho người dùng sửa, vì vậy máy chủ vẫn phải đối chiếu đúng số tiền trước khi xác nhận.
  - Nhận JSON webhook có `id`, `transactionDate`, `transferType`, `transferAmount`, `code` và `content`; chỉ xử lý giao dịch tiền vào, lấy `id` làm mã giao dịch duy nhất và ánh xạ mã lệnh thu từ `code`/`content` về `PaymentIntent`.
  - Production bắt buộc dùng `X-SePay-Signature` HMAC-SHA256 trên chuỗi `{timestamp}.{raw_body}` cùng `X-SePay-Timestamp`, so sánh chữ ký constant-time và từ chối timestamp lệch quá 5 phút. API Key chỉ hỗ trợ để tương thích môi trường thử nghiệm, không được dùng khi production.
  - Trả HTTP `200` cùng JSON `{"success": true}` sau khi đã xử lý hoặc bỏ qua lũy đẳng. Mã giao dịch được lưu theo `UNIQUE (provider_name, provider_txn_id)`; sai số tiền chuyển sang `NEEDS_RECONCILIATION`.
  - Tài liệu tham khảo chính thức: [Tạo QR động](https://developer.sepay.vn/vi/sepay-webhooks/tao-qr-va-form-thanh-toan), [xác thực webhook](https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc), [payload và phản hồi webhook](https://docs.sepay.vn/tich-hop-webhooks.html).

### 2.3. `SmartLockPort` (Quản lý 3 Trạng thái `SYNCED` / `ACTIVATED` / `REVOKED` & Năng lực Khóa Vật lý)
- **Khai báo năng lực thiết bị (`LockCapabilities`)**:
  - `supports_remote_suspend_resume: bool` — Thiết bị có hỗ trợ nạp trước mã ở trạng thái tạm khóa rồi gửi lệnh bật mở riêng hay không.
  - `has_onboard_rtc_expiry: bool` — Thiết bị có đồng hồ thời gian thực nội bộ (RTC) tự động ngắt hiệu lực PIN khi qua `valid_until` ngay cả khi mất mạng hay không.
- **Phương thức**:
  - `sync_code(device_id: str, pin_6_digits: str, valid_from: datetime, valid_until: datetime) -> LockSyncOutcome` *(Đưa mã về trạng thái `SYNCED` ngay sau khi nhận cọc 50%)*
  - `activate_code(device_id: str, provider_code_ref: str, pin_6_digits: str, valid_from: datetime, valid_until: datetime) -> LockActivationOutcome` *(Chỉ gọi khi chạm/qua `valid_from` **VÀ** phòng đang `READY` để chuyển mã sang `ACTIVATED` — khoản 50% còn lại không phải điều kiện kích hoạt; mã tiếp tục mở được cửa cho tới `valid_until` kể cả khi đang `Chờ thanh toán`)*
  - `extend_code(device_id: str, provider_code_ref: str, new_valid_until: datetime) -> LockSyncOutcome`
  - `revoke_code(device_id: str, provider_code_ref: str) -> LockRevokeOutcome` *(Thu hồi chủ động trước hạn → chuyển sang `REVOKED` khi khóa xác nhận)*
  - `verify_unlock_webhook(headers: Mapping[str, str], raw_body: bytes) -> VerifiedLockUnlockEvent` *(Nhận sự kiện mở cửa / bấm mã từ khóa thông minh để xác định lần mở cửa thành công đầu tiên bằng mã check-in của đúng lượt đặt; nếu thiết bị khóa chưa gửi kịp sự kiện, Quản lý dùng chức năng xác nhận check-in thủ công trên trang quản trị)*
- **Cách xử lý theo loại khóa thật & khi mất mạng**:
  1. **Khóa thật có `supports_remote_suspend_resume = true`**: `sync_code` nạp mã ở chế độ tạm khóa (`suspended`); khi đến `valid_from` và phòng `READY`, `activate_code` gửi lệnh bật mã.
  2. **Khóa thật chỉ hỗ trợ nạp PIN theo khung giờ `[start, end]` chạy bằng RTC nội bộ (`supports_remote_suspend_resume = false`, `has_onboard_rtc_expiry = true` — phổ biến trên TTLock/Tuya qua WiFi Gateway)**:
     - Ở bước `sync_code`: Kiểm tra kết nối trực tuyến của Gateway & ổ khóa (`health check / ping`) để xác nhận khóa sẵn sàng đồng bộ (`SYNCED`), nhưng chưa nạp mở sớm nếu phòng đang bận/chưa dọn xong sát giờ; chỉ nạp PIN mở cửa xuống chip khóa khi kích hoạt lần đầu (hoặc nếu đã nạp trước cho phòng đang `READY` mà sau đó phát sinh chặn thì thu hồi trước `valid_from`).
     - **Khi khóa mất mạng đúng lúc hết hạn trả phòng (`valid_until`)**: Vì mốc `valid_until` (`check_out_at + 15 phút` hoặc cuối khung giờ mã tạm) được lưu cứng trong bộ nhớ chip khóa và so sánh với đồng hồ RTC chạy pin của ổ khóa, **ổ khóa vật lý vẫn tự động khóa mã đúng giờ `valid_until` mà không cần Internet**.
     - **Khi khóa mất mạng lúc cần thu hồi sớm trước hạn (`revoke_code` do hủy đặt phòng hoặc bấm `Hoàn tất` lấy đồ sớm)**: Hệ thống ghi nhận `REVOKE_PENDING`, lập lịch job thử thu hồi lại trong `scheduled_jobs`, phát cảnh báo ngay cho quản lý và **giữ nguyên chưa giải phóng khung giờ trên `room_schedule_slots`** cho tới khi khóa kết nối lại xác nhận `REVOKED` hoặc qua hẳn `valid_until`.
- **Chế độ giả lập (`MockSmartLockAdapter`)**: Mô phỏng đầy đủ cả hai cấu hình phần cứng khóa, đồng hồ RTC nội bộ trên ổ khóa ảo và công tắc bật/tắt mất mạng để kiểm thử mọi kịch bản.

### 2.4. `NotificationPort` (Gửi Mã Cửa, Yêu cầu Thanh toán 50% Còn Lại & Cảnh báo Vận hành)
- Gửi mã check-in cho khách ở mốc `T - 15 phút` (hoặc ngay khi đặt sát giờ `< 15 phút`) ngay khi đã nhận cọc 50% và khóa xác nhận đồng bộ (bảo vệ bởi kiểm tra trạng thái trong `scheduled_jobs` để không bao giờ gửi lặp 2 lần hoặc gửi cho lượt đặt đã hủy).
- Gửi thông báo nhắc thanh toán 50% còn lại đúng 1 lần ngay sau khi ghi nhận check-in thành công (mở cửa lần đầu bằng mã lượt đặt hoặc quản lý xác nhận thủ công).
- Gửi cảnh báo sự cố khóa / phòng dọn trễ / giao dịch cần đối soát cho quản lý.
