# Hợp đồng Giao tiếp REST API: Smart Homestay (v1 — Bản Hiệu chỉnh)

**Đường dẫn gốc**: `/api/v1`  
**Định dạng dữ liệu**: `application/json` (riêng endpoint đọc ngày sinh trên CCCD nhận trực tiếp luồng byte nhị phân ảnh qua `request.stream()` trên RAM, không dùng `UploadFile` tạo tệp tạm).  
**Chuẩn thời gian & tiền tệ**: Thời gian chuẩn ISO 8601 tại múi giờ Việt Nam (`+07:00`). Tiền tệ là số nguyên dương đơn vị đồng (`VNĐ`).  
**Cấu trúc phản hồi lỗi thống nhất (Tiếng Việt)**:
```json
{
  "error_code": "ROOM_TIME_CONFLICT",
  "message_vi": "Khung giờ bạn chọn vừa được khách khác giữ chỗ hoặc đặt trước. Vui lòng chọn khung giờ hoặc phòng khác.",
  "details": {}
}
```

---

## 0. Nhóm API Tài khoản, Đăng nhập, Đăng xuất & Khôi phục Ngữ cảnh Đặt phòng (`FR-001`, `FR-045`, `FR-046`)

- **`POST /api/v1/auth/register`** *(Chỉ dành cho Khách hàng tự đăng ký tài khoản `GUEST`)*:
  - **Body**: `{ "full_name", "phone", "email_or_phone", "password", "return_booking_context": { "room_id", "package_code", "check_in_date", "check_in_time" } | null }`.
  - **Phản hồi `201 Created`**: Thiết lập phiên đăng nhập `HTTP-only Secure Cookie`, trả về thông tin người dùng (`role = "GUEST"`) cùng đường dẫn `redirect_to` khôi phục đúng phòng, gói lưu trú và khung giờ khách vừa chọn trước khi đăng ký.
- **`POST /api/v1/auth/login`** *(Dùng chung cho Khách hàng, Chủ homestay, Quản lý và Nhân viên dọn phòng)*:
  - **Body**: `{ "email_or_phone", "password", "return_booking_context": { "room_id", "package_code", "check_in_date", "check_in_time" } | null }`.
  - **Phản hồi `200 OK`**: Thiết lập phiên đăng nhập theo đúng `role` và `permissions`; nếu là `GUEST` có kèm `return_booking_context`, trả về `redirect_to` đưa khách quay lại đúng phòng, gói và khung giờ đã chọn để tiếp tục đặt phòng.
- **`POST /api/v1/auth/logout`** *(Dùng cho mọi vai trò đã đăng nhập)*: Hủy phiên đăng nhập hiện tại và xóa cookie xác thực.
- **`GET /api/v1/auth/me`**: Trả về thông tin tài khoản, vai trò (`GUEST` | `OWNER` | `MANAGER` | `HOUSEKEEPING_STAFF`) và danh sách quyền hiện tại.

---

## 1. Nhóm API Công khai & Đặt phòng của Khách hàng (`Guest Flow`)

### 1.1. Tra cứu Phòng Trống & Tính Giá Tức Thì (Công khai — Không yêu cầu đăng nhập) (`FR-002` – `FR-007`, `FR-046`)
- **`GET /api/v1/public/homestay`**: Trả về thông tin homestay, `support_phone` (cho nút `Gọi quản lý`), nội quy chung hiện hành và chính sách hủy/đổi.
- **`GET /api/v1/public/rooms/availability`**
  - **Query params**: `package_code` (`HOURLY_3H` | `HOURLY_6H` | `HOURLY_12H` | `OVERNIGHT`), `check_in_date` (`YYYY-MM-DD`), `check_in_time` (`HH:MM` — bỏ qua nếu là `OVERNIGHT` vì cố định `22:00` → `11:00` hôm sau).
  - **Phản hồi `200 OK`**: Danh sách phòng kèm trạng thái trống/bận (đã xét các lượt giữ chỗ 10 phút và lượt ở có cộng **15 phút đệm**, cùng các khung giờ lấy đồ bỏ quên và lịch bảo trì theo đúng giờ được duyệt riêng), hiển thị ngay giờ nhận, giờ trả, tổng tiền, tiền cọc 50% và phần còn lại 50%.
- **`GET /api/v1/public/rooms/{room_id}`**: Chi tiết phòng, bảng giá 4 gói, toàn văn nội quy chung + quy định riêng kèm phiên bản hiện hành, chính sách hoàn hủy và `support_phone`.

### 1.2. Khởi tạo Đặt Phòng, Xác nhận Nội quy & Đọc Ngày sinh trên CCCD để Kiểm tra Tuổi (Yêu cầu phiên đăng nhập `GUEST` qua Cookie) (`FR-009` – `FR-013`, `FR-045`, `FR-046`)
- **`POST /api/v1/bookings/drafts`** (Yêu cầu phiên đăng nhập `GUEST` qua `HTTP-only Secure Cookie`; nếu chưa đăng nhập trả `401 AUTH_REQUIRED_WITH_RETURN_CONTEXT` để giao diện chuyển tới Đăng nhập/Đăng ký rồi đưa khách trở lại đúng phòng, gói và khung giờ đã chọn)
  - **Body**: `{ "room_id", "package_code", "check_in_date", "check_in_time", "guest_full_name", "guest_phone", "rules_accepted": true, "general_rule_version_id", "room_rule_version_id" }`.
  - **Kết quả**: Trả `400 RULES_NOT_ACCEPTED` nếu chưa đồng ý nội quy; thành công trả `booking_code`.
- **`POST /api/v1/bookings/{booking_code}/verify-age`**
  - **Xác thực**: Phiên đăng nhập `GUEST` qua `HTTP-only Secure Cookie` (kiểm tra đúng chủ sở hữu lượt đặt).
  - **Headers**:
    - `Content-Type: image/jpeg` | `image/png` | `image/webp` *(Gửi trực tiếp thân nhị phân ảnh, **không dùng `multipart/form-data` / `UploadFile`** để ngăn Starlette tràn `SpooledTemporaryFile` xuống đĩa tạm)*
    - `X-Sandbox-Cccd-Scenario` *(chỉ được chấp nhận khi `APP_ENV in ("development", "test")`)*
  - **Bảo đảm xử lý thuần trong RAM**:
    1. Kiểm tra `Content-Length` và đọc từng khối qua `request.stream()` vào `bytearray` trong RAM với ngưỡng chặn cứng **`MAX_CCCD_BYTES = 4 * 1024 * 1024` (4 MB)**; nếu vượt ngưỡng lập tức ngắt luồng và trả `413 PAYLOAD_TOO_LARGE` trước khi cấp phát thêm bộ nhớ, không ghi tệp tạm.
    2. Xác thực chữ ký định dạng ảnh (magic bytes), gọi bộ **đọc ngày sinh trên CCCD để kiểm tra tuổi** tại ngày đặt (`UTC+7`), lưu duy nhất kết quả kiểm tra + thời điểm, rồi xóa sạch `bytearray.clear()` trong khối `finally`. Không ghi nội dung ảnh hay ngày sinh vào log hệ thống.
  - **Phản hồi**:
    - Đủ 18 tuổi trở lên (`200 OK`): `{ "age_check_status": "VERIFIED_ADULT", "can_proceed_to_payment": true }`.
    - Ảnh mờ / không đọc được ngày sinh (`422 CCCD_UNREADABLE`): giữ trạng thái `UNVERIFIED`, yêu cầu khách quét lại.
    - Chưa đủ 18 tuổi (`403 GUEST_UNDERAGE`): chuyển lượt đặt sang `STOPPED_UNDERAGE`, dừng lượt đặt.

### 1.3. Giữ Phòng 10 Phút & Phát hành Lệnh Thu Thanh toán (`FR-014` – `FR-019`)
- **`POST /api/v1/bookings/{booking_code}/deposit-intents`** (Xác thực: phiên `GUEST` qua Cookie)
  - **Xử lý nguyên tử**:
    - Chốt mức giá `quoted_total_vnd` và lưu `booking_rule_snapshots`.
    - Khóa slot `BOOKING_HOLD` trên `room_schedule_slots` cho khoảng `[check_in_at, check_out_at + 15 phút)` với `hold_expires_at = now + 10 phút` và tạo job bền vững `EXPIRE_BOOKING_HOLD` trong bảng `scheduled_jobs`.
    - Phát hành bản ghi `payment_intents` (`expected_purpose = "DEPOSIT_50"`, `expected_amount_vnd = deposit_required_vnd`).
    - Nếu trùng lịch → trả `409 ROOM_TIME_CONFLICT`. Nếu khách thử lại sau lần thanh toán lỗi khi vẫn còn hạn 10 phút → cấp phiên thanh toán mới trên cùng lượt giữ.
- **`POST /api/v1/bookings/{booking_code}/remaining-payment-intents`** (Xác thực: phiên `GUEST` qua Cookie): Mở phiên thanh toán trên yêu cầu thu `REMAINING_50` duy nhất của lượt đặt. Chỉ khả dụng sau khi lượt đặt đã được ghi nhận check-in thành công (`checked_in_at != null` và `remaining_payment_status == "AWAITING_PAYMENT"`); nếu gọi trước khi check-in sẽ trả `409 CHECKIN_NOT_RECORDED`.

### 1.4. Xem Lượt Đặt, Nhận Mã Cửa 6 Số, Thanh toán 50% Còn Lại, Gia hạn, Đổi/Hủy & Hỗ trợ (`FR-019` – `FR-034`, `FR-044`)
- **`GET /api/v1/bookings/{booking_code}`** (Xác thực: phiên `GUEST` qua Cookie)
  - Trả về chi phí đã chốt, tiền đã trả, tiền còn lại, phiên bản nội quy đã xác nhận, số điện thoại `support_phone`, trạng thái check-in (`checked_in_at`), trạng thái thanh toán phần còn lại (`NOT_REQUESTED` | `AWAITING_PAYMENT` — hiển thị **`Chờ thanh toán`** | `PAID` — hiển thị **`Đã thanh toán đủ`**), cờ `show_pay_remaining_button` (chỉ `true` khi đã check-in và đang `AWAITING_PAYMENT`), trạng thái mã cửa (`SYNCED`, `ACTIVATED`, `REVOKED`, `EXPIRED`) và mã `checkin_pin` (6 chữ số):
    - `checkin_pin` xuất hiện ngay khi: **`deposit_status == "PAID"` (đã nhận cọc 50%)**, mã đạt `SYNCED` hoặc `ACTIVATED`, `now >= check_in_at - 15 phút` (hoặc gửi ngay khi đặt sát giờ dưới 15 phút), `now < check_out_at + 15 phút`, và lượt đặt chưa hủy. **Khoản 50% còn lại không phải là điều kiện để gửi hoặc kích hoạt mã.**
    - Từ giờ nhận phòng và khi phòng `READY`, mã được kích hoạt (`ACTIVATED`) để mở đúng phòng đó; sau khi khách check-in mà chưa trả 50% còn lại (`Chờ thanh toán`), mã cửa vẫn dùng được bình thường cho tới đúng `check_out_at + 15 phút`.
- **`POST /api/v1/bookings/{booking_code}/report-lock-issue`**: Báo lỗi không mở được cửa → hiện nút `Gọi quản lý` và đẩy cảnh báo khẩn cho quản lý kèm số phòng, mã lượt đặt, trạng thái khóa.
- **`POST /api/v1/bookings/{booking_code}/checkout`**: Khách báo trả phòng sớm → **thu hồi ngay mã check-in của khách (`REVOKED`)** để khách cũ không thể quay lại phòng khi nhân viên vào dọn bằng `STAFF_CLEANING_PIN`, chuyển phòng sang `CLEANING_PENDING`; nếu khoản 50% còn lại chưa thanh toán thì chuyển sang `OVERDUE_DEBT`, bật `users.debt_blocked = TRUE` và lập lịch nhắc nợ (`REMIND_OVERDUE_DEBT` tại `0h`, `+2h`, `+24h`).
- **`POST /api/v1/bookings/{booking_code}/debt-settlement-intent`** (Xác thực: phiên `GUEST` qua Cookie): Tạo phiên thanh toán tất toán khoản nợ `OVERDUE_DEBT` (50% còn lại sau trả phòng); ngay khi Webhook xác nhận thanh toán thành công, tự động gỡ `users.debt_blocked = FALSE`.
- **`POST /api/v1/bookings/{booking_code}/late-cleaning-resolution`**: Khi phòng dọn trễ quá giờ nhận phòng kế tiếp, khách chọn phương án xử lý: `COMPENSATE_TIME` (bù giờ trả phòng tương ứng nếu không trùng lịch sau +15p đệm), `SWITCH_ROOM` (đổi sang phòng trống tương đương) hoặc `CANCEL_FULL_REFUND` (hoàn 100% tiền cọc).
- **`POST /api/v1/bookings/{booking_code}/stay-guests`** & **`GET .../stay-guests`** (`FR-048`, `FR-051`): Thu thập danh sách người ở cùng (`full_name`, `gender`, `date_of_birth`, `nationality_code`, `document_type`: `CCCD`|`PASSPORT`, `document_number`; tổng số người `<= max_guests`; tạm hoãn bước gửi thông báo lên cổng công an).
- **`POST /api/v1/guests/me/privacy-requests`** (`FR-051`): Khách hàng gửi yêu cầu xem, chỉnh sửa, rút lại đồng ý hoặc xóa/hạn chế xử lý dữ liệu cá nhân theo Luật `91/2025/QH15` (chính sách lưu trữ 12 tháng của homestay; từ chối xóa chứng từ kế toán pháp luật bắt buộc lưu nhưng thực hiện ẩn danh hóa dữ liệu cá nhân trên `bookings` và `stay_guests`).
- **`POST /api/v1/bookings/{booking_code}/extensions/quote`** & **`.../extensions/payment-intents`**: Kiểm tra khoảng ở thêm + 15 phút đệm mới không trùng lịch kế tiếp → phát hành lệnh thu `EXTENSION_FEE` → chỉ kéo dài `check_out_at` và hạn mã cửa sau khi thanh toán thành công.
- **`POST /api/v1/bookings/{booking_code}/reschedule`** & **`.../cancel`**: Kiểm tra lịch mới khi đổi; thu hồi mã cũ (`REVOKED`), hủy các `scheduled_jobs` cũ chưa chạy và lập lịch mới tương ứng.
- **`POST /api/v1/support/lost-items`**: Gửi yêu cầu `Bỏ quên đồ` gồm `{ "booking_code", "guest_phone", "item_description", "requested_start_at", "requested_end_at" }`.

---

## 2. Webhook Cổng Thanh toán & Webhook Sự kiện Khóa Thông minh (`FR-015` – `FR-024`, `FR-044`)

- **`POST /api/v1/webhooks/payments/{provider}`**
  - **Bước 1 — Xác thực chữ ký theo đúng cổng tích hợp**: Kiểm tra chữ ký số / HMAC trên `raw_body` nguyên bản và cửa sổ thời gian chống phát lại; sai chữ ký trả `401 INVALID_WEBHOOK_SIGNATURE`.
  - **Bước 2 — Kiểm tra trùng giao dịch (`UNIQUE (provider_name, provider_txn_id)`)**: Nếu `provider_txn_id` đã được xử lý trước đó → trả `200 OK` ngay (lũy đẳng).
  - **Bước 3 — Đối chiếu 3 chiều với lệnh thu (`payment_intents`)**:
    - Đối chiếu khớp **mã lượt đặt (`booking_code` / `booking_id`)**, **loại khoản thu (`DEPOSIT_50` / `REMAINING_50` / `EXTENSION_FEE`)** và **đúng số tiền (`amount_vnd == expected_amount_vnd`)**. Nếu sai lệch bất kỳ thông tin nào hoặc lượt đặt đã hủy → lưu giao dịch ở trạng thái `NEEDS_RECONCILIATION` kèm `mismatch_reason` và cảnh báo quản lý.
  - **Bước 4 — Xử lý tách biệt `provider_paid_at` (thời điểm khách trả tiền) và `webhook_received_at` (thời điểm webhook đến)**:
    - Nếu lượt giữ phòng vẫn đang `PENDING_DEPOSIT` và còn hạn (`now <= hold_expires_at`): xác nhận cọc `CONFIRMED`, nâng slot lên `BOOKING_CONFIRMED`, sinh mã 6 chữ số + đồng bộ khóa, và lưu các mốc `scheduled_jobs` (`DELIVER_CHECKIN_CODE` lúc `T - 15m` — hoặc gửi ngay nếu `now >= T - 15m` và khóa đã `SYNCED`, `ACTIVATE_ACCESS_CODE` lúc `T_checkin`, `MARK_CLEANING_AT_CHECKOUT` lúc `T_checkout`, `EXPIRE_ACCESS_CODE` lúc `T_checkout + 15m`).
    - Nếu webhook đến sau khi lượt giữ đã hết hạn (`webhook_received_at > hold_expires_at`):
      - Trường hợp khách đã trả tiền đúng hạn (`provider_paid_at <= hold_expires_at`) **VÀ** khung giờ phòng hiện vẫn trống (chưa cấp cho khách khác): khóa nguyên tử lại slot `BOOKING_CONFIRMED` và xác nhận lượt đặt cho khách.
      - Trường hợp lượt giữ đã hết và **phòng đã cấp cho khách khác** (hoặc khách trả tiền sau hạn giữ chỗ `provider_paid_at > hold_expires_at`): chuyển giao dịch sang **`NEEDS_RECONCILIATION` (`Cần đối soát`)**, tuyệt đối không đè lên lịch phòng.
    - Nếu là khoản `REMAINING_50` của lượt đặt đã check-in: cập nhật `remaining_payment_status = "PAID"` (từ `Chờ thanh toán` sang `Đã thanh toán đủ`).

- **`POST /api/v1/webhooks/locks/{provider}/unlock-events`**
  - **Mục đích**: Nhận thông báo sự kiện mở khóa / nhập mã từ thiết bị khóa thông minh (xác thực chữ ký cổng khóa và khử trùng theo `provider_event_id`).
  - **Quy tắc ghi nhận Check-in & Phát sinh yêu cầu thu 50% còn lại**:
    - Nếu sự kiện là **mở cửa thành công bằng mã check-in của đúng lượt đặt (`SUCCESS_BOOKING_PIN`)** và lượt đặt chưa ghi nhận check-in (`checked_in_at == null`):
      1. Ghi nhận `checked_in_at`, `checkin_source = "LOCK_FIRST_UNLOCK"`, chuyển lượt đặt sang `CHECKED_IN` và chuyển phòng sang `OCCUPIED`.
      2. Khởi tạo nguyên tử **duy nhất 1 yêu cầu thanh toán phần còn lại (`REMAINING_50`)** cho lượt đặt, đặt `remaining_payment_status = "AWAITING_PAYMENT"` (`Chờ thanh toán`), bật nút `Thanh toán 50% còn lại` và gửi thông báo cho khách.
    - Nếu khách tiếp tục mở cửa lần thứ 2, thứ 3... bằng mã đó: vẫn cho phép mở cửa bình thường tới hết hạn lượt đặt nhưng **không** tạo thêm yêu cầu thanh toán hay gửi lặp thông báo thu 50% còn lại.
    - Nếu sự kiện là nhập sai mã (`DENIED_WRONG_PIN`) hoặc mở cửa bằng mã tạm lấy đồ bỏ quên (`SUCCESS_TEMP_PIN`): chỉ lưu nhật ký sự kiện khóa, **tuyệt đối không tính là check-in**.

---

## 3. Nhóm API Nhân viên Dọn phòng (`HOUSEKEEPING_STAFF`)

- **`GET /api/v1/staff/cleaning-tasks`** (Quyền: `cleaning:view`): Xem danh sách phòng `CLEANING_PENDING`.
- **`POST /api/v1/staff/rooms/{room_id}/confirm-cleaned`** (Quyền: `cleaning:confirm`): Ghi nhận đã dọn xong; nếu mã cửa lượt trước đã `EXPIRED` hoặc `REVOKED` thì chuyển phòng sang `READY` ngay và tự động kích hoạt (`ACTIVATED`) mã của lượt khách kế tiếp nếu đã tới giờ nhận phòng của họ.

---

## 4. Nhóm API Quản lý & Chủ Homestay (`MANAGER` / `OWNER`)

- **Cấu hình & Lịch bảo trì (`FR-041`)**: Quản lý phòng, giá 4 gói + phí gia hạn, phiên bản nội quy chung/riêng, chính sách hoàn hủy, `support_phone` và khung giờ chặn bảo trì `[block_start_at, block_end_at)`.
- **Theo dõi trạng thái, Xác nhận Check-in Thủ công, Khách không đến & Đối soát (`FR-017`, `FR-019`, `FR-032`, `FR-042`, `FR-044`)**:
  - `GET /api/v1/admin/bookings`: Hiển thị đủ các trạng thái thành phần (`age_check_status`, `deposit_status`, `remaining_payment_status` gồm `Chờ thanh toán` / `Đã thanh toán đủ`, `lock_sync_status` gồm `SYNCED`/`ACTIVATED`/`REVOKED`, `code_delivery_status`, `cleaning_status`, cùng thời điểm/nguồn check-in).
  - `POST /api/v1/admin/bookings/{id}/confirm-checkin` (Quyền: `booking:confirm_checkin`): Quản lý xác nhận khách đã check-in thủ công khi chưa nhận được sự kiện xác nhận mở cửa từ khóa. Thực thi lũy đẳng giống hệt sự kiện mở cửa lần đầu: chuyển lượt đặt sang `CHECKED_IN`, chuyển `remaining_payment_status = "AWAITING_PAYMENT"` (`Chờ thanh toán`), tạo đúng 1 yêu cầu thanh toán 50% còn lại, gửi thông báo cho khách và ghi `audit_logs` (nếu sau đó sự kiện từ khóa gửi về muộn cũng không tạo yêu cầu thanh toán thứ hai).
  - `POST /api/v1/admin/bookings/{id}/mark-no-show`: Đánh dấu khách không đến, thu hồi mã cửa (`REVOKED`), hủy các tác vụ hẹn giờ chưa chạy và giải phóng lịch.
  - `POST /api/v1/admin/payments/{txn_id}/reconcile`: Xử lý giao dịch `NEEDS_RECONCILIATION`.
- **Quản lý Mã Tạm Lấy Đồ Bỏ Quên (`FR-035` – `FR-040`)**:
  - `POST /api/v1/admin/lost-items/{id}/approve` (Quyền: `temp_code:approve`): Xác nhận khách đứng tên; chỉ duyệt khi phòng đang `READY` và chèn thành công slot `LOST_ITEM_HOLD` theo đúng khung giờ duyệt `[approved_start_at, approved_end_at)`; sinh & đồng bộ mã tạm 6 chữ số (mã lượt đặt cũ vẫn hết hiệu lực) + tạo job `EXPIRE_ACCESS_CODE` tại `approved_end_at`.
  - `POST /api/v1/admin/lost-items/{id}/reveal-code` (Quyền: `temp_code:view`): Chỉ trả mã tạm 6 số khi đã đạt `SYNCED` / `ACTIVATED`; ghi `audit_logs` chỉ gồm người xem, thời điểm và `request_code` (không lưu bất kỳ chữ số nào của mã).
  - `POST /api/v1/admin/lost-items/{id}/reset-code` (Quyền: `temp_code:reset`): Thu hồi mã tạm cũ (`REVOKED`), sinh & đồng bộ mã tạm mới, không ảnh hưởng mã các lượt đặt khác; ghi `audit_logs`.
  - `POST /api/v1/admin/lost-items/{id}/complete` (Quyền: `temp_code:revoke`): Bấm `Hoàn tất` / hủy để thu hồi mã tạm ngay; chỉ giải phóng phần thời gian giữ còn lại trên `room_schedule_slots` sau khi khóa xác nhận `REVOKED`.
- **Quản lý Công nợ (`FR-050`)**:
  - `GET /api/v1/admin/debts` (Quyền: `booking:reconcile`): Theo dõi danh sách khoản 50% còn nợ sau trả phòng (`OVERDUE_DEBT`).
- **Nhật ký thao tác (`FR-043`)**:
  - `GET /api/v1/admin/audit-logs` (Quyền: `audit:view`): Trả về người thực hiện, vai trò, hành động, thời điểm và mã tham chiếu (`booking_code` / `request_code`), hoàn toàn không chứa bất kỳ chữ số mã cửa nào.
  - `GET /api/v1/admin/audit-logs` (Quyền: `audit:view`): Trả về người thực hiện, vai trò, hành động, thời điểm và mã tham chiếu (`booking_code` / `request_code`), hoàn toàn không chứa bất kỳ chữ số mã cửa nào.
- **Quản lý tài khoản nội bộ & Phân quyền chi tiết RBAC (`FR-001`, `FR-045` — Chỉ dành cho `OWNER`)**:
  - `GET /api/v1/admin/users` (Vai trò: `OWNER`, quyền `users:manage_rbac`): Xem danh sách tài khoản Quản lý và Nhân viên dọn phòng cùng trạng thái kích hoạt và tập quyền chi tiết.
  - `POST /api/v1/admin/users` (Vai trò: `OWNER`, quyền `users:manage_rbac`): Tạo tài khoản nội bộ mới (`MANAGER` hoặc `HOUSEKEEPING_STAFF`) và gán tập quyền ban đầu (`permissions_json`).
  - `PATCH /api/v1/admin/users/{user_id}/permissions` (Vai trò: `OWNER`, quyền `users:manage_rbac`): Cấp bổ sung, thu hồi quyền chi tiết (`temp_code:approve`, `temp_code:view`, `temp_code:reset`, `temp_code:revoke`, `booking:confirm_checkin`, `booking:reconcile`, `settings:manage`, `cleaning:view`, `cleaning:confirm`) hoặc khóa tài khoản nhân sự; ghi vết đầy đủ vào `audit_logs`.

---

## 5. Nhóm API Giả lập (`/api/v1/sandbox/*` — Chỉ bật khi `APP_ENV` là `development` hoặc `test`)

> **Ràng buộc an ninh bắt buộc**: Toàn bộ router `/sandbox` và `/api/v1/sandbox/*` không được đăng ký vào ứng dụng khi `APP_ENV == "production"`.

- `POST /api/v1/sandbox/clock/advance`: Tua đồng hồ thử nghiệm và kích hoạt Worker xử lý các bản ghi đến hạn trong `scheduled_jobs`.
- `POST /api/v1/sandbox/payments/{intent_code}/simulate-webhook`: Ký và gửi webhook giả lập (hỗ trợ truyền riêng `provider_paid_at`, số tiền đúng/lệch, loại khoản thu đúng/lệch, bắn lặp nhiều lần, hoặc gửi sau khi phòng đã bị khách khác đặt).
- `POST /api/v1/sandbox/locks/{room_id}/network-state`: Giả lập khóa mất mạng / có mạng trở lại.
- `POST /api/v1/sandbox/locks/{room_id}/try-unlock`: Thử mở cửa bằng 6 chữ số trên ổ khóa ảo (kiểm chứng rõ: lần mở cửa thành công đầu tiên bằng mã lượt đặt sẽ tự động phát sự kiện check-in lần đầu → bật nút `Thanh toán 50% còn lại` + trạng thái `Chờ thanh toán`; các lần mở cửa sau vẫn mở được bình thường tới `check_out_at + 15 phút` kể cả khi chưa trả 50% còn lại mà không tạo lặp yêu cầu thanh toán; nhập sai mã hoặc mở bằng mã tạm lấy đồ không kích hoạt check-in).
