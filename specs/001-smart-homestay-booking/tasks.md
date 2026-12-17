---
description: "Danh sách tác vụ triển khai chi tiết (tasks.md) cho hệ thống Smart Homestay theo spec-driven development"
---

# Danh sách Tác vụ Triển khai: Hệ thống Đặt phòng và Tự Check-in Smart Homestay

**Nhánh tính năng**: `001-smart-homestay-booking` | **Ngày lập**: 2026-12-13  
**Tài liệu đầu vào**: [spec.md](./spec.md) | [plan.md](./plan.md) | [data-model.md](./data-model.md) | [ui-design.md](./ui-design.md) | [rest-api.md](./contracts/rest-api.md) | [external-providers.md](./contracts/external-providers.md)  
**Lưu ý giao diện đã chốt**: Áp dụng Hướng 2 (`#F4F6F9` / `#0F766E` / `#0F172A`, `Plus Jakarta Sans` + `Inter` + `JetBrains Mono`) cho Khách (`360px`) và Quản trị (Desktop + Mobile `360px` với Bottom Sheet).  
**Phạm vi giả lập (Dev/Test only)**: Các thành phần giao tiếp phần cứng/bên thứ ba dùng Adapter giả lập (`MockCccdAgeReaderAdapter`, `MockPaymentGatewayAdapter`, `MockSmartLockAdapter`, `MockNotificationAdapter`, `SimulatedClock`, router `/sandbox`) chỉ bật khi `APP_ENV in ("development", "test")` và bị khóa cứng ở `production`.

---

## Phase 1: Khởi tạo Dự án & Cấu hình Môi trường (Setup)

- [x] T001 Tạo cấu trúc thư mục mã nguồn và kiểm thử theo `plan.md` (`app/`, `app/db/`, `app/domain/`, `app/ports/`, `app/adapters/mock/`, `app/adapters/real/`, `app/services/`, `app/api/`, `app/web/`, `tests/unit/`, `tests/integration/`, `tests/contract/`)
- [x] T002 Khởi tạo `requirements.txt` và cấu hình Python 3.11 (`fastapi`, `pydantic>=2`, `sqlalchemy>=2.0`, `alembic`, `psycopg[binary]`, `jinja2`, `cryptography`, `argon2-cffi`, `bcrypt` để nâng cấp hash cũ, `tzdata`, `pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`) tại `requirements.txt` và `pyproject.toml`
- [x] T003 [P] Cấu hình `app/config.py` và `.env.example` tiếng Việt (múi giờ `Asia/Ho_Chi_Minh`, `APP_ENV`, `DATABASE_URL`, khóa `AES-256-GCM`, `PAYMENT_WEBHOOK_SECRET`, `LOCK_WEBHOOK_SECRET`, khóa cứng cấm adapter `mock` và `/sandbox` khi `APP_ENV == "production"`)
- [x] T004 [P] Cấu hình `app/main.py` khởi tạo FastAPI, gắn template Jinja2 + static Tailwind, kiểm tra khởi động an toàn môi trường và chỉ gắn `sandbox_routes` khi `APP_ENV in ("development", "test")`

---

## Phase 2: Nền tảng Cốt lõi — DB, Xác thực, RBAC, Ports & Worker (Foundational)

**⚠️ BẮT BUỘC**: Hoàn thành Phase 2 trước khi triển khai các User Story.

- [x] T005 Cài đặt kết nối cơ sở dữ liệu trong `app/db/session.py`: hỗ trợ PostgreSQL 16 (`btree_gist`) và SQLite demo chế độ `WAL` (`PRAGMA busy_timeout = 5000`, retry có kiểm soát khi `BEGIN IMMEDIATE` gặp `SQLITE_BUSY`)
- [x] T006 Định nghĩa toàn bộ bảng dữ liệu cốt lõi và ràng buộc trong `app/db/models.py` & migration Alembic đầu tiên `app/db/migrations/versions/001_initial_schema.py` theo [data-model.md](./data-model.md): `homestays` (`Homestay.support_phone`, `Homestay.cancellation_policy_json`), `users` (`User.email_or_phone`, `User.password_hash`, `User.role`, `User.permissions_json`, `User.debt_blocked`), `rooms` (`Room.code`, `Room.max_guests`, `Room.readiness_status`, `Room.last_checkin_pin_hash`, `Room.staff_cleaning_pin_hash`), `room_package_prices` (`RoomPackagePrice.package_code`, `RoomPackagePrice.price_vnd`), `house_rule_versions`, `booking_rule_snapshots`, `bookings` (`Booking.booking_code`, `Booking.lifecycle_status`, `Booking.remaining_payment_status`, `Booking.anonymized_at`), `stay_guests` (`StayGuest.full_name`, `StayGuest.gender`, `StayGuest.date_of_birth`, `StayGuest.nationality_code`, `StayGuest.document_type`, `StayGuest.document_number_enc`, `StayGuest.anonymized_at` — thu thập danh sách người ở cùng trong phạm vi v1; tạm hoãn gửi thông báo lưu trú lên cổng công an), `age_verification_records`, `room_schedule_slots` (ràng buộc `EXCLUDE USING gist` trên PostgreSQL cho `room_id` + `tstzrange(occupied_start_at, occupied_end_at, '[)') WHERE is_active = TRUE`), `payment_intents` (chỉ mục duy nhất `uq_single_remaining_request_per_booking` trên `(booking_id) WHERE expected_purpose = 'REMAINING_50'`), `payment_transactions` (`UNIQUE (provider_name, provider_txn_id)`), `access_codes` (`AccessCode.encrypted_pin`, `AccessCode.code_state`), `lock_unlock_events` (`UNIQUE (provider_event_id)`), `booking_extensions`, `lost_item_requests`, `maintenance_blocks`, `scheduled_jobs` (`UNIQUE (dedupe_key)`) và `audit_logs`
- [x] T007 [P] Cài đặt các quy tắc miền thuần trong `app/domain/pricing.py` (4 gói, cọc 50%, hoàn cọc `>=24h` 100%, `12h–<24h` 50%, `<12h`/`NO_SHOW` 0% không tự thu 50% còn lại), `app/domain/schedule.py` (giờ VN `UTC+7`, qua đêm `22:00–11:00`, đệm `+15 phút`), `app/domain/age_policy.py` (đủ 18 tuổi chính xác theo ngày đặt) và `app/domain/permissions.py` (danh sách vai trò & mã quyền RBAC)
- [x] T008 [P] Cài đặt dịch vụ nhật ký thao tác `app/services/audit_service.py` với bộ lọc kiểm tra `assert_no_pin_digits()` đảm bảo `audit_logs` không bao giờ lưu bất kỳ chữ số nào của mã cửa 6 chữ số (kể cả phần đuôi)
- [x] T009 Cài đặt `app/services/auth_service.py`, `app/api/deps.py` (`RbacPermissionGuard`) và `app/api/auth_routes.py`: dùng `Argon2id` (`m=19456 KiB, t=2, p=1`) cho hash mới, xác minh và tự nâng cấp hash `bcrypt` cũ sau đăng nhập hợp lệ, yêu cầu mật khẩu mới `12–100` ký tự không khoảng trắng, đối chiếu an toàn, phiên `HTTP-only Secure Cookie`, đăng ký khách (`GUEST`), đăng nhập giữ và kiểm tra an toàn `return_booking_context`, đăng xuất
- [x] T010 [P] Định nghĩa 5 Port giao diện trong `app/ports/` (`clock.py`, `cccd_age_reader.py`, `payment_gateway.py`, `smart_lock.py`, `notification.py`) theo `contracts/external-providers.md`
- [x] T011 [P] **[GIẢ LẬP — Dev/Test only]** Cài đặt bộ Mock Adapter trong `app/adapters/mock/` (`mock_clock.py`, `mock_cccd.py` hỗ trợ 4 kịch bản `VERIFIED_ADULT`/`UNVERIFIED`/`REJECTED_UNDERAGE`, `mock_payment.py` ký HMAC + trả `provider_paid_at`, `mock_lock.py` mô phỏng RTC hết hạn khi mất mạng & trạng thái `SYNCED`/`ACTIVATED`/`REVOKED` + `STAFF_CLEANING_PIN`, `mock_notification.py`) và bộ `app/api/sandbox_routes.py`
- [x] T012 Cài đặt Worker nền bền vững `app/services/job_scheduler_service.py` chạy trên bảng `scheduled_jobs` (`data-model.md`: `ScheduledJob.dedupe_key`, `ScheduledJob.lease_until`, `ScheduledJob.status`), tự phục hồi tác vụ quá hạn lease khi khởi động lại và kiểm tra lại trạng thái mới nhất trước khi thực thi
- [x] T012b Cài đặt script nạp dữ liệu mẫu `app/cli.py` (`seed-demo`) ngay trong Phase 2 để sẵn sàng dữ liệu demo (1 Homestay, 3 phòng `P101`/`P102`/`P201`, 4 gói giá, nội quy `v1.2`, SĐT hỗ trợ và các tài khoản mẫu `OWNER`, `MANAGER`, `HOUSEKEEPING_STAFF`, `GUEST`)

**Checkpoint**: Nền tảng DB, Auth/RBAC, GiST, Mock Adapters và Worker sẵn sàng. Bắt đầu ưu tiên triển khai luồng Khách (US1 → US2).

---

## Phase 3: [US1] Luồng Khách (Phần 1) — Xem Phòng Công khai, Đăng nhập Giữ Ngữ cảnh, CCCD RAM & Đặt Cọc 50% (Priority: P1 🎯 MVP)

**Mục tiêu**: Khách chưa đăng nhập xem phòng/giá 4 gói/lịch trống; bấm Đặt phòng → Đăng nhập/Đăng ký quay lại đúng phòng/gói/giờ (kiểm tra lại lịch & giá); xác nhận nội quy v1.2; quét CCCD trên RAM (`<= 4 MB`); bấm bắt đầu cọc mới kích hoạt đồng hồ 10 phút và thanh toán cọc 50% chống đặt trùng.

**Kiểm thử độc lập**: Chạy luồng chọn gói trên `360px` → đăng nhập giữ ngữ cảnh → quét CCCD (`18+` / mờ / `< 18`, 0 tệp tạm) → hai khách đặt trùng trên PostgreSQL thật (1 thành công, 1 `409`) → webhook cọc 50% hợp lệ, hết hạn 10 phút, tiền về muộn `NEEDS_RECONCILIATION` và webhook lặp.

### Kiểm thử cho User Story 1
- [x] T013 [P] [US1] Viết kiểm thử tích hợp hai khách đặt trùng đồng thời tách theo cơ sở dữ liệu: trên **PostgreSQL 16** kiểm chứng ràng buộc `EXCLUDE USING gist`, còn trên **SQLite demo** kiểm chứng chế độ `WAL` + `BEGIN IMMEDIATE` (xử lý `SQLITE_BUSY`) + Trigger chống trùng khung giờ trong `tests/integration/test_pg_concurrency.py`
- [x] T014 [P] [US1] Viết kiểm thử bảo mật luồng ảnh CCCD thuần trên RAM theo đúng ngưỡng `MAX_CCCD_BYTES = 4 MB`: ảnh hợp lệ trong ngưỡng (`1 MB < size <= 4 MB`) xử lý thuần trên RAM không tạo tệp tạm trên `%TEMP%`/`/tmp` và 0 log; ảnh **vượt quá `4 MB`** (`> 4 MB`) ngắt luồng ngay và trả `413 PAYLOAD_TOO_LARGE` trong `tests/integration/test_cccd_zero_disk.py`
- [x] T015 [P] [US1] Viết kiểm thử hợp đồng Webhook thanh toán (chữ ký HMAC sai `401`, trùng `provider_txn_id`, đối chiếu 3 chiều sai tiền/sai mục, `provider_paid_at <= hold_expires_at` phòng trống vs phòng đã cấp khách khác `NEEDS_RECONCILIATION`) trong `tests/integration/test_payment_webhooks.py`

### Triển khai cho User Story 1
- [x] T016 [P] [US1] Cài đặt `app/services/availability_service.py`: tra cứu lịch trống công khai theo ngày/giờ VN (`+15 phút` đệm), kiểm tra lại lịch/giá khi khách quay lại từ đăng nhập và thu hồi lười (`lazy expiry`) lượt giữ quá 10 phút
- [x] T017 [P] [US1] Cài đặt `app/services/cccd_ram_reader.py`: đọc trực tiếp `request.stream()` vào `bytearray` giới hạn cứng `4 MB` (cấm `UploadFile`), kiểm tra magic bytes, gọi `CccdAgeReaderPort` đọc ngày sinh kiểm tra đủ 18 tuổi, lưu `age_verification_records` và xóa trắng `bytearray.clear()` trong `finally`
- [x] T018 [US1] Cài đặt `app/services/booking_service.py`: tạo bản nháp (`Booking.guest_user_id`), kiểm tra `User.debt_blocked == False` (`data-model.md`), lưu `booking_rule_snapshots` (`BookingRuleSnapshot.cancellation_policy_snapshot_json`), khóa slot nguyên tử `BOOKING_HOLD` 10 phút (`RoomScheduleSlot.hold_expires_at`) khi bấm bắt đầu thanh toán cọc và tạo `payment_intents` (`DEPOSIT_50`)
- [x] T019 [US1] Cài đặt `app/services/payment_service.py`: xác thực chữ ký webhook, kiểm tra duy nhất `PaymentTransaction.provider_txn_id`, đối chiếu 3 chiều `payment_intents`, xử lý tách `provider_paid_at` vs `webhook_received_at`, xác nhận `CONFIRMED` và lập `scheduled_jobs` (`DELIVER_CHECKIN_CODE`, `ACTIVATE_ACCESS_CODE`, `MARK_CLEANING_AT_CHECKOUT`, `EXPIRE_ACCESS_CODE`)
- [x] T020 [US1] Cài đặt `app/api/public_routes.py` và `app/api/webhook_routes.py` cho các endpoint công khai, đặt nháp, stream CCCD, tạo lệnh cọc 50% và webhook thanh toán theo `contracts/rest-api.md`
- [x] T021 [US1] Xây dựng giao diện Mobile-first Hướng 2 (`360px`) trong `app/web/templates/guest/` (`rooms_list.html` với chip gói 2×2/cuộn ngang & bộ lọc thu gọn, `room_detail.html` với nhãn `Tiền cọc 50% để xác nhận đặt phòng` + dòng riêng dự kiến gửi mã `11:45`, `auth_return.html` có banner yêu cầu xác nhận lại nếu giá/lịch vừa đổi sau đăng nhập, `verify_deposit.html` chỉ có nút `Quét CCCD` và chỉ bật đồng hồ 10 phút khi bấm bắt đầu cọc) — tuân thủ `UI UX Pro Max`: `inputmode="tel"`/`"numeric"` cho ô SĐT, `role="alert"` + `aria-describedby` cho thông báo lỗi inline, `overscroll-behavior: contain` chống kéo làm mới nhầm

**Checkpoint**: Hoàn tất MVP Đặt phòng & Cọc 50%. Có thể chạy thử độc lập toàn bộ luồng trước khi nhận mã cửa.

---

## Phase 4: [US2] Luồng Khách (Phần 2) — Cấp Mã 6 Chữ số (T-15p), Tự Check-in Mở cửa Lần đầu & Thanh toán 50% Còn lại (Priority: P1 🎯 MVP)

**Mục tiêu**: Ngay sau cọc 50%, sinh mã 6 chữ số (khác mã liền trước) và đồng bộ khóa (`SYNCED`). Gửi mã ở `T-15 phút` (hoặc ngay khi đặt sát giờ) không phụ thuộc 50% còn lại. Đúng giờ nhận & phòng `READY` mới `ACTIVATED` (nếu chưa `READY` -> báo khách & đưa 3 lựa chọn xử lý). Chỉ sau lần mở cửa thành công đầu tiên bằng mã lượt đặt mới ghi nhận `CHECKED_IN` và tạo duy nhất 1 yêu cầu thu `REMAINING_50` (`Chờ thanh toán`).

**Kiểm thử độc lập**: Kiểm chứng trọn vẹn 3 mốc `11:45` (gửi mã sau cọc 50%) → `12:00` (`ACTIVATED` khi `READY` nhưng chưa check-in, chưa hiện nút trả 50%) → `12:03` (mở cửa lần đầu mới ghi nhận check-in & bật đúng 1 yêu cầu `REMAINING_50`), kể cả nhánh `12:00` phòng chưa sẵn sàng và lỗi đồng bộ khóa.

### Kiểm thử cho User Story 2
- [x] T022 [P] [US2] Viết kiểm thử vòng đời mã cửa (`SYNCED` → `ACTIVATED` khi `READY` → `EXPIRED`/`REVOKED`), mốc `11:45 – 12:00 – 12:03`, đặt sát giờ `< 15p`, phòng chưa `READY` lúc `12:00`, nhập sai mã không tính check-in và khóa mất mạng giữ hạn RTC trong `tests/integration/test_lock_and_temp_code.py`
- [x] T023 [P] [US2] Viết kiểm thử khôi phục `scheduled_jobs` sau khi khởi động lại tiến trình (không gửi mã 2 lần và không cấp mã cho lượt đã hủy) trong `tests/integration/test_scheduler_recovery.py`

### Triển khai cho User Story 2
- [x] T024 [US2] Cài đặt `app/services/access_code_service.py`: sinh mã 6 chữ số khác `Room.last_checkin_pin_hash` (`data-model.md`), mã hóa `AES-256-GCM` vào `AccessCode.encrypted_pin`, đồng bộ qua `SmartLockPort`, gửi mã ở `T-15p` khi đã cọc 50% + `SYNCED`, kích hoạt `ACTIVATED` khi chạm `valid_from` và phòng `READY`, cảnh báo & bật nút `Gọi quản lý` khi `SYNC_FAILED`
- [x] T025 [US2] Cài đặt luồng nhận sự kiện mở khóa (`handle_unlock_event` trong `app/services/access_code_service.py` & `app/api/webhook_routes.py`): khử trùng `LockUnlockEvent.provider_event_id`, bỏ qua `DENIED_WRONG_PIN` và `SUCCESS_TEMP_PIN`; với `SUCCESS_BOOKING_PIN` lần đầu, chuyển phòng sang `OCCUPIED`, gọi `PaymentService.create_unique_remaining_request()` tạo tối đa 1 lệnh `REMAINING_50` (`uq_single_remaining_request_per_booking`) và chuyển `Booking.remaining_payment_status = 'AWAITING_PAYMENT'` (`Chờ thanh toán`)
- [x] T026 [US2] Cài đặt endpoint & dịch vụ thanh toán 50% còn lại (`POST /api/v1/bookings/{code}/remaining-payment-intents`), báo lỗi khóa (`report-lock-issue`) và xử lý nhánh phòng dọn trễ (`POST .../late-cleaning-resolution`: bù giờ / đổi phòng / hoàn 100% cọc) trong `app/api/public_routes.py` và `app/services/booking_service.py`
- [x] T027 [US2] Xây dựng giao diện chi tiết lượt đặt & mã cửa Hướng 2 (`app/web/templates/guest/booking_detail.html`): hiển thị 6 ô mã PIN `JetBrains Mono` (ghi chú mã minh họa trên bản mẫu), trạng thái `Chờ thanh toán` + nút `Thanh toán 50% còn lại` (`48px`), 3 lựa chọn khi phòng chưa sẵn sàng lúc `12:00`, nút `Gọi quản lý`, nút `Đăng xuất`, và chỉ hiện khối `Chế độ mô phỏng` tua giờ khi `APP_ENV in ("development", "test")`

**Checkpoint**: Hoàn tất toàn bộ luồng Khách ưu tiên từ đặt phòng → cọc 50% → nhận mã → tự check-in → thanh toán 50% còn lại.

---

## Phase 5: [US3] Vận hành Nhân viên Dọn phòng, Trả phòng sớm & Gia hạn Lưu trú (Priority: P2)

**Mục tiêu**: Phân tách rõ phân hệ **Nhân viên dọn phòng (`HOUSEKEEPING_STAFF`)**: xem danh sách phòng `CLEANING_PENDING`, vào phòng bằng `STAFF_CLEANING_PIN` / chìa cơ (không xem được mã khách/CCCD/doanh thu), xác nhận dọn xong theo điều kiện kép (`EXPIRED`/`REVOKED` + đã dọn); khách báo trả sớm thu hồi mã ngay (`REVOKED`); khách gia hạn kiểm tra `+15 phút` đệm mới.

**Kiểm thử độc lập**: Kiểm thử quyền vào phòng để dọn (`STAFF_CLEANING_PIN` chỉ mở khi `CLEANING_PENDING`, nhân viên bị chặn `403` khi gọi API xem mã khách/admin), trả phòng sớm thu hồi mã khách ngay (`REVOKED`), điều kiện kép `15:10` vs `15:25`, và gia hạn hợp lệ vs trùng đệm `15 phút`.

### Kiểm thử cho User Story 3 (Bao gồm Quyền vào phòng để dọn)
- [x] T028 [P] [US3] Viết kiểm thử quyền vào phòng để dọn & điều kiện kép trong `tests/integration/test_housekeeping_access.py`: kiểm chứng `STAFF_CLEANING_PIN` (`Room.staff_cleaning_pin_hash`) chỉ mở được khi `Room.readiness_status == 'CLEANING_PENDING'` (bị từ chối khi `OCCUPIED` hoặc `READY`), trả phòng sớm thu hồi ngay mã khách cũ (`REVOKED`), và nhân viên bị chặn `403 Forbidden` khi truy cập dữ liệu mã cửa khách, CCCD hay doanh thu

### Triển khai cho User Story 3
- [x] T029 [US3] Cài đặt `app/services/housekeeping_service.py`: xử lý khách báo trả phòng sớm (thu hồi ngay mã khách `REVOKED` trước khi dọn), tự động chuyển `CLEANING_PENDING` lúc `check_out_at`, xác thực quyền `cleaning:view` / `cleaning:confirm`, thực thi điều kiện kép `try_transition_to_ready()` (kích hoạt ngay mã khách kế tiếp nếu đã tới giờ), và thông báo dọn trễ
- [x] T030 [US3] Cài đặt quy trình gia hạn lưu trú (`request_extension` trong `app/services/booking_service.py` & `app/api/public_routes.py`): kiểm tra khoảng ở thêm + `15 phút` đệm mới trên `room_schedule_slots`, chỉ cập nhật `Booking.check_out_at`, `Booking.buffer_end_at` và `AccessCode.valid_until` sau khi webhook thanh toán `EXTENSION_FEE` thành công
- [x] T031 [US3] Cài đặt API Nhân viên dọn phòng `app/api/staff_routes.py` (`GET /api/v1/staff/cleaning-tasks`, `POST /api/v1/staff/rooms/{room_id}/confirm-cleaned` gắn `RbacPermissionGuard`) và giao diện thu gọn `app/web/templates/staff/cleaning.html` (`360px`, nút `48px` `Xác nhận đã dọn xong`, hiển thị hướng dẫn dùng `STAFF_CLEANING_PIN` / chìa cơ)

---

## Phase 6: [US4] Phân hệ Chủ Homestay & Quản lý — RBAC, Lịch phòng, Check-in Thủ công & Đối soát (Priority: P2)

**Mục tiêu**: Phân tách rõ ranh giới quyền hạn: **Chủ Homestay (`OWNER`)** kế thừa toàn quyền Quản lý, độc quyền quản lý tài khoản nội bộ & phân quyền RBAC chi tiết (`users:manage_rbac`) và phê duyệt chính sách cơ sở; **Quản lý (`MANAGER`)** chỉ cấu hình phòng/giá/nội quy/SĐT/bảo trì khi được cấp quyền `settings:manage`, và thực hiện vận hành theo các quyền được cấp (lưới lịch qua ngày `08:00 → 12:00` hôm sau, bảng 6 trạng thái ẩn/khóa nút theo điều kiện, check-in thủ công, hủy/đổi/`NO_SHOW`, đối soát `NEEDS_RECONCILIATION`, nhật ký thao tác 0 số PIN).

**Kiểm thử độc lập**: Kiểm thử RBAC phía máy chủ (`401/403`) cho từng vai trò (bao phủ đủ 4 quyền mã tạm), và kiểm thử **check-in thủ công trùng đồng thời với sự kiện mở cửa từ khóa** đảm bảo chỉ tạo duy nhất 1 yêu cầu `REMAINING_50`.

### Kiểm thử Bắt buộc cho User Story 4 (RBAC & Check-in Thủ công Trùng Sự kiện Khóa)
- [x] T032 [P] [US4] Viết kiểm thử **phân quyền phía máy chủ (RBAC)** trong `tests/integration/test_rbac_authorization.py`: kiểm chứng `GUEST` không xem/thao tác được lượt đặt của người khác và bị `403` với mọi `/api/v1/staff/*`, `/api/v1/admin/*`; `HOUSEKEEPING_STAFF` bị `403` với `/api/v1/admin/*`; `MANAGER` thiếu từng quyền chi tiết (bao phủ đủ cả 4 quyền mã tạm **`temp_code:approve`**, **`temp_code:view`**, **`temp_code:reset`**, **`temp_code:revoke`**, cùng `booking:confirm_checkin`, `booking:reconcile`, `settings:manage`) bị `403`; và chỉ duy nhất `OWNER` được gọi `/api/v1/admin/users/*`
- [x] T033 [P] [US4] Viết kiểm thử **check-in thủ công trùng với sự kiện từ khóa** trong `tests/integration/test_manual_checkin_race.py`: kiểm chứng đủ 3 tình huống (1) Quản lý bấm `confirm-checkin` trước rồi khóa gửi bù sự kiện `SUCCESS_BOOKING_PIN` sau, (2) khóa gửi `SUCCESS_BOOKING_PIN` trước rồi quản lý gọi `confirm-checkin` sau, và (3) **hai yêu cầu xảy ra đồng thời thực sự** (`asyncio.gather` giữa `confirm-checkin` và webhook `SUCCESS_BOOKING_PIN`) → kết quả chỉ tồn tại đúng 1 lệnh `REMAINING_50` (`uq_single_remaining_request_per_booking`), không lỗi 500, không gửi thông báo lặp và ghi `AuditLog` đầy đủ

### Triển khai cho Chủ Homestay (OWNER) & Quản lý (MANAGER)
- [x] T034 [US4] **[Chủ Homestay — OWNER]** Cài đặt API và màn hình quản trị tài khoản nội bộ & phân quyền RBAC chi tiết (`GET/POST /api/v1/admin/users`, `PATCH /api/v1/admin/users/{id}/permissions` yêu cầu `role == OWNER` và quyền `users:manage_rbac`) trong `app/api/admin_routes.py` và `app/web/templates/admin/users_rbac.html`, ghi vết thay đổi quyền vào `audit_logs`
- [x] T035 [US4] **[Chủ Homestay & Quản lý có quyền `settings:manage`]** Cài đặt API cấu hình phòng, giá 4 gói, nội quy chung/riêng (`house_rule_versions`), SĐT hỗ trợ (`Homestay.support_phone`), chính sách hủy cọc (`>=24h` 100%, `12h–<24h` 50%, `<12h`/`NO_SHOW` 0%), khung giờ chặn bảo trì (`maintenance_blocks`) trong `app/api/admin_routes.py` (kiểm tra quyền `settings:manage`; riêng phê duyệt chính sách mặc định cấp cơ sở do `OWNER` chốt)
- [x] T036 [US4] **[Quản lý có quyền vận hành]** Cài đặt đầy đủ các trường hợp trong `app/services/booking_service.py` & `app/services/payment_service.py`: (1) Khách hủy theo mốc snapshot `>=24h` (100%)/`12h–<24h` (50%)/`<12h` (0%), (2) **Hủy do Chủ/Homestay (sự cố kỹ thuật/khóa hỏng)** hoàn 100% toàn bộ tiền đã trả hoặc đổi phòng tương đương, (3) **Trả phòng sớm sau check-in** thu hồi ngay mã khách (`REVOKED`), không hoàn tiền gói và giữ nghĩa vụ trả 50% còn lại, (4) Đổi lịch/đổi phòng (thu hồi mã cũ, hủy job cũ, cấp mã mới), (5) Đánh dấu `NO_SHOW` (0% hoàn cọc, không tự động thu thêm 50% còn lại), (6) Check-in thủ công lũy đẳng (`confirm-checkin`) và đối soát `NEEDS_RECONCILIATION`
- [x] T037 [US4] **[Quản lý — Giao diện Desktop & Mobile `360px`]** Xây dựng giao diện bảng điều hành `app/web/templates/admin/dashboard.html` bám sát bản mẫu đã duyệt (`smart_homestay_admin_desktop_prototype.html` & `11_mobile_360_bottom_sheet.png`): trục lịch qua ngày `08:00 (13/12) → 12:00 (14/12)`, callout `10 phút`, bảng 6 trạng thái **ẩn/khóa nút `Check-in thủ công` và `Khách không đến` theo trạng thái hợp lệ**, danh sách thẻ phòng & **Bottom Sheet `360px`**, nút `Phân quyền RBAC` (chỉ hiện cho `OWNER`) và bảng Nhật ký thao tác (0 số PIN)

---

## Phase 7: [US5] Hỗ trợ Khách — Bỏ quên đồ & Mã tạm 6 Chữ số (RBAC) (Priority: P3)

**Mục tiêu**: Khách gửi yêu cầu bỏ quên đồ; Quản lý có quyền duyệt khi phòng `READY` và không trùng lịch, xem mã tạm sau khi `SYNCED` (`temp_code:view`), đặt lại mã không ảnh hưởng lượt khác (`temp_code:reset`) và hoàn tất thu hồi an toàn (`temp_code:revoke`).

**Kiểm thử độc lập**: Kiểm thử từ chối cấp mã tạm khi phòng đang `OCCUPIED`/`CLEANING_PENDING`/trùng lịch, duyệt khung `16:00–16:10`, mở cửa bằng mã tạm không tính check-in, `Đặt lại mã` vô hiệu mã cũ, và `Hoàn tất` lúc `16:05` chỉ giải phóng lịch sau khi khóa xác nhận `REVOKED`.

- [x] T038 [P] [US5] Bổ sung kiểm thử bỏ quên đồ & phân quyền mã tạm (kể cả kịch bản khóa mất mạng giữ lịch tới `16:10` khi `REVOKE_PENDING`) trong `tests/integration/test_lost_item_temp_code.py`
- [x] T039 [US5] Cài đặt `app/services/lost_item_service.py`: kiểm tra quyền sở hữu lượt cũ của `GUEST`, khóa slot `LOST_ITEM_HOLD` theo đúng `[approved_start_at, approved_end_at)` khi phòng `READY`, tạo mã tạm 6 số độc lập (không chạm mã lượt khác), phân quyền `temp_code:approve`/`view`/`reset`/`revoke`, chỉ giải phóng slot sau xác nhận `REVOKED` và ghi `audit_logs` 0 chữ số PIN
- [x] T040 [US5] Cài đặt endpoints `POST /api/v1/support/lost-items` và `/api/v1/admin/lost-items/{id}/approve|reveal-code|reset-code|complete` trong `app/api/public_routes.py`, `app/api/admin_routes.py` và khối giao diện hỗ trợ trong `app/web/templates/guest/booking_detail.html` & `app/web/templates/admin/dashboard.html`

---

## Phase 8: [US6] Danh sách Người ở (`stay_guests`), Chính sách Hủy biên, Công nợ `OVERDUE_DEBT` & Lưu trữ Dữ liệu 12 Tháng (Priority: P2)

**Mục tiêu**: Tiếp tục thu thập danh sách người ở cùng (`stay_guests`, chỉ tạm hoãn gửi thông báo lưu trú lên cổng công an ở v1), xử lý hoàn chỉnh mốc hủy cọc `>= 24h` / `12h–<24h` / `< 12h` / `NO_SHOW` & hủy do chủ, theo dõi nợ 50% sau trả phòng (`OVERDUE_DEBT`), khóa/mở khóa `User.debt_blocked`, và thực thi chính sách lưu trữ dữ liệu cá nhân **12 tháng** đã được chủ homestay phê duyệt (phù hợp với mục đích xử lý theo Luật số `91/2025/QH15`).

**Kiểm thử độc lập**: Kiểm thử thu thập `stay_guests` (`<= max_guests`, `gender`, `CCCD`/`PASSPORT`), mốc biên đúng `24h00`, đúng `12h00`, `11h59`, `NO_SHOW` (không tự thu 50% còn lại), trả nợ gỡ `debt_blocked` và tác vụ `ANONYMIZE_EXPIRED_GUEST_DATA` ẩn danh hóa cả `bookings` lẫn `stay_guests` quá 12 tháng.

- [x] T041 [P] [US6] Viết kiểm thử thu thập `stay_guests` (`<= max_guests`, `CCCD`/`PASSPORT`), mốc biên hủy cọc (`24h`/`12h`/`<12h`/`NO_SHOW`), nhắc nợ `+2h`/`+24h`, tất toán gỡ `User.debt_blocked` và ẩn danh hóa 12 tháng trên cả `bookings` lẫn `stay_guests` trong `tests/integration/test_policy_debt_privacy.py`
- [x] T042 [US6] Cài đặt hoàn chỉnh luồng công nợ `OVERDUE_DEBT` (`REMIND_OVERDUE_DEBT` ở `0h`, `+2h`, `+24h`, bật `User.debt_blocked = TRUE`, `POST /api/v1/bookings/{code}/debt-settlement-intent` tự gỡ `debt_blocked = FALSE`, `GET /api/v1/admin/debts`) trong `app/services/payment_service.py` & `app/api/admin_routes.py`
- [x] T043 [US6] Cài đặt thu thập `stay_guests` (`POST/GET /api/v1/bookings/{code}/stay-guests` — chỉ thu thập thông tin người ở trong phạm vi v1, chưa gửi thông báo lưu trú lên cổng công an), `app/services/privacy_retention_service.py` và `POST /api/v1/guests/me/privacy-requests`: thực thi chính sách lưu trữ **12 tháng** do chủ homestay phê duyệt (phù hợp mục đích xử lý theo Luật `91/2025/QH15`) qua tác vụ `ANONYMIZE_EXPIRED_GUEST_DATA` tự động ẩn danh hóa cả `Booking` (`Booking.guest_full_name`, `Booking.guest_phone`, `Booking.anonymized_at`) lẫn `StayGuest` (`StayGuest.full_name`, `StayGuest.document_number_enc`, `StayGuest.date_of_birth`, `StayGuest.anonymized_at` trong `data-model.md`) sau 12 tháng kể từ ngày trả phòng (giữ nguyên chứng từ kế toán không chứa ảnh/CCCD thô)
- [x] T044 [US6] Xây dựng giao diện di động `360px` cho việc nhập danh sách người ở cùng và lấy sự đồng ý xử lý dữ liệu cá nhân theo [ui-design.md](./ui-design.md): `app/web/templates/guest/stay_guests.html` (checkbox đồng ý xử lý dữ liệu cá nhân bắt buộc trước khi cung cấp thông tin, biểu mẫu `Họ tên`, `Giới tính`, `Ngày sinh`, `Quốc tịch`, `CCCD`/`Hộ chiếu`, chặn vượt quá `Room.max_guests`), `app/web/templates/guest/privacy.html` (xem/sửa/rút đồng ý/yêu cầu xóa dữ liệu) và thẻ `OVERDUE_DEBT` + `debt_blocked` trên giao diện khách & quản lý

---

## Phase 9: Hoàn thiện, Kiểm định Toàn trình & Khóa Môi trường (Polish)

- [x] T045 [P] Viết kiểm thử đơn vị toàn diện cho `pricing.py`, `schedule.py`, `age_policy.py` và bộ lọc cấm chữ số PIN trong `audit_logs` tại `tests/unit/test_domain_rules.py`
- [x] T046 [P] Bổ sung/rà soát dữ liệu mẫu `app/cli.py` (`seed-demo`) cho đầy đủ kịch bản Phase 5–8 (công nợ `OVERDUE_DEBT`, yêu cầu bỏ quên đồ `#LR-018`)
- [x] T047 Chạy kiểm tra chất lượng mã nguồn (`ruff check app tests`, `mypy app`, `pytest -v`, kiểm thử đồng thời trên PostgreSQL thật `TEST_POSTGRES_DSN`) và đối chiếu toàn bộ kịch bản trong [quickstart.md](./quickstart.md) *(Đã đạt `ruff check app tests`, `mypy app`, toàn bộ `pytest -v` **46/46 PASSED** với `TEST_POSTGRES_DSN` trên **PostgreSQL 16.16**, và chạy bổ sung 2/2 `test_pg_concurrency.py` trên PostgreSQL 18.7)*
- [x] T048 Cập nhật ảnh chụp màn hình chạy thật vào Mục 5.4 và điền kết quả kiểm thử thực tế vào Chương 6 của báo cáo Word

---

## Phase 10: Đồng bộ Giao diện Web (Jinja2/HTMX/Tailwind) theo Figma Mới Nhất

**Mục tiêu**: Đồng bộ toàn bộ giao diện web thật (`app/web/`) với bản thiết kế Figma đã chốt (`5FUMCYX2hawZezUkEboZa5`), giữ nguyên dữ liệu giá từ backend, bảo mật RBAC, xử lý CCCD trên RAM, thanh toán idempotent và dùng vùng an toàn (`safe-area`) chuẩn web di động (không vẽ thanh trạng thái sóng/pin giả).

- [x] T049 [P] Mở rộng `AvailabilityService` (`app/services/availability_service.py`) và `app/web/routes.py`: tính và trả về trạng thái phòng bận chi tiết (`Có khách đến ...`, `Đang dọn đến ...`, `Có thể đặt từ ...`), giờ đặt sớm nhất = `max(checkout + 15p đệm, ready_at)`, và bổ sung route `/account` + trang danh sách đặt phòng cho khách hàng.
- [x] T050 Đồng bộ khung dùng chung `app/web/templates/base.html` (safe-area, Avatar chữ cái đầu khi đăng nhập, Bottom Navigation Bar `Tìm phòng / Đặt phòng / Tài khoản`), `rooms_list.html` (chọn ngày/giờ tương tác, 4 chip gói, timeline, ảnh phòng, khóa nút chọn phòng đang bận) và `room_detail.html` (gallery 4 góc phòng, mô tả chi tiết, định dạng giá `xxx.000đ` đồng nhất).
- [x] T051 Đồng bộ luồng đặt phòng & thanh toán của khách trong `auth_return.html` (giữ lựa chọn 10 phút, tạo tài khoản không cần CCCD), `verify_deposit.html` (ngữ cảnh đặt phòng, khối kiểm tra thông tin đặt phòng, ngôn ngữ tự nhiên, màn kết quả thành công/thất bại), `booking_detail.html`, `stay_guests.html` và `privacy.html` (bỏ thuật ngữ kỹ thuật, tách nút rõ nghĩa).
- [x] T052 Đồng bộ giao diện Quản lý Desktop & Mobile (`app/web/templates/admin/dashboard.html`, `users_rbac.html`) và Nhân viên dọn phòng (`app/web/templates/staff/cleaning.html`): Việt hóa toàn bộ trạng thái, tách nút đơn chức năng, hoàn thiện Mobile Dashboard + Bottom Sheet có lớp phủ tối, giữ nguyên RBAC `OWNER`/`MANAGER`.
- [x] T053 Bổ sung/cập nhật kiểm thử tự động cho logic giờ đặt sớm nhất (checkout + 15p đệm vs phòng dọn muộn) và các route web mới (`/account`, API availability trả về `earliest_available_at`) trong `tests/unit/` và `tests/integration/`.
- [ ] T054 Chạy `ruff check app tests`, `mypy app`, `pytest -v` (với PostgreSQL 16 qua `TEST_POSTGRES_DSN`); khởi chạy server thật chụp ảnh `360px` và `Desktop`, kiểm tra toàn trình các luồng và hoàn thiện báo cáo.
- [x] T055 Lưu số CCCD chỉ sau xác minh đủ tuổi và đồng ý, mã hóa AES-256-GCM bằng khóa riêng, xóa sau 12 tháng, cập nhật migration, thông báo đồng ý và kiểm thử mã hóa/ẩn danh hóa trong `app/services/document_crypto.py`, `app/services/cccd_ram_reader.py`, `app/services/privacy_retention_service.py` và `tests/`.

---

## Phase 11: Kết nối thanh toán chuyển khoản thật qua SePay

**Mục tiêu**: Dùng adapter SePay thay cho adapter giả lập khi được cấu hình, sinh QR điền sẵn số tiền và mã lệnh thu, xác thực webhook bằng HMAC-SHA256, đối chiếu đúng tài khoản, lệnh thu và số tiền, đồng thời giữ giao dịch lũy đẳng.

- [x] T056 [P] Viết kiểm thử SePay cho QR động, HMAC đúng/sai và timestamp phát lại, tài khoản nhận sai, số tiền sai, giao dịch đến muộn và webhook lặp trong `tests/integration/test_sepay_live_payments.py`
- [x] T057 Bổ sung cấu hình `PAYMENT_PROVIDER=sepay`, HMAC-SHA256 bắt buộc ở production, khóa sandbox khi dùng thanh toán thật và chọn đúng adapter trong `app/config.py` và `app/adapters/registry.py`
- [x] T058 Hoàn thiện `SePayPaymentAdapter` và `app/api/webhook_routes.py`: QR động, xác thực chữ ký trên raw body, chống phát lại, ánh xạ giao dịch từ SePay, xử lý tiền sai/tiền muộn theo PaymentService và phản hồi webhook đúng hợp đồng
- [x] T059 Kết nối QR SePay cho tiền cọc, 50% còn lại, phí gia hạn và tất toán nợ trong `app/api/public_routes.py` cùng giao diện khách; cập nhật `.env.example`, hợp đồng tích hợp và `quickstart.md`
- [x] T060 Chạy kiểm tra chất lượng: `ruff check app tests` đạt, `mypy app` đạt, toàn bộ `pytest` đạt **82 passed, 1 skipped**; bài PostgreSQL bị bỏ qua do không có `TEST_POSTGRES_DSN` trong môi trường hiện tại. Hướng dẫn đã ghi rõ cấu hình tài khoản và webhook thật còn cần nhập trong Northflank. Chưa chạy giao dịch ngân hàng thật.

---

## Phụ thuộc & Thứ tự Thực hiện (Dependencies & Execution Order)

1. **Thứ tự bắt buộc**: `Phase 1 (Setup)` → `Phase 2 (Foundational: DB, Auth/RBAC, Mock, Worker)` → `Phase 3 [US1] (Cọc 50% MVP)` → `Phase 4 [US2] (Mã 6 số, Tự check-in & Thu 50% còn lại MVP)`.
2. **Triển khai song song sau MVP**: Sau khi xong Phase 4, các nhóm tác vụ `Phase 5 [US3]` (Nhân viên dọn phòng & Gia hạn), `Phase 6 [US4]` (Chủ & Quản lý), `Phase 7 [US5]` (Mã tạm bỏ quên đồ) và `Phase 8 [US6]` (Chính sách hủy, Công nợ & Luật 91/2025/QH15) có thể thực hiện tuần tự hoặc song song theo từng phân hệ.
3. **Phạm vi MVP đề xuất**: Hoàn thành `Phase 1 → Phase 4` (`T001` – `T027`) để có ngay luồng Khách đầu-cuối từ xem phòng công khai đến thanh toán 50% còn lại sau check-in.

### Ví dụ Chạy Song song (Parallel Execution)
- Trong **Phase 2**: `T007` (Domain rules), `T008` (AuditService), `T010` (Ports) và `T011` (Mock Adapters) viết ở các tệp độc lập nên chạy song song ngay sau `T001`–`T003`.
- Trong **Phase 3 [US1]**: Các bài kiểm thử `T013`, `T014`, `T015` chạy song song trước khi cài đặt `T016`–`T021`.
- Trong **Phase 6 [US4]**: Kiểm thử RBAC (`T032`) và kiểm thử check-in thủ công trùng sự kiện khóa (`T033`) chạy song song với việc dựng giao diện quản trị (`T037`).
