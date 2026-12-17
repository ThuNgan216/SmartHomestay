# Nghiên cứu Công nghệ & Giải pháp Kỹ thuật: Smart Homestay (v1 — Bản Hiệu chỉnh)

**Tính năng**: `001-smart-homestay-booking`  
**Ngày cập nhật**: 2026-12-13  
**Mục tiêu**: Lựa chọn bộ công nghệ phù hợp cho phiên bản đầu tiên (v1) và chốt thiết kế kỹ thuật chặt chẽ cho 6 vấn đề trọng tâm: (1) điều kiện `READY` kích hoạt lần đầu & 3 trạng thái mã cửa, (2) bảng lịch tác vụ bền vững trong DB an toàn khi khởi động lại, (3) chống đặt trùng trên PostgreSQL GiST & xử lý `SQLITE_BUSY` trên bản demo SQLite, (4) xác thực & đối chiếu đầy đủ webhook thanh toán phân biệt `paid_at` với `webhook_received_at`, (5) đọc ngày sinh trên CCCD để kiểm tra tuổi thuần trên RAM không tạo tệp tạm xuống đĩa, và (6) nhật ký thao tác không lưu bất kỳ chữ số mã cửa nào cùng cơ chế khóa cứng `/sandbox` khỏi môi trường Production.

---

## 1. Lựa chọn Bộ Công nghệ (Tech Stack) cho Phiên bản Đầu tiên

### Quyết định 1.1: Ngôn ngữ, Web Framework & Giao diện Người dùng
- **Decision (Lựa chọn)**: **Python 3.11 + FastAPI + Pydantic v2** cho tầng điều phối/API & nghiệp vụ, kết hợp **Jinja2 + HTMX + Tailwind CSS** cho tầng giao diện Web ưu tiên di động (Mobile-first) theo kiến trúc **Modular Monolith**.
- **Rationale (Lý do chọn)**:
  - **Phù hợp môi trường sẵn có & đúng nguyên tắc YAGNI (Hiến chương V)**: Tận dụng ngay Python 3.11 trên máy phát triển, gom gọn giao diện Khách, Nhân viên dọn phòng, Quản lý và REST API trong một dịch vụ phân tầng rõ ràng.
  - **Tính giá & thời gian tập trung 100% tại máy chủ**: HTMX cập nhật tức thì giờ nhận phòng, giờ trả phòng, tổng tiền, tiền cọc 50% và phần còn lại từ máy chủ mỗi khi khách đổi phòng hoặc đổi gói (`FR-005`), dùng kiểu số nguyên `int` cho `VNĐ` và `zoneinfo` (`Asia/Ho_Chi_Minh`) cho múi giờ Việt Nam.
- **Alternatives considered**:
  - *Tách riêng SPA Frontend + Backend rời*: Tăng chi phí duy trì hai kho mã và cấu hình đồng bộ kiểu dữ liệu chưa cần thiết ở bản đầu tiên.

### Quyết định 1.2: Cơ sở Dữ liệu & Chống Đặt Trùng Phòng (`PostgreSQL` chuẩn + `SQLite` Demo)
- **Decision (Lựa chọn)**: **SQLAlchemy 2.0 + Alembic** với **PostgreSQL 16 (`EXCLUDE USING gist`)** là cơ sở dữ liệu chính thức cho vận hành thật và kiểm thử tranh chấp đồng thời; hỗ trợ **SQLite (WAL + `BEGIN IMMEDIATE`)** để chạy demo cục bộ nhanh khi chưa bật PostgreSQL.
- **Rationale & Quy tắc chi tiết**:
  - **PostgreSQL (Chuẩn vận hành & Kiểm thử đồng thời)**: Sử dụng extension `btree_gist` với ràng buộc `EXCLUDE USING gist (room_id WITH =, tstzrange(occupied_start_at, occupied_end_at, '[)') WITH &&) WHERE (is_active = true)` trên bảng `room_schedule_slots`.
  - **Phân định rõ phạm vi 15 phút đệm**:
    - Chỉ **lượt ở đã xác nhận (`BOOKING_CONFIRMED`)** và **lượt đang giữ chỗ 10 phút (`BOOKING_HOLD`)** áp dụng cộng thêm **15 phút đệm** sau giờ trả phòng: `[check_in_at, check_out_at + 15 phút)`.
    - **Khung giờ cấp mã tạm lấy đồ bỏ quên (`LOST_ITEM_HOLD`)** và **khung giờ chặn bảo trì (`MAINTENANCE_BLOCK`)** sử dụng **đúng khung giờ được duyệt riêng** (`[approved_start_at, approved_end_at)` và `[block_start_at, block_end_at)`), không tự cộng thêm đệm thừa.
  - **Xử lý `SQLITE_BUSY` khi dùng SQLite chạy demo**: Cấu hình `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;` (chờ khóa tối đa 5 giây) kết hợp vòng thử lại ngắn có jitter ở tầng quản lý phiên giao dịch khi `BEGIN IMMEDIATE` gặp lỗi `SQLITE_BUSY` (`database is locked`), kèm Trigger kiểm tra giao thoa khoảng thời gian. Các bài kiểm thử tự động kiểm chứng hai khách đặt trùng đồng thời **bắt buộc chạy trên cả PostgreSQL** để nghiệm thu chính xác cơ chế khóa GiST (`SQLSTATE 23P01`).

### Quyết định 1.3: Tác vụ Chạy Theo Giờ Lưu Bền Vững trong Cơ sở Dữ liệu (`scheduled_jobs`)
- **Decision (Lựa chọn)**: Lưu toàn bộ lịch tác vụ hẹn giờ (hết hạn giữ chỗ 10 phút, gửi mã `T - 15 phút`, kích hoạt mã lúc `check_in_at`, chuyển `Chờ dọn` lúc `check_out_at`, hết hạn mã lúc `check_out_at + 15 phút` / hết giờ hẹn mã tạm) vào bảng **`scheduled_jobs`** trong cơ sở dữ liệu, được thực thi bởi tiến trình nền quét định kỳ kết hợp cơ chế khóa nhận việc nguyên tử.
- **Rationale (Lý do chọn)**:
  - **An toàn khi khởi động lại (Crash/Restart Recovery)**: Nếu ứng dụng khởi động lại hoặc tạm dừng bảo trì, không có mốc gửi mã hay thu hồi nào bị mất; ngay khi sống lại, Worker quét các bản ghi `status = 'PENDING'` có `run_at <= clock.now()` (và các job `RUNNING` quá hạn thuê khóa `lease_until`) để chạy tiếp.
  - **Chống gửi mã hai lần hoặc cấp mã cho lượt đã hủy (State Re-validation)**: Mỗi tác vụ khi được thực thi (dù đúng giờ, chạy muộn hay chạy lại sau lỗi) đều mở giao dịch đọc trạng thái thực tại của lượt đặt/mã cửa:
    - Nếu lượt đặt đã chuyển sang `CANCELLED`, `RESCHEDULED`, `NO_SHOW` hoặc `HOLD_EXPIRED` → đánh dấu job `SKIPPED_STATE_CHANGED`, tuyệt đối không gửi mã hay kích hoạt khóa.
    - Nếu `code_delivery_status == 'DELIVERED'` → bỏ qua không gửi thông báo lần hai.
- **Alternatives considered**:
  - *Hẹn giờ thuần trong bộ nhớ RAM (`asyncio.sleep` / in-memory timer)*: Bị loại bỏ vì sẽ mất toàn bộ lịch gửi mã và lịch thu hồi khi ứng dụng khởi động lại.

### Quyết định 1.4: Vòng đời Mã Cửa 6 Chữ số & Điều kiện `READY` Kích hoạt Lần Đầu
- **Decision (Lựa chọn)**:
  - **Tách bạch 3 trạng thái cốt lõi của mã cửa & Ghi nhận Check-in phát sinh khoản thu 50% còn lại**:
    1. `SYNCED` (*Đã đồng bộ*): Mã 6 chữ số được tạo và đồng bộ ngay sau khi nhận cọc 50%. Gửi mã cho khách ở mốc `check_in_at - 15 phút` (hoặc ngay khi đặt sát giờ `< 15 phút`) chỉ cần đã nhận cọc 50% và khóa đạt `SYNCED` (khoản 50% còn lại không phải điều kiện gửi mã).
    2. `ACTIVATED` (*Đã kích hoạt*): Đã thỏa điều kiện `now >= valid_from` **VÀ** phòng đang `READY` (khoản 50% còn lại không phải điều kiện kích hoạt). Chỉ khi khóa xác nhận **mở cửa thành công lần đầu bằng mã của đúng lượt đặt** (hoặc quản lý xác nhận check-in thủ công nếu chưa có sự kiện từ khóa; gửi mã, nhập sai mã hay mở bằng mã tạm không tính là check-in), hệ thống mới ghi nhận check-in thành công, chuyển phòng sang `OCCUPIED`, phát sinh **duy nhất 1 yêu cầu thanh toán 50% còn lại** (kể cả khi khách mở cửa nhiều lần), hiển thị nút `Thanh toán 50% còn lại` + trạng thái `Chờ thanh toán` và gửi thông báo cho khách. Mã `ACTIVATED` vẫn mở được cửa bình thường đến `check_out_at + 15 phút` ngay cả khi khách chưa thanh toán 50% còn lại.
    3. `REVOKED` (*Đã thu hồi*): Mã bị vô hiệu hóa chủ động trước thời hạn (do hủy, đổi lịch/phòng, khách không đến, quản lý bấm `Hoàn tất` hoặc `Đặt lại mã` tạm) — phân biệt với việc mã tự hết hạn tự nhiên theo thời gian (`EXPIRED` khi `now >= valid_until`).
  - **Khảo sát năng lực khóa thật & Xử lý mất mạng khi hết hạn**:
    - Adapter khóa thật (`RealSmartLockAdapter`) khai báo rõ cờ năng lực thiết bị (`supports_remote_suspend_resume: bool` và `has_onboard_rtc_expiry: bool`):
      - **Hết hạn khi khóa mất mạng**: Các dòng khóa thông minh thương mại (như TTLock, Tuya...) lưu trực tiếp mốc `[valid_from, valid_until]` vào bộ nhớ khóa và đối chiếu bằng đồng hồ thời gian thực nội bộ (RTC) chạy pin trên ổ khóa. Nhờ đó, **ngay cả khi mất mạng WiFi tại thời điểm trả phòng, ổ khóa vật lý vẫn tự động từ chối mã ngay khi qua `valid_until` (`check_out_at + 15 phút` hoặc cuối giờ hẹn mã tạm)**.
      - **Kích hoạt phụ thuộc `READY` trên khóa không có lệnh `suspend/enable` riêng**: Với khóa chỉ hỗ trợ nạp PIN theo khung giờ `[start, end]` (mà khi đã nạp lên chip khóa sẽ tự mở lúc `start`), hệ thống kiểm tra kết nối Gateway khóa khi xác nhận cọc (`SYNCED` ở mức sẵn sàng kết nối), nhưng nếu phòng đang có ca trước chưa dọn xong hoặc có nguy cơ trễ sát `check_in_at`, hệ thống giữ chưa ghi PIN xuống chip khóa (hoặc xóa tạm trước `check_in_at`) cho đến khi phòng đạt `READY` mới nạp hiệu lực mở cửa và chuyển mã sang `ACTIVATED`.
      - **Thu hồi sớm (`REVOKED`) khi mất mạng**: Khác với hết hạn tự nhiên theo RTC, lệnh xóa mã sớm trước `valid_until` bắt buộc phải có xác nhận từ khóa qua mạng. Nếu khóa đang mất mạng, hệ thống đặt trạng thái `REVOKE_PENDING`, lập lịch job thử thu hồi lại, cảnh báo quản lý và **giữ nguyên khóa lịch phòng (`room_schedule_slots`) chưa giải phóng sớm** cho tới khi khóa xác nhận đã xóa mã hoặc qua hẳn mốc `valid_until`.

### Quyết định 1.5: Xác thực & Đối chiếu Toàn diện Webhook Thanh toán
- **Decision (Lựa chọn)**: Ràng buộc `UNIQUE (provider_name, provider_txn_id)` chỉ đóng vai trò chốt chặn trùng bản ghi cuối cùng; luồng nhận webhook bắt buộc thực thi đủ 4 bước kiểm chứng:
  1. **Xác thực chữ ký & chống phát lại theo đúng cổng tích hợp**: Kiểm tra chữ ký HMAC trên `raw_body` nguyên bản và kiểm tra độ lệch `webhook_timestamp` trong ngưỡng cho phép.
  2. **Đối chiếu khớp lệnh thu (`Payment Intent Matching`)**: Tra cứu `payment_intent_id` / mã tham chiếu đơn hàng và đối chiếu khớp cả 3 trường: **mã lượt đặt (`booking_id`)**, **loại khoản thu (`payment_purpose`: cọc 50%, 50% còn lại, hay phí gia hạn)** và **số tiền thực thu (`amount_vnd == expected_amount_vnd`)**. Mọi sai lệch số tiền hoặc loại khoản thu đều không tự động xác nhận mà chuyển sang `NEEDS_RECONCILIATION`.
  3. **Phân biệt `provider_paid_at` (thời điểm khách trả tiền) với `webhook_received_at` (thời điểm webhook đến)**:
     - Nếu `provider_paid_at <= hold_expires_at` nhưng webhook đến muộn sau `hold_expires_at`: hệ thống kiểm tra trong giao dịch nguyên tử xem khung giờ của phòng đã bị cấp cho khách khác (hoặc bảo trì/lấy đồ) hay chưa. Nếu phòng vẫn trống, hệ thống tái khóa slot `BOOKING_CONFIRMED` và xác nhận lượt đặt cho khách; nếu khung giờ **đã được cấp cho khách khác**, hệ thống chuyển giao dịch sang **`NEEDS_RECONCILIATION` (`Cần đối soát`)**.
     - Nếu bản thân thời điểm khách trả tiền đã muộn (`provider_paid_at > hold_expires_at`) sau khi lượt giữ đã giải phóng: chuyển thẳng sang **`NEEDS_RECONCILIATION`** để quản lý quyết định hoàn tiền hoặc hỗ trợ đặt khung giờ mới.

### Quyết định 1.6: Đọc Ngày sinh trên CCCD để Kiểm tra Tuổi Thuần trong RAM (Không Ghi Tệp Tạm)
- **Decision (Lựa chọn)**:
  - Thống nhất tên gọi tính năng đúng phạm vi nghiệp vụ: **Đọc ngày sinh trên CCCD để kiểm tra tuổi**.
  - **Loại bỏ `UploadFile` mặc định của FastAPI/Starlette** ở endpoint nhận ảnh CCCD: Do `UploadFile` dùng `SpooledTemporaryFile` tự động tràn và ghi tệp tạm xuống ổ đĩa (`%TEMP%` / `/tmp`) khi tệp vượt ngưỡng bộ nhớ mặc định (1 MB), endpoint này sẽ nhận trực tiếp luồng nhị phân (`Content-Type: image/jpeg` hoặc `image/png` hoặc `application/octet-stream`) và đọc qua `request.stream()` vào bộ đệm `bytearray` trong RAM với **ngưỡng chặn cứng dung lượng (tối đa `4 MB` — kiểm tra cả `Content-Length` lẫn tổng số byte đọc thực tế, vượt ngưỡng lập tức hủy luồng trả `413` mà không chạm đĩa)**.
  - Kiểm tra chữ ký tệp ảnh (magic bytes JPEG/PNG/WEBP), trích xuất ngày sinh trên RAM để tính tuổi theo ngày hiện tại (`Asia/Ho_Chi_Minh`), ghi duy nhất kết quả kiểm tra + thời điểm vào DB, sau đó xóa sạch nội dung bộ đệm `bytearray` (`buffer.clear()`) trong khối `finally` và cấu hình logger tuyệt đối không ghi body hay thông tin ngày sinh thô.
  - Bổ sung bài kiểm thử tự động bơm ảnh dung lượng `3 MB` (lớn hơn ngưỡng 1 MB của Starlette) đồng thời giám sát thư mục tạm hệ điều hành và đầu ra log để chứng minh **0 tệp tạm phát sinh trên đĩa và 0 dữ liệu ảnh/CCCD xuất hiện trong log**.

### Quyết định 1.7: Nhật ký Thao tác Không Lưu Đuôi Mã Cửa & Khóa Cứng `/sandbox`
- **Decision (Lựa chọn)**:
  - **Bỏ hoàn toàn việc lưu đuôi mã (như `****56`) trong nhật ký thao tác (`audit_logs`)**: Việc lộ 2 chữ số cuối làm giảm không gian đoán mã PIN từ `1.000.000` xuống chỉ còn `10.000` tổ hợp mà không cần thiết cho nghiệp vụ. Bảng `audit_logs` chỉ lưu: **người thực hiện (`actor_user_id`, `actor_role`), hành động (`ISSUE`, `VIEW`, `RESET`, `REVOKE`...), thời điểm thực hiện (`created_at`) và định danh yêu cầu/lượt đặt/bản ghi mã (`lost_item_request_id`, `booking_id`, `access_code_id`)** — không lưu bất kỳ chữ số nào của mã cửa.
  - **Cô lập `/sandbox` chỉ cho môi trường phát triển & kiểm thử**: Chỉ đăng ký các route `/sandbox`, `/api/v1/sandbox/*`, `SimulatedClock` (đồng hồ tua nhanh) và bộ tạo webhook giả khi `APP_ENV in ("development", "test")`. Khi `APP_ENV == "production"`, các route này hoàn toàn không được gắn vào ứng dụng (`404`) và hệ thống từ chối khởi động (`Startup Validation Error`) nếu phát hiện bất kỳ cấu hình giả lập hay đồng hồ tua nhanh nào còn bật.
