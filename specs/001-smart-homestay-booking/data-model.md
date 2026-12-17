# Mô hình Cơ sở Dữ liệu & Máy Trạng thái: Smart Homestay (Bản Hiệu chỉnh)

**Tính năng**: `001-smart-homestay-booking`  
**Ngày cập nhật**: 2026-12-13  
**Quy chuẩn áp dụng**:
- **Thời gian**: Mọi cột thời điểm (`*_at`) lưu chuẩn `TIMESTAMPTZ` (ISO 8601) và xử lý nghiệp vụ thống nhất theo múi giờ Việt Nam (`Asia/Ho_Chi_Minh`, `UTC+7`).
- **Tiền tệ**: Mọi cột số tiền (`*_vnd`) lưu kiểu số nguyên `INTEGER` / `BIGINT` đơn vị **đồng (VNĐ)**, cấm dùng `FLOAT`/`DOUBLE`.
- **Bảo mật CCCD & Mã cửa**: Không lưu ảnh CCCD dưới mọi hình thức; mã cửa 6 chữ số chỉ lưu bản mã hóa `AES-256-GCM` (`encrypted_pin`) và mã băm (`pin_hash` dùng chống trùng mã lượt liền trước); bảng `audit_logs` **không lưu bất kỳ chữ số nào của mã cửa** (kể cả 2 số đuôi).

---

## 1. Sơ đồ Quan hệ Thực thể Tổng quan (ER Diagram)

```mermaid
erDiagram
    HOMESTAYS ||--o{ ROOMS : "có nhiều"
    HOMESTAYS ||--o{ USERS : "phân quyền"
    HOMESTAYS ||--o{ HOUSE_RULE_VERSIONS : "ban hành"

    ROOMS ||--o{ ROOM_PACKAGE_PRICES : "cấu hình 4 gói"
    ROOMS ||--o{ HOUSE_RULE_VERSIONS : "quy định riêng"
    ROOMS ||--o{ ROOM_SCHEDULE_SLOTS : "khóa lịch nguyên tử"
    ROOMS ||--o{ BOOKINGS : "nhận đặt phòng"
    ROOMS ||--o{ ACCESS_CODES : "đồng bộ khóa"
    ROOMS ||--o{ MAINTENANCE_BLOCKS : "chặn bảo trì"

    BOOKINGS ||--|| AGE_VERIFICATION_RECORDS : "đọc ngày sinh kiểm tra 18+"
    BOOKINGS ||--|| BOOKING_RULE_SNAPSHOTS : "chốt nội quy & chính sách"
    BOOKINGS ||--o{ PAYMENT_INTENTS : "phát hành lệnh thu"
    BOOKINGS ||--o{ PAYMENT_TRANSACTIONS : "đối chiếu giao dịch"
    BOOKINGS ||--o{ BOOKING_EXTENSIONS : "gia hạn"
    BOOKINGS ||--o{ ACCESS_CODES : "cấp mã check-in"
    BOOKINGS ||--o{ LOCK_UNLOCK_EVENTS : "ghi nhận mở cửa lần đầu"
    BOOKINGS ||--o{ LOST_ITEM_REQUESTS : "đối chiếu khách cũ"
    BOOKINGS ||--o| ROOM_SCHEDULE_SLOTS : "chiếm khung giờ + 15m đệm"
    BOOKINGS ||--o{ SCHEDULED_JOBS : "lịch tác vụ bền vững"

    LOST_ITEM_REQUESTS ||--o{ ACCESS_CODES : "cấp/đặt lại mã tạm"
    LOST_ITEM_REQUESTS ||--o| ROOM_SCHEDULE_SLOTS : "giữ đúng giờ hẹn"
    MAINTENANCE_BLOCKS ||--|| ROOM_SCHEDULE_SLOTS : "chặn đúng giờ bảo trì"

    USERS ||--o{ BOOKINGS : "khách đặt phòng"
    USERS ||--o{ AUDIT_LOGS : "ghi vết thao tác không chứa PIN"
```

---

## 2. Chi tiết Các Bảng Dữ liệu

### 2.1. `homestays` & `users`
- **`homestays`**:
  - `id` (`UUID PK`), `name` (`VARCHAR(150)`), `support_phone` (`VARCHAR(20) NOT NULL`), `cancellation_policy_json` (`JSONB NOT NULL`), `policy_text_vi` (`TEXT NOT NULL`), `current_general_rule_version_id` (`UUID FK -> house_rule_versions.id`), `updated_at` (`TIMESTAMPTZ`).
- **`users`** *(Tài khoản Khách hàng, Chủ homestay, Quản lý & Nhân viên dọn phòng)*:
  - `id` (`UUID PK`), `homestay_id` (`UUID FK NULL` — gắn cơ sở với nhân sự nội bộ, `NULL` hoặc đa cơ sở với tài khoản khách hàng), `email_or_phone` (`VARCHAR(100) UNIQUE NOT NULL`), `full_name` (`VARCHAR(120) NOT NULL`), `phone` (`VARCHAR(20) NOT NULL`), `password_hash` (`VARCHAR(255) NOT NULL` — hash mới dùng **`Argon2id` (`m=19456 KiB, t=2, p=1`)** với salt riêng; hash `bcrypt` cũ được xác minh rồi tự nâng cấp khi đăng nhập thành công; tuyệt đối không lưu plaintext và không trả ra API), `role` (`VARCHAR(30) NOT NULL` — `GUEST`, `OWNER`, `MANAGER`, `HOUSEKEEPING_STAFF`), `permissions_json` (`JSONB NOT NULL` — tách rõ `temp_code:approve`, `temp_code:view`, `temp_code:reset`, `temp_code:revoke`, `booking:reconcile`, `booking:confirm_checkin`, `settings:manage`, `cleaning:view`, `cleaning:confirm`, `users:manage_rbac`, `audit:view`), `debt_blocked` (`BOOLEAN NOT NULL DEFAULT FALSE` — khóa quyền tạo lượt đặt mới khi tài khoản còn khoản nợ `OVERDUE_DEBT` chưa tất toán), `is_active` (`BOOLEAN`), `created_at` (`TIMESTAMPTZ`).

### 2.2. `rooms`, `room_package_prices`, `house_rule_versions` & `booking_rule_snapshots`
- **`rooms`**:
  - `id` (`UUID PK`), `homestay_id` (`UUID FK`), `code` (`VARCHAR(30) UNIQUE`), `name` (`VARCHAR(120)`), `description` (`TEXT`), `max_guests` (`INTEGER > 0`), `smart_lock_device_id` (`VARCHAR(100)`), `lock_capabilities_json` (`JSONB NOT NULL` — khai báo `supports_remote_suspend_resume`, `has_onboard_rtc_expiry`), `readiness_status` (`VARCHAR(30)` — `READY`, `OCCUPIED`, `CLEANING_PENDING`, `MAINTENANCE`), `extension_hourly_price_vnd` (`INTEGER >= 0`), `current_room_rule_version_id` (`UUID NULL`), `last_checkin_pin_hash` (`VARCHAR(128) NULL` — chống trùng mã lượt khách liền trước tại phòng này), `staff_cleaning_pin_hash` (`VARCHAR(128) NULL` — mã dọn phòng riêng của nhân viên, chỉ có hiệu lực mở cửa khi `readiness_status = 'CLEANING_PENDING'`, tách biệt hoàn toàn với mã check-in của khách), `is_published` (`BOOLEAN`).
- **`room_package_prices`**:
  - `id` (`UUID PK`), `room_id` (`UUID FK`), `package_code` (`HOURLY_3H` | `HOURLY_6H` | `HOURLY_12H` | `OVERNIGHT`), `duration_hours` (`3` | `6` | `12` | `NULL`), `price_vnd` (`INTEGER > 0`), `updated_at` (`TIMESTAMPTZ`). `UNIQUE (room_id, package_code)`.
- **`house_rule_versions`**:
  - `id` (`UUID PK`), `homestay_id` (`UUID`), `room_id` (`UUID NULL`), `version_number` (`INTEGER`), `content_vi` (`TEXT NOT NULL`), `created_by_user_id` (`UUID`), `created_at` (`TIMESTAMPTZ`).
- **`booking_rule_snapshots`**:
  - `id` (`UUID PK`), `booking_id` (`UUID UNIQUE FK -> bookings.id`), `general_rule_version_id` (`UUID`), `room_rule_version_id` (`UUID NULL`), `combined_rules_text_vi` (`TEXT NOT NULL`), `cancellation_policy_text_vi` (`TEXT NOT NULL`), `cancellation_policy_snapshot_json` (`JSONB NOT NULL`), `accepted_at` (`TIMESTAMPTZ NOT NULL`).

### 2.3. `bookings` & `age_verification_records`
- **`bookings`**:
  | Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
  |-----|-------------|-----------|-----------------|
  | `id` | `UUID` | `PK` | Định danh nội bộ lượt đặt |
  | `booking_code` | `VARCHAR(24)` | `UNIQUE, NOT NULL` | Mã lượt đặt hiển thị cho khách & đối chiếu hỗ trợ |
  | `guest_user_id` | `UUID` | `FK -> users.id, NOT NULL` | Tài khoản Khách hàng đã đăng nhập sở hữu lượt đặt (`FR-045`) |
  | `room_id` | `UUID` | `FK -> rooms.id, NOT NULL` | Phòng được đặt |
  | `guest_full_name` | `VARCHAR(120)` | `NOT NULL` | Họ tên khách đứng tên lượt đặt |
  | `guest_phone` | `VARCHAR(20)` | `NOT NULL` | Số điện thoại khách đặt |
  | `package_code` | `VARCHAR(20)` | `NOT NULL` | `HOURLY_3H`, `HOURLY_6H`, `HOURLY_12H`, `OVERNIGHT` |
  | `check_in_at` | `TIMESTAMPTZ` | `NOT NULL` | Giờ nhận phòng (`22:00` nếu gói `OVERNIGHT`) |
  | `check_out_at` | `TIMESTAMPTZ` | `NOT NULL` | Giờ trả phòng (`11:00` hôm sau nếu `OVERNIGHT`; cập nhật khi gia hạn đã thanh toán) |
  | `buffer_end_at` | `TIMESTAMPTZ` | `NOT NULL` | Luôn bằng `check_out_at + 15 phút` |
  | `quoted_total_vnd` | `INTEGER` | `NOT NULL` | Tổng tiền đã chốt khi bắt đầu thanh toán cọc + phí gia hạn đã xác nhận |
  | `deposit_required_vnd` | `INTEGER` | `NOT NULL` | Tiền cọc 50% |
  | `paid_amount_vnd` | `INTEGER` | `NOT NULL DEFAULT 0` | Tổng tiền đã thu hợp lệ |
  | `refunded_amount_vnd` | `INTEGER` | `NOT NULL DEFAULT 0` | Tổng tiền đã hoàn |
  | `hold_expires_at` | `TIMESTAMPTZ` | `NULL` | Hạn giữ phòng 10 phút khi chờ thanh toán cọc |
  | `lifecycle_status` | `VARCHAR(30)` | `NOT NULL` | `DRAFT`, `STOPPED_UNDERAGE`, `PENDING_DEPOSIT`, `HOLD_EXPIRED`, `CONFIRMED`, `CHECKED_IN`, `COMPLETED`, `CANCELLED`, `RESCHEDULED`, `NO_SHOW` |
  | `age_check_status` | `VARCHAR(30)` | `NOT NULL` | **[1/6]** `UNVERIFIED`, `VERIFIED_ADULT`, `REJECTED_UNDERAGE` |
  | `deposit_status` | `VARCHAR(30)` | `NOT NULL` | **[2/6]** `UNPAID`, `PAID`, `EXPIRED`, `NEEDS_RECONCILIATION`, `REFUNDED`, `FORFEITED` |
  | `remaining_payment_status` | `VARCHAR(30)` | `NOT NULL` | **[3/6]** `NOT_REQUESTED` (chưa check-in), `AWAITING_PAYMENT` (**`Chờ thanh toán`** sau khi check-in), `PAID` (`Đã thanh toán đủ`) |
  | `lock_sync_status` | `VARCHAR(30)` | `NOT NULL` | **[4/6]** `NOT_CREATED`, `PENDING_SYNC`, `SYNCED`, `ACTIVATED`, `SYNC_FAILED`, `REVOKED` |
  | `code_delivery_status` | `VARCHAR(30)` | `NOT NULL` | **[5/6]** `PENDING_CONDITIONS`, `SCHEDULED`, `DELIVERED`, `WITHHELD_LOCK_ERROR`, `REVOKED` |
  | `cleaning_status` | `VARCHAR(30)` | `NOT NULL` | **[6/6]** `NOT_STARTED`, `CLEANING_PENDING`, `CLEANED` |
  | `checked_in_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm ghi nhận check-in thành công (mở cửa lần đầu bằng mã lượt đặt hoặc quản lý xác nhận thủ công) |
  | `checkin_source` | `VARCHAR(30)` | `NULL` | `LOCK_FIRST_UNLOCK` hoặc `MANAGER_MANUAL` |
  | `checkin_confirmed_by_user_id` | `UUID` | `FK -> users.id, NULL` | Quản lý thực hiện xác nhận check-in thủ công (nếu `checkin_source = 'MANAGER_MANUAL'`) |
  | `cleaning_confirmed_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm xác nhận đã dọn xong |
  | `cleaning_confirmed_by` | `UUID` | `FK -> users.id, NULL` | Người xác nhận đã dọn xong |
  | `no_show_marked_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm đánh dấu khách không đến |
  | `no_show_reason` | `TEXT` | `NULL` | Lý do & phương án xử lý tiền cọc khi không đến |

- **`age_verification_records`** *(Tính năng xác minh tuổi qua CCCD — không có cột ảnh hoặc ngày sinh trích xuất)*:
  - `id` (`UUID PK`), `booking_id` (`UUID UNIQUE FK -> bookings.id`), `status` (`UNVERIFIED` | `VERIFIED_ADULT` | `REJECTED_UNDERAGE`), `is_adult` (`BOOLEAN NULL`), `attempt_count` (`INTEGER DEFAULT 0`), `checked_at` (`TIMESTAMPTZ NOT NULL`), `image_consent_at` (`TIMESTAMPTZ NULL`), `image_consent_by_user_id` (`UUID FK -> users.id NULL`), `image_consent_version` (`VARCHAR(40) NULL`), `document_number_enc` (`TEXT NULL` — số CCCD chỉ lưu ciphertext AES-256-GCM khi khách đồng ý và xác minh đủ tuổi; xóa sau 12 tháng kể từ checkout).

### 2.4. `room_schedule_slots` (Chống Đặt Trùng Lịch Phòng)
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
|-----|-------------|-----------|-----------------|
| `id` | `UUID` | `PK` | Định danh khoảng chiếm lịch |
| `room_id` | `UUID` | `FK -> rooms.id, NOT NULL` | Phòng áp dụng |
| `slot_type` | `VARCHAR(30)` | `NOT NULL` | `BOOKING_HOLD`, `BOOKING_CONFIRMED`, `LOST_ITEM_HOLD`, `MAINTENANCE_BLOCK` |
| `occupied_start_at` | `TIMESTAMPTZ` | `NOT NULL` | Mốc bắt đầu chiếm lịch |
| `occupied_end_at` | `TIMESTAMPTZ` | `NOT NULL CHECK (> occupied_start_at)` | Với `BOOKING_HOLD` và `BOOKING_CONFIRMED`: bằng **`check_out_at + 15 phút`**; với `LOST_ITEM_HOLD` và `MAINTENANCE_BLOCK`: bằng **đúng thời điểm kết thúc được duyệt riêng** (`approved_end_at` / `block_end_at`) |
| `hold_expires_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm hết hạn giữ chỗ 10 phút (chỉ áp dụng cho `BOOKING_HOLD`) |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Đang giữ/chiếm lịch hiệu lực |
| `booking_id` | `UUID` | `FK -> bookings.id, NULL` | Lượt đặt sở hữu slot |
| `lost_item_request_id` | `UUID` | `FK -> lost_item_requests.id, NULL` | Yêu cầu lấy đồ sở hữu slot |
| `maintenance_block_id` | `UUID` | `FK -> maintenance_blocks.id, NULL` | Lịch bảo trì sở hữu slot |

**Cưỡng chế ở tầng Cơ sở Dữ liệu**:
- **PostgreSQL (Chuẩn vận hành & Kiểm thử đồng thời)**:
  ```sql
  CREATE EXTENSION IF NOT EXISTS btree_gist;
  ALTER TABLE room_schedule_slots
    ADD CONSTRAINT excl_room_active_time_overlap
    EXCLUDE USING gist (
      room_id WITH =,
      tstzrange(occupied_start_at, occupied_end_at, '[)') WITH &&
    ) WHERE (is_active = TRUE);
  ```
- **SQLite (Bản chạy demo cục bộ)**: Bật `WAL` + `PRAGMA busy_timeout = 5000`, bắt ngoại lệ `SQLITE_BUSY` để retry giao dịch `BEGIN IMMEDIATE` có kiểm soát, kèm `BEFORE INSERT / UPDATE TRIGGER` kiểm tra giao thoa khoảng thời gian.

### 2.5. `payment_intents` & `payment_transactions` (Đối chiếu Lệnh thu, Phân biệt Thời điểm Trả tiền & Webhook)
- **`payment_intents`** *(Lệnh thu chuẩn phát hành từ hệ thống để đối chiếu webhook)*:
  - `id` (`UUID PK`), `intent_code` (`VARCHAR(64) UNIQUE NOT NULL`), `booking_id` (`UUID FK -> bookings.id NOT NULL`), `extension_id` (`UUID FK -> booking_extensions.id NULL`), `expected_purpose` (`DEPOSIT_50` | `REMAINING_50` | `EXTENSION_FEE`), `expected_amount_vnd` (`INTEGER NOT NULL > 0`), `expires_at` (`TIMESTAMPTZ NULL`), `status` (`OPEN` | `MATCHED_PAID` | `EXPIRED` | `MISMATCH_RECONCILIATION`), `notified_at` (`TIMESTAMPTZ NULL`), `created_at` (`TIMESTAMPTZ`).
  - **Ràng buộc chống tạo lặp yêu cầu thu 50% còn lại (`FR-019`)**: Chỉ số duy nhất có điều kiện `CREATE UNIQUE INDEX uq_single_remaining_request_per_booking ON payment_intents (booking_id) WHERE (expected_purpose = 'REMAINING_50');` đảm bảo mỗi lượt đặt **chỉ tồn tại tối đa đúng 1 yêu cầu thanh toán phần còn lại** trong suốt vòng đời lượt đặt (chỉ được tạo khi ghi nhận check-in thành công, kể cả khi khách mở cửa nhiều lần hay sự kiện khóa đến sau xác nhận thủ công của quản lý). Khi khách bấm nút `Thanh toán 50% còn lại` (hoặc thử thanh toán lại), hệ thống tái sử dụng yêu cầu duy nhất này để mở phiên thanh toán.
- **`payment_transactions`** *(Ghi nhận giao dịch từ cổng thanh toán)*:
  | Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
  |-----|-------------|-----------|-----------------|
  | `id` | `UUID` | `PK` | Định danh bản ghi giao dịch |
  | `payment_intent_id` | `UUID` | `FK -> payment_intents.id, NULL` | Lệnh thu đối chiếu được |
  | `booking_id` | `UUID` | `FK -> bookings.id, NULL` | Lượt đặt đối chiếu được |
  | `provider_name` | `VARCHAR(40)` | `NOT NULL` | Cổng thanh toán (`payos`, `vnpay`, `mock`...) |
  | `provider_txn_id` | `VARCHAR(120)` | `NOT NULL` | Mã giao dịch duy nhất phía cổng thanh toán |
  | `reported_purpose` | `VARCHAR(30)` | `NOT NULL` | Loại khoản thu trích xuất từ tham chiếu giao dịch |
  | `amount_vnd` | `INTEGER` | `NOT NULL` | Số tiền thực thu cổng báo về (`VNĐ`) |
  | `signature_verified` | `BOOLEAN` | `NOT NULL` | Kết quả xác thực chữ ký webhook |
  | `provider_paid_at` | `TIMESTAMPTZ` | `NOT NULL` | **Thời điểm khách thực tế hoàn tất thanh toán** tại ngân hàng/cổng |
  | `webhook_received_at` | `TIMESTAMPTZ` | `NOT NULL` | **Thời điểm máy chủ nhận được webhook** |
  | `status` | `VARCHAR(35)` | `NOT NULL` | `SUCCEEDED`, `FAILED`, `NEEDS_RECONCILIATION` (lệch tiền/lệch loại khoản thu/hết hạn giữ chỗ và phòng đã cấp cho khách khác), `RECONCILED_REFUNDED`, `RECONCILED_APPLIED` |
  | `mismatch_reason` | `VARCHAR(100)` | `NULL` | Lý do chuyển đối soát (`HOLD_EXPIRED_ROOM_TAKEN`, `LATE_PAYMENT_AFTER_HOLD`, `AMOUNT_MISMATCH`, `PURPOSE_MISMATCH`, `BOOKING_CANCELLED`) |
  | `reconciliation_note` | `TEXT` | `NULL` | Ghi chú xử lý đối soát của quản lý |

  *Ràng buộc chống ghi nhận trùng*: `UNIQUE (provider_name, provider_txn_id)`.

### 2.5b. `stay_guests` (Danh sách Người ở cùng), Công nợ 50% & Ẩn danh hóa 12 Tháng (`Luật 91/2025/QH15`)
- **Phạm vi v1 đã chốt**: Hệ thống **tiếp tục thu thập danh sách người ở cùng (`stay_guests`)** để quản lý an ninh lưu trú thực tế tại phòng, và **chỉ tạm hoãn tính năng gửi thông báo lưu trú lên cổng cơ quan Công an**.
- **`stay_guests`**:
  - `id` (`UUID PK`), `booking_id` (`UUID FK -> bookings.id NOT NULL`), `is_primary_guest` (`BOOLEAN NOT NULL DEFAULT FALSE`), `full_name` (`VARCHAR(120) NOT NULL`), `gender` (`VARCHAR(15) NOT NULL` — `MALE`, `FEMALE`, `OTHER`), `date_of_birth` (`DATE NOT NULL`), `nationality_code` (`VARCHAR(10) NOT NULL DEFAULT 'VN'`), `document_type` (`VARCHAR(20) NOT NULL` — `CCCD` | `PASSPORT`), `document_number_enc` (`TEXT NOT NULL` — mã hóa `AES-256-GCM`), `anonymized_at` (`TIMESTAMPTZ NULL` — mốc ẩn danh hóa sau **12 tháng** kể từ ngày trả phòng theo chính sách lưu trữ đã duyệt của homestay).
- Trên `bookings.remaining_payment_status` bổ sung trạng thái `OVERDUE_DEBT` (khi đã `COMPLETED` trả phòng nhưng khoản 50% còn lại chưa thanh toán), kèm cột `anonymized_at` (`TIMESTAMPTZ NULL`) để ẩn danh hóa đồng bộ với `stay_guests` sau **12 tháng** kể từ ngày trả phòng (chính sách homestay đã phê duyệt phù hợp với mục đích xử lý theo Luật `91/2025/QH15`).
- Khi khách tất toán xong khoản nợ `OVERDUE_DEBT`, `users.debt_blocked` được tự động gỡ về `FALSE`.

### 2.6. `access_codes` (Tách Rõ 3 Trạng thái: `SYNCED`, `ACTIVATED`, `REVOKED`)
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
|-----|-------------|-----------|-----------------|
| `id` | `UUID` | `PK` | Định danh bản ghi mã cửa |
| `room_id` | `UUID` | `FK -> rooms.id, NOT NULL` | Phòng gắn mã cửa |
| `code_type` | `VARCHAR(25)` | `NOT NULL` | `BOOKING_CHECKIN` hoặc `LOST_ITEM_TEMP` |
| `booking_id` | `UUID` | `FK -> bookings.id, NULL` | Lượt đặt liên kết (với mã check-in) |
| `lost_item_request_id` | `UUID` | `FK -> lost_item_requests.id, NULL` | Yêu cầu lấy đồ liên kết (với mã tạm) |
| `encrypted_pin` | `TEXT` | `NOT NULL` | Mã hóa `AES-256-GCM` của đúng 6 chữ số |
| `pin_hash` | `VARCHAR(128)` | `NOT NULL` | Mã băm dùng chống trùng mã lượt liền trước & mã đang hoạt động cùng phòng |
| `valid_from` | `TIMESTAMPTZ` | `NOT NULL` | `check_in_at` (hoặc `approved_start_at` với mã tạm) |
| `valid_until` | `TIMESTAMPTZ` | `NOT NULL` | `check_out_at + 15 phút` (hoặc `approved_end_at` với mã tạm) |
| `code_state` | `VARCHAR(30)` | `NOT NULL` | `PENDING_SYNC` → **`SYNCED`** (đã đồng bộ, chờ giờ & chờ phòng `READY` kích hoạt lần đầu) → **`ACTIVATED`** (đã kích hoạt mở cửa từ `valid_from` khi phòng `READY` — không phụ thuộc khoản 50% còn lại; tiếp tục dùng được khi phòng `OCCUPIED` và khi đang `Chờ thanh toán` cho tới `valid_until`) → `EXPIRED` (tự hết hạn khi qua `valid_until`) / `REVOKE_PENDING` / **`REVOKED`** (đã xác nhận thu hồi trước hạn) / `SYNC_FAILED` |
| `delayed_by_readiness` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Đánh dấu đến `valid_from` nhưng chưa thể kích hoạt vì phòng chưa `READY` (dùng chống gửi cảnh báo lặp) |
| `provider_code_ref` | `VARCHAR(120)` | `NULL` | Định danh PIN trên thiết bị khóa thông minh |
| `synced_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm đạt `SYNCED` |
| `activated_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm kích hoạt lần đầu (`ACTIVATED`) |
| `delivered_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm gửi mã cho khách |
| `revoked_confirmed_at` | `TIMESTAMPTZ` | `NULL` | Thời điểm khóa xác nhận đã thu hồi (`REVOKED`) |

### 2.7. `scheduled_jobs` (Bảng Lịch Tác vụ Bền vững Qua Khởi động Lại)
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
|-----|-------------|-----------|-----------------|
| `id` | `UUID` | `PK` | Định danh tác vụ hẹn giờ |
| `job_type` | `VARCHAR(40)` | `NOT NULL` | `EXPIRE_BOOKING_HOLD`, `DELIVER_CHECKIN_CODE`, `ACTIVATE_ACCESS_CODE`, `MARK_CLEANING_AT_CHECKOUT`, `EXPIRE_ACCESS_CODE`, `RETRY_REVOKE_CODE`, `REMIND_OVERDUE_DEBT` (nhắc nợ 50% tại `0h`, `+2h`, `+24h`), `ANONYMIZE_EXPIRED_GUEST_DATA` (ẩn danh hóa dữ liệu cá nhân trên `bookings` quá hạn **12 tháng**) |
| `target_type` | `VARCHAR(30)` | `NOT NULL` | `BOOKING`, `ACCESS_CODE`, `LOST_ITEM_REQUEST` |
| `target_id` | `UUID` | `NOT NULL` | Khóa bản ghi nghiệp vụ cần xử lý |
| `dedupe_key` | `VARCHAR(140)` | `UNIQUE, NOT NULL` | Chống tạo trùng lịch tác vụ cho cùng mốc sự kiện |
| `run_at` | `TIMESTAMPTZ` | `NOT NULL` | Thời điểm cần kích hoạt theo giờ Việt Nam |
| `status` | `VARCHAR(30)` | `NOT NULL` | `PENDING`, `RUNNING`, `COMPLETED`, `SKIPPED_STATE_CHANGED`, `CANCELLED`, `FAILED` |
| `lease_until` | `TIMESTAMPTZ` | `NULL` | Hạn khóa tạm khi Worker đang chạy (tự thu hồi chạy lại nếu ứng dụng sập giữa chừng) |
| `attempt_count` | `INTEGER` | `NOT NULL DEFAULT 0` | Số lần thử thực thi |
| `last_error` | `TEXT` | `NULL` | Thông tin lỗi lần chạy gần nhất (nếu có) |

*Chỉ mục hiệu năng*: `INDEX idx_scheduled_jobs_due ON scheduled_jobs (status, run_at)`.

### 2.8. `lock_unlock_events`, `booking_extensions`, `lost_item_requests`, `maintenance_blocks` & `audit_logs`
- **`lock_unlock_events`** *(Sự kiện thao tác mở cửa từ khóa thông minh để xác định check-in lần đầu — `FR-044`)*:
  - `id` (`UUID PK`), `room_id` (`UUID FK -> rooms.id`), `access_code_id` (`UUID FK -> access_codes.id NULL`), `booking_id` (`UUID FK -> bookings.id NULL`), `provider_event_id` (`VARCHAR(120) UNIQUE NOT NULL`), `event_outcome` (`SUCCESS_BOOKING_PIN` | `SUCCESS_TEMP_PIN` | `DENIED_WRONG_PIN` | `DENIED_NOT_ACTIVATED` | `DENIED_EXPIRED_OR_REVOKED`), `occurred_at` (`TIMESTAMPTZ NOT NULL`), `triggered_first_checkin` (`BOOLEAN NOT NULL DEFAULT FALSE`).
  - **Quy tắc nghiệp vụ**: Chỉ khi `event_outcome = 'SUCCESS_BOOKING_PIN'` trên đúng lượt đặt đang có `checked_in_at IS NULL`, hệ thống mới ghi nhận check-in lần đầu (`triggered_first_checkin = TRUE`), chuyển phòng sang `OCCUPIED`, chuyển `remaining_payment_status = 'AWAITING_PAYMENT'`, khởi tạo duy nhất 1 `payment_intents` loại `REMAINING_50` và gửi thông báo cho khách. Các sự kiện `DENIED_WRONG_PIN`, `SUCCESS_TEMP_PIN` (mã tạm lấy đồ) và việc gửi mã hoàn toàn không kích hoạt check-in.
- **`booking_extensions`**: `id` (`UUID PK`), `booking_id` (`UUID FK`), `old_check_out_at` (`TIMESTAMPTZ`), `new_check_out_at` (`TIMESTAMPTZ`), `new_buffer_end_at` (`TIMESTAMPTZ`), `fee_vnd` (`INTEGER`), `status` (`QUOTED`, `AWAITING_PAYMENT`, `CONFIRMED`, `EXPIRED`, `REJECTED_CONFLICT`).
- **`lost_item_requests`**: `id` (`UUID PK`), `request_code` (`VARCHAR(24) UNIQUE NOT NULL` — mã yêu cầu để đối chiếu trong nhật ký thao tác), `booking_id` (`UUID FK`), `room_id` (`UUID FK`), `item_description` (`TEXT`), `requested_start_at` (`TIMESTAMPTZ`), `requested_end_at` (`TIMESTAMPTZ`), `approved_start_at` (`TIMESTAMPTZ NULL`), `approved_end_at` (`TIMESTAMPTZ NULL`), `status` (`SUBMITTED`, `APPROVED`, `COMPLETED`, `CANCELLED`, `DIRECT_ASSIST_SCHEDULED`), `verified_guest_by_user_id` (`UUID NULL`), `current_access_code_id` (`UUID NULL`), `created_at` (`TIMESTAMPTZ`).
- **`maintenance_blocks`**: `id` (`UUID PK`), `room_id` (`UUID FK`), `start_at` (`TIMESTAMPTZ`), `end_at` (`TIMESTAMPTZ`), `reason` (`VARCHAR(255)`), `created_by_user_id` (`UUID FK`), `is_active` (`BOOLEAN`).
- **`audit_logs`** *(Không lưu bất kỳ chữ số mã cửa nào — kể cả phần đuôi)*:
  | Cột | Kiểu dữ liệu | Ràng buộc | Mô tả nghiệp vụ |
  |-----|-------------|-----------|-----------------|
  | `id` | `UUID` | `PK` | Định danh bản ghi nhật ký |
  | `actor_user_id` | `UUID` | `FK -> users.id, NULL` | Người thực hiện thao tác |
  | `actor_role` | `VARCHAR(30)` | `NOT NULL` | Vai trò tại thời điểm thao tác (`OWNER`, `MANAGER`, `HOUSEKEEPING_STAFF`, `SYSTEM`) |
  | `action` | `VARCHAR(60)` | `NOT NULL` | Ví dụ: `CHECKIN_CODE_ISSUED`, `TEMP_CODE_ISSUED`, `TEMP_CODE_VIEWED`, `TEMP_CODE_RESET`, `TEMP_CODE_REVOKED`, `BOOKING_RESCHEDULED`, `PAYMENT_RECONCILED`, `NO_SHOW_MARKED` |
  | `reference_type` | `VARCHAR(40)` | `NOT NULL` | `BOOKING`, `LOST_ITEM_REQUEST`, `ROOM`, `PAYMENT_TRANSACTION` |
  | `reference_id` | `UUID` | `NOT NULL` | ID đối tượng nghiệp vụ |
  | `reference_code` | `VARCHAR(30)` | `NOT NULL` | Mã hiển thị để tra cứu (ví dụ `booking_code` hoặc `request_code` của yêu cầu lấy đồ) |
  | `access_code_id` | `UUID` | `FK -> access_codes.id, NULL` | Tham chiếu bản ghi mã cửa (không chứa bất kỳ ký tự số PIN nào) |
  | `reason` | `TEXT` | `NULL` | Lý do thao tác (đổi lịch, không đến, đối soát...) |
  | `metadata_json` | `JSONB` | `NOT NULL` | Ngữ cảnh bổ sung đã qua bộ lọc cấm trường PIN |
  | `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Thời điểm thực hiện (`UTC+7`) |

---

## 3. Máy Trạng thái Nghiệp vụ (State Machines)

### 3.1. Vòng đời Mã Cửa 6 Chữ số & Điều kiện Kích hoạt Lần Đầu (`READY` → `OCCUPIED`)

```mermaid
stateDiagram-v2
    [*] --> PENDING_SYNC: Xác nhận cọc 50% (hoặc Duyệt / Đặt lại mã tạm)
    PENDING_SYNC --> SYNCED: Khóa xác nhận đồng bộ thành công
    PENDING_SYNC --> SYNC_FAILED: Khóa lỗi/mất mạng -> Cảnh báo Quản lý + Nút Gọi quản lý
    SYNC_FAILED --> SYNCED: Đồng bộ lại thành công
    SYNCED --> ACTIVATED: Chạm valid_from VÀ phòng đang READY (Kích hoạt lần đầu -> Phòng sang OCCUPIED với mã check-in; mã tiếp tục mở được cửa tới valid_until)
    SYNCED --> SYNCED: Chạm valid_from nhưng phòng chưa READY (Giữ chưa kích hoạt + Báo Khách & Quản lý; ngay khi phòng READY sẽ chuyển sang ACTIVATED)
    ACTIVATED --> EXPIRED: Chạm valid_until (check_out_at + 15m hoặc hết giờ hẹn mã tạm; khóa thật tự ngắt bằng RTC kể cả khi mất mạng)
    SYNCED --> REVOKE_PENDING: Hủy / Đổi lịch / Không đến / Đặt lại mã
    ACTIVATED --> REVOKE_PENDING: Quản lý bấm Hoàn tất / Đặt lại mã / Hủy lượt đặt
    REVOKE_PENDING --> REVOKED: Khóa xác nhận đã thu hồi mã (chỉ lúc này mới giải phóng sớm slot lịch còn lại)
```

### 3.2. Vòng đời Trạng thái Phòng & Sự kiện Check-in (`READY` là Cổng Kích hoạt Lần Đầu)

```mermaid
stateDiagram-v2
    [*] --> READY
    READY --> OCCUPIED: Khóa xác nhận mở cửa lần đầu bằng mã lượt đặt (hoặc Quản lý xác nhận check-in thủ công)
    OCCUPIED --> CLEANING_PENDING: Khách báo trả phòng HOẶC chạm mốc check_out_at
    READY --> CLEANING_PENDING: Chạm mốc check_out_at của lượt đặt chưa mở cửa
    CLEANING_PENDING --> READY: ĐỒNG THỜI (1) Đã xác nhận dọn xong VÀ (2) Mã lượt cũ đã EXPIRED hoặc REVOKED
    READY --> MAINTENANCE: Bắt đầu khung giờ bảo trì
    MAINTENANCE --> READY: Kết thúc khung giờ bảo trì
```
