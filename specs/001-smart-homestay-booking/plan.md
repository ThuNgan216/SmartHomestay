# Kế hoạch Kỹ thuật (Implementation Plan — Bản Hiệu chỉnh): Hệ thống Đặt phòng và Tự Check-in Smart Homestay

**Branch**: `001-smart-homestay-booking` | **Date**: 2026-12-13 | **Spec**: [spec.md](./spec.md)  
**Input**: Đặc tả tính năng `specs/001-smart-homestay-booking/spec.md`, Hiến chương dự án `v1.1.0` và 6 điểm hiệu chỉnh kỹ thuật đã rà soát.

---

## Summary

Xây dựng phiên bản đầu tiên (v1) của nền tảng web **Smart Homestay** cho phép khách tra cứu lịch trống theo ngày/giờ (4 gói: `3 giờ`, `6 giờ`, `12 giờ`, `Qua đêm` 22:00–11:00 hôm sau theo giờ Việt Nam `UTC+7`), xác nhận phiên bản nội quy, thực hiện **đọc ngày sinh trên CCCD để kiểm tra tuổi** (xử lý 100% trong RAM, không tạo tệp tạm trên đĩa), đặt cọc giữ phòng nguyên tử 10 phút chống đặt trùng (cọc 50% để xác nhận lượt đặt), nhận mã cửa 6 chữ số trước giờ nhận phòng 15 phút ngay khi đã nhận cọc và khóa xác nhận đồng bộ, tự check-in mở cửa khi đến giờ nhận và phòng sẵn sàng, phát sinh duy nhất một yêu cầu thanh toán 50% còn lại sau khi ghi nhận mở cửa check-in lần đầu (hoặc quản lý xác nhận thủ công), và hỗ trợ lấy đồ bỏ quên bằng mã tạm có phân quyền chặt.

Giải pháp sử dụng kiến trúc **Modular Monolith** với **Python 3.11 + FastAPI + SQLAlchemy 2.0 + Jinja2/HTMX/Tailwind CSS**, dùng **PostgreSQL 16 (`EXCLUDE USING gist`)** làm chuẩn vận hành & kiểm thử tranh chấp đồng thời (hỗ trợ **SQLite WAL** có xử lý `SQLITE_BUSY` để chạy bản demo nhanh trên máy cục bộ), lưu bền vững toàn bộ tác vụ hẹn giờ vào cơ sở dữ liệu (`scheduled_jobs`) để tự tiếp tục an toàn sau khi ứng dụng khởi động lại, và cung cấp chế độ chạy thử giả lập (`/sandbox`) bị khóa cứng chỉ bật ở môi trường `development` hoặc `test`.

---

## Technical Context

**Language/Version**: Python 3.11 (`mypy` kiểm tra kiểu tĩnh, `ruff` kiểm tra chuẩn mã nguồn)  
**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Jinja2 + HTMX + Tailwind CSS (giao diện Mobile-first), `cryptography` (`AES-256-GCM` bảo vệ PIN 6 chữ số), `argon2-cffi` (`Argon2id` cho hash mới, `m=19456 KiB, t=2, p=1`), `bcrypt` (chỉ xác minh và nâng cấp hash cũ), `tzdata` (`Asia/Ho_Chi_Minh`)
**Storage**:
- **Chuẩn vận hành & Kiểm thử đồng thời**: PostgreSQL 16 (bật extension `btree_gist` cho `EXCLUDE USING gist`).
- **Chạy demo cục bộ**: SQLite chế độ WAL (`PRAGMA busy_timeout = 5000` + retry ngắn khi `BEGIN IMMEDIATE` gặp `SQLITE_BUSY` + Overlap Trigger).
- **Bảo đảm không chạm đĩa cho ảnh CCCD**: Không dùng `UploadFile` (`SpooledTemporaryFile`), đọc trực tiếp `request.stream()` trên RAM với giới hạn cứng `<= 4 MB`.  
**Testing**: `pytest`, `pytest-asyncio`, `httpx` (`AsyncClient`); bài kiểm thử hai khách đặt trùng phòng đồng thời chạy kiểm chứng trên **cả PostgreSQL** và SQLite.  
**Target Platform**: Ứng dụng Web ưu tiên thiết bị di động (Mobile-first Browser cho Khách & Nhân viên dọn phòng; Mobile/Desktop cho Quản lý)  
**Project Type**: Ứng dụng Web kết hợp REST API & Worker điều phối tác vụ bền vững trên DB (`web-application`)  
**Performance Goals**: Tra cứu lịch trống & tính giá tức thì `< 200ms` (p95); hoàn tất luồng đặt phòng `< 3 phút` (`SC-001`); độ trễ gửi mã cửa và phát cảnh báo sự cố `< 30 giây` (`SC-003`, `SC-007`)  
**Constraints**: Múi giờ `Asia/Ho_Chi_Minh` (`UTC+7`); tiền tệ số nguyên `VNĐ` (cấm dùng `float`); `0%` đặt trùng phòng (`SC-002`); `0` byte ảnh CCCD ghi ra tệp tạm hay log; `0` chữ số mã cửa (kể cả phần đuôi) xuất hiện trong `audit_logs`; `/sandbox` bị vô hiệu hóa hoàn toàn ở `production`.  
**Scale/Scope**: Phiên bản v1 phục vụ cơ sở homestay từ 5–50 phòng với hàng trăm lượt đặt theo giờ/qua đêm mỗi tuần, lược đồ dữ liệu sẵn sàng mở rộng nhiều cơ sở.

---

## Constitution Check

*GATE: Phải đạt trước Nghiên cứu Pha 0 và kiểm tra lại sau Thiết kế Pha 1.*

| Nguyên tắc Hiến chương (`v1.1.0`) | Đánh giá Trước Pha 0 | Đánh giá Sau Pha 1 | Cơ chế Đảm bảo trong Thiết kế |
|----------------------------------|----------------------|--------------------|-------------------------------|
| **I. Giao tiếp & Tài liệu Tiếng Việt Toàn diện** | ĐẠT | ĐẠT | Toàn bộ tài liệu kế hoạch, đặc tả API, mô hình dữ liệu, hướng dẫn chạy thử và thông báo giao diện/lỗi đều viết bằng tiếng Việt rõ ràng. |
| **II. Tính Toàn vẹn Lịch Phòng, Định Giá & Thanh Toán** | ĐẠT | ĐẠT | `EXCLUDE USING gist` trên PostgreSQL áp dụng 15 phút đệm cho lượt ở & lượt giữ chỗ, và dùng khung giờ duyệt riêng cho mã tạm lấy đồ & bảo trì; webhook thanh toán xác thực chữ ký cổng, đối chiếu mã lượt đặt – loại khoản thu – số tiền, phân biệt `provider_paid_at` với `webhook_received_at` và chuyển `NEEDS_RECONCILIATION` nếu hết hạn giữ và phòng đã cấp cho khách khác. |
| **III. Bảo mật Mã Cửa & Quyền Riêng tư Khách Lưu trú** | ĐẠT | ĐẠT | Đọc ngày sinh trên CCCD để kiểm tra tuổi qua luồng đọc `request.stream()` giới hạn 4 MB thuần trên RAM (tránh `UploadFile` tràn đĩa tạm); tách rõ 3 trạng thái mã cửa `SYNCED` / `ACTIVATED` / `REVOKED`; `audit_logs` chỉ lưu người thao tác, thời điểm và mã yêu cầu (bỏ hoàn toàn cả phần đuôi số PIN); tắt cứng `/sandbox` ở `production`. |
| **IV. Trải nghiệm Minh bạch & Ưu tiên Di động** | ĐẠT | ĐẠT | Giao diện Mobile-first cập nhật giờ nhận/trả, tổng tiền, cọc 50% tức thì từ máy chủ; nút `Gọi quản lý` ở 3 điểm chạm chính và màn hình báo lỗi khóa. |
| **V. Kiến trúc Mô-đun Đơn giản & Kiểm thử Tự động (YAGNI)** | ĐẠT | ĐẠT | Kiến trúc Modular Monolith gọn nhẹ; lịch tác vụ hẹn giờ lưu ngay trong bảng `scheduled_jobs` của DB không cần thêm Redis/RabbitMQ; kiểm thử tự động bao phủ cả tranh chấp đồng thời trên PostgreSQL và kiểm chứng không rò rỉ tệp tạm CCCD. |

---

## Project Structure

### Tài liệu thiết kế của tính năng

```text
specs/001-smart-homestay-booking/
├── spec.md                         # Đặc tả yêu cầu nghiệp vụ & tiêu chí nghiệm thu
├── plan.md                         # Kế hoạch kỹ thuật tổng thể (tệp này)
├── research.md                     # Quyết định công nghệ & giải pháp kỹ thuật (Pha 0)
├── data-model.md                   # Mô hình cơ sở dữ liệu, bảng scheduled_jobs & máy trạng thái (Pha 1)
├── quickstart.md                   # Hướng dẫn chạy demo, kiểm thử PostgreSQL & nghiệm thu (Pha 1)
├── contracts/
│   ├── rest-api.md                 # Hợp đồng REST API, luồng stream ảnh RAM & webhook (Pha 1)
│   └── external-providers.md       # Hợp đồng cổng tích hợp ngoài & năng lực khóa vật lý (Pha 1)
└── checklists/
    └── requirements.md             # Danh sách kiểm định chất lượng đặc tả
```

### Cấu trúc mã nguồn dự kiến (tại thư mục gốc kho lưu trữ)

```text
app/
├── main.py                         # Khởi tạo FastAPI, kiểm tra khóa môi trường & gắn router (chặn /sandbox ở prod)
├── config.py                       # Cấu hình biến môi trường (.env), APP_ENV & múi giờ Asia/Ho_Chi_Minh
├── db/
│   ├── session.py                  # Quản lý giao dịch PostgreSQL & xử lý retry SQLITE_BUSY cho bản demo SQLite
│   ├── models.py                   # Mô hình dữ liệu (bao gồm room_schedule_slots, payment_intents, scheduled_jobs)
│   └── migrations/                 # Kịch bản Alembic (cài đặt btree_gist EXCLUDE constraint & Trigger demo)
├── domain/
│   ├── pricing.py                  # Tính giá 4 gói, tiền cọc 50%, phần còn lại & phí gia hạn (số nguyên VNĐ)
│   ├── schedule.py                 # Tính giờ nhận/trả qua ngày, đệm 15 phút cho lượt ở/giữ & khung giờ riêng
│   ├── age_policy.py               # Tính đủ 18 tuổi chính xác theo ngày sinh tại UTC+7
│   └── permissions.py              # Phân quyền RBAC (Khách, Nhân viên dọn phòng, Quản lý quyền mã tạm, Chủ)
├── ports/
│   ├── clock.py                    # ClockPort (SystemClock; SimulatedClock chỉ tồn tại ở development/test)
│   ├── cccd_age_reader.py          # CccdAgeReaderPort (đọc ngày sinh trên CCCD từ bộ đệm RAM)
│   ├── payment_gateway.py          # PaymentGatewayPort (xác thực chữ ký cổng & chuẩn hóa payload)
│   ├── smart_lock.py               # SmartLockPort (khai báo năng lực khóa & điều khiển SYNCED/ACTIVATED/REVOKED)
│   └── notification.py             # NotificationPort
├── adapters/
│   ├── mock/                       # Bộ giả lập chỉ được phép nạp khi APP_ENV in ("development", "test")
│   └── real/                       # Khung tích hợp cổng thanh toán, khóa thông minh & đọc CCCD thật
├── services/
│   ├── auth_service.py             # Đăng ký tài khoản Khách, đăng nhập/đăng xuất 4 vai trò & khôi phục ngữ cảnh đặt phòng
│   ├── availability_service.py     # Kiểm tra lịch trống công khai & thu hồi lười (lazy expiry) các lượt giữ quá hạn
│   ├── cccd_ram_reader.py          # Đọc stream ảnh giới hạn 4 MB thuần trên RAM, cấm ghi đĩa & xóa buffer
│   ├── booking_service.py          # Nháp đặt phòng, chốt nội quy, giữ chỗ 10 phút, hủy/đổi/không đến
│   ├── payment_service.py          # Xác thực webhook, đối chiếu 3 chiều lệnh thu & xử lý tiền trả đúng hạn/về muộn
│   ├── access_code_service.py      # Sinh mã 6 số, điều kiện READY kích hoạt lần đầu -> OCCUPIED & thu hồi
│   ├── job_scheduler_service.py    # Worker bền vững trên bảng scheduled_jobs (tự phục hồi & kiểm tra trạng thái mới nhất)
│   ├── housekeeping_service.py     # Trả phòng (trả sớm thu hồi mã ngay), dọn phòng (STAFF_CLEANING_PIN), bù giờ/đổi phòng/hoàn cọc
│   ├── privacy_retention_service.py # Ẩn danh hóa dữ liệu cá nhân sau 12 tháng & xử lý yêu cầu theo Luật 91/2025/QH15
│   ├── lost_item_service.py        # Yêu cầu lấy đồ bỏ quên & phân quyền xem/đặt lại/thu hồi mã tạm
│   └── audit_service.py            # Ghi nhật ký thao tác (chỉ lưu ai, thời điểm, hành động & mã yêu cầu — 0 chữ số PIN)
├── api/
│   ├── deps.py                     # Kiểm tra phiên đăng nhập HTTP-only Cookie & phân quyền RBAC 4 vai trò
│   ├── auth_routes.py              # API Đăng ký (Khách), Đăng nhập (kèm return_booking_context) & Đăng xuất
│   ├── public_routes.py            # API xem phòng công khai & đặt phòng/stream ảnh CCCD (yêu cầu đăng nhập GUEST)
│   ├── webhook_routes.py           # API nhận thông báo từ cổng thanh toán
│   ├── staff_routes.py             # API nhân viên dọn phòng
│   ├── admin_routes.py             # API quản lý homestay, đối soát, mã tạm & lịch sử thao tác
│   └── sandbox_routes.py           # API điều khiển chạy thử (chỉ include_router khi APP_ENV in dev/test)
└── web/
    ├── routes.py                   # Điều hướng giao diện Mobile-first
    ├── templates/                  # Giao diện Jinja2 + HTMX (guest/, staff/, admin/, sandbox/)
    └── static/                     # Tài nguyên giao diện

tests/
├── unit/                           # Kiểm thử công thức giá, lịch qua ngày, tuổi tròn 18, bộ lọc cấm PIN trong log
├── integration/
│   ├── test_pg_concurrency.py      # Kiểm thử hai khách đặt trùng đồng thời chạy trên PostgreSQL thật & SQLite
│   ├── test_cccd_zero_disk.py      # Kiểm thử ảnh > 1 MB chỉ xử lý trong RAM, 0 tệp tạm trên đĩa & 0 log
│   ├── test_payment_webhooks.py    # Kiểm thử chữ ký, đối chiếu 3 chiều, trùng giao dịch, paid_at vs webhook_at
│   ├── test_scheduler_recovery.py  # Kiểm thử khởi động lại ứng dụng chạy tiếp scheduled_jobs không gửi mã 2 lần
│   ├── test_lock_and_temp_code.py  # Kiểm thử SYNCED -> ACTIVATED (READY -> OCCUPIED) -> REVOKED/EXPIRED & trả sớm thu hồi mã
│   └── test_policy_debt_privacy.py # Kiểm thử hủy mốc 24h/12h/NO_SHOW, OVERDUE_DEBT/debt_blocked & ẩn danh hóa 12 tháng (Luật 91/2025/QH15)
└── e2e/                            # Kiểm thử nghiệm thu đầu-cuối Ví dụ A, Ví dụ B, Ví dụ C & tắt /sandbox ở prod
```

---

## Thiết kế Chi tiết Các Luồng Kỹ thuật Trọng yếu (Đã Hiệu chỉnh)

### 1. Chống Đặt Trùng Phòng (`PostgreSQL GiST` chuẩn + `SQLite` Demo)

- **Phân tách quy tắc khoảng chiếm lịch trên bảng `room_schedule_slots`**:
  - **Lượt ở đã xác nhận (`BOOKING_CONFIRMED`) và Lượt giữ chỗ 10 phút (`BOOKING_HOLD`)**: Khoảng chiếm lịch bắt buộc cộng **15 phút đệm** sau giờ trả phòng → `[check_in_at, check_out_at + 15 phút)`.
  - **Mã tạm lấy đồ bỏ quên (`LOST_ITEM_HOLD`) và Bảo trì (`MAINTENANCE_BLOCK`)**: Dùng **đúng khung giờ được duyệt riêng** (`[approved_start_at, approved_end_at)` và `[block_start_at, block_end_at)`), không tự cộng thêm đệm ngoài khung giờ quản lý đã duyệt.
- **Cưỡng chế nguyên tử**:
  - Trên **PostgreSQL**: Ràng buộc `EXCLUDE USING gist (room_id WITH =, tstzrange(occupied_start_at, occupied_end_at, '[)') WITH &&) WHERE (is_active = TRUE)` chặn cứng ở mức hạt nhân DB (`SQLSTATE 23P01` → trả mã lỗi `409 ROOM_TIME_CONFLICT`).
  - Trên **SQLite (dùng cho bản chạy demo nhanh)**: Cấu hình `WAL` + `PRAGMA busy_timeout = 5000` (5 giây) và bọc hàm mở giao dịch `BEGIN IMMEDIATE` bằng cơ chế retry ngắn có backoff (tối đa 3 lần, mỗi lần cách 50–150ms) khi gặp `SQLITE_BUSY` để các giao dịch hợp lệ xếp hàng trơn tru, còn giao dịch thực sự trùng giờ bị chặn bởi Trigger chống giao thoa.
  - **Yêu cầu kiểm thử bắt buộc**: Các bài kiểm thử hai khách đặt trùng khung giờ đồng thời phải chạy xác nhận trên **cả PostgreSQL** (ngoài SQLite demo).

### 2. Thanh toán: Xác thực Cổng, Đối chiếu 3 Chiều & Phân biệt `paid_at` với `webhook_received_at`

```mermaid
sequenceDiagram
    participant PG as Cổng Thanh toán
    participant WH as Payment Webhook Handler
    participant DB as PostgreSQL (Transactions & Slots)

    PG->>WH: POST /webhooks/payments/{provider} (raw_body + signature)
    WH->>WH: 1. Xác thực chữ ký số/HMAC theo đúng cổng & hạn timestamp
    WH->>DB: 2. Kiểm tra UNIQUE (provider_name, provider_txn_id)
    alt Giao dịch đã ghi nhận trước đó
        WH-->>PG: 200 OK (Lũy đẳng - bỏ qua xử lý lặp)
    else Giao dịch mới
        WH->>DB: 3. Đối chiếu với payment_intents (mã lượt đặt + loại khoản thu + số tiền)
        alt Lệch số tiền, lệch loại khoản thu hoặc lượt đặt đã hủy
            WH->>DB: Ghi payment_transactions = NEEDS_RECONCILIATION + Cảnh báo Quản lý
        else Khớp hoàn toàn lệnh thu cọc 50%
            alt Lượt giữ 10 phút còn hiệu lực (hoặc provider_paid_at <= hold_expires_at VÀ phòng vẫn trống)
                WH->>DB: Khóa/Nâng cấp slot BOOKING_CONFIRMED + Xác nhận cọc + Lập scheduled_jobs
            else Lượt giữ đã hết hạn và phòng đã cấp cho khách khác (hoặc khách trả sau hạn giữ)
                WH->>DB: Ghi payment_transactions = NEEDS_RECONCILIATION (KHÔNG đè lịch phòng)
            end
        end
        WH-->>PG: 200 OK
    end
```

### 3. Vòng đời Mã Cửa 6 Chữ số (`SYNCED` / `ACTIVATED` / `REVOKED`), Ghi nhận Check-in Mở Cửa Lần Đầu, Thu 50% Còn Lại & Tác vụ Bền vững `scheduled_jobs`

1. **Tách rõ 3 trạng thái điều khiển mã cửa & Không gắn khoản 50% còn lại vào điều kiện gửi/kích hoạt mã**:
   - **`SYNCED` (Đã đồng bộ)**: Ngay sau khi khách đặt cọc 50% thành công để xác nhận lượt đặt, hệ thống sinh mã 6 chữ số (khác mã lượt khách liền trước tại cùng phòng, không ảnh hưởng mã khách hiện đang ở) và đồng bộ với khóa phòng. Khách được gửi mã vào mốc `check_in_at - 15 phút` ngay khi **đã nhận cọc 50% và khóa xác nhận đồng bộ (`SYNCED`)**; nếu khách đặt sát giờ dưới 15 phút thì gửi ngay khi đủ hai điều kiện này. **Khoản 50% còn lại không phải là điều kiện để gửi hoặc kích hoạt mã.** Ở trạng thái `SYNCED`, mã chưa mở được cửa.
   - **`ACTIVATED` (Đã kích hoạt)**: Dùng `room.readiness_status == READY` (cùng điều kiện `now >= check_in_at`) làm **điều kiện kích hoạt mở cửa**.
     - Khi chạm `check_in_at` và phòng đang `READY`: mã chuyển sang `ACTIVATED` để chỉ mở đúng phòng đã đặt.
     - Nếu chạm `check_in_at` mà phòng chưa `READY` (ví dụ ca trước đang `CLEANING_PENDING` dọn trễ): giữ mã ở `SYNCED` (chưa kích hoạt mở cửa) và gửi thông báo cho cả Khách lẫn Quản lý; ngay khi phòng đạt `READY` (đã xác nhận dọn xong + mã cũ đã hết hiệu lực), hệ thống kích hoạt mã sang `ACTIVATED`.
   - **`REVOKED` (Đã thu hồi)**: Khi khách hủy, đổi lịch/đổi phòng, bị đánh dấu không đến, hoặc quản lý bấm `Hoàn tất` / `Đặt lại mã` đối với mã tạm lấy đồ bỏ quên, hệ thống gửi lệnh thu hồi chủ động trước hạn xuống khóa (`REVOKE_PENDING` → `REVOKED` ngay khi khóa xác nhận).
2. **Ghi nhận Check-in Thành công & Phát sinh Duy nhất 1 Yêu cầu Thanh toán 50% Còn Lại**:
   - **Điều kiện ghi nhận check-in**: Hệ thống chỉ ghi nhận lượt đặt đã check-in thành công (`checked_in_at`, chuyển phòng sang `OCCUPIED`) khi:
     1. Khóa phòng gửi sự kiện xác nhận **mở cửa thành công lần đầu bằng mã check-in của đúng lượt đặt đó** (`SUCCESS_BOOKING_PIN`), **HOẶC**
     2. Quản lý được phân quyền bấm **Xác nhận check-in thủ công** trên trang quản trị nếu chưa nhận được sự kiện xác nhận từ khóa.
   - **Các sự kiện bị loại trừ nghiêm ngặt**: Việc hệ thống gửi mã cho khách, thao tác nhập sai mã trên bàn phím khóa hoặc việc mở cửa bằng mã tạm lấy đồ bỏ quên **tuyệt đối không được tính là check-in**.
   - **Khởi tạo khoản thu 50% còn lại lũy đẳng**:
     - Ngay khi ghi nhận check-in thành công, hệ thống khởi tạo nguyên tử **duy nhất 1 yêu cầu thanh toán phần còn lại (`REMAINING_50`)** cho lượt đặt (cưỡng chế bởi chỉ mục duy nhất `UNIQUE (booking_id) WHERE expected_purpose = 'REMAINING_50'`), hiển thị nút `Thanh toán 50% còn lại`, chuyển trạng thái sang **`Chờ thanh toán` (`AWAITING_PAYMENT`)** cho cả khách và quản lý, và gửi thông báo cho khách đúng 1 lần.
     - Kể cả khi khách mở cửa ra vào thêm nhiều lần sau đó (hoặc sự kiện từ khóa gửi về muộn sau khi quản lý đã xác nhận thủ công), hệ thống không bao giờ tạo yêu cầu thanh toán phần còn lại thứ hai.
     - **Bảo toàn hiệu lực mã cửa**: Khi khách đã check-in nhưng chưa thanh toán phần còn lại (đang `Chờ thanh toán`), mã cửa của khách **vẫn dùng được bình thường** cho đến đúng thời điểm hết hạn của lượt đặt (`check_out_at + 15 phút`).
3. **Tương thích phần cứng khóa thật & Xử lý mất mạng**:
   - Adapter khóa thật kiểm tra rõ năng lực thiết bị (`supports_remote_suspend_resume` và `has_onboard_rtc_expiry`):
     - Với khóa có lệnh tạm khóa/kích hoạt từ xa: nạp sẵn ở bước `SYNCED` (tạm khóa), gửi lệnh bật mở ở bước `ACTIVATED`.
     - Với khóa chỉ nhận PIN kèm khung giờ `[start, end]` chạy theo đồng hồ thời gian thực nội bộ (RTC) trên thân khóa: ở bước `SYNCED` hệ thống xác nhận kết nối Gateway khóa trực tuyến, và đẩy lệnh ghi PIN mở cửa xuống chip khóa khi phòng đủ điều kiện `READY` cho bước `ACTIVATED`.
     - **Khi khóa mất mạng lúc hết hạn**: Đồng hồ RTC chạy pin bên trong ổ khóa vật lý tự động ngắt hiệu lực PIN đúng giây `valid_until` (`check_out_at + 15 phút` hoặc cuối giờ hẹn mã tạm) ngay cả khi mất WiFi.
     - **Khi khóa mất mạng lúc thu hồi sớm trước hạn (`REVOKED`)**: Giữ trạng thái `REVOKE_PENDING`, lập job thử lại, cảnh báo quản lý và **chưa giải phóng sớm khung giờ còn lại trên `room_schedule_slots`** cho tới khi khóa kết nối lại xác nhận xóa mã hoặc qua hẳn `valid_until`.
4. **Bảng `scheduled_jobs` bền vững qua khởi động lại**:
   - Toàn bộ các mốc hẹn giờ (`EXPIRE_BOOKING_HOLD`, `DELIVER_CHECKIN_CODE`, `ACTIVATE_ACCESS_CODE`, `MARK_CLEANING_AT_CHECKOUT`, `EXPIRE_ACCESS_CODE`, `RETRY_REVOKE_CODE`) đều lưu vào bảng `scheduled_jobs` ngay trong cùng giao dịch nghiệp vụ.
   - Sau khi ứng dụng khởi động lại, Worker tự động quét các job `PENDING` đã đến/quá `run_at` (và các job `RUNNING` hết hạn thuê `lease_until`) để chạy tiếp.
   - **Kiểm tra trạng thái mới nhất trước khi chạy**: Khi job chạy muộn hoặc chạy lại, Worker đọc lại bản ghi lượt đặt/mã cửa trong giao dịch; nếu lượt đặt đã hủy/đổi lịch hoặc mã đã gửi rồi (`code_delivery_status == DELIVERED`), job tự đánh dấu `SKIPPED_STATE_CHANGED` để tuyệt đối không gửi mã hai lần và không cấp/kích hoạt mã cho lượt đã hủy.

### 4. Đọc Ngày sinh trên CCCD để Kiểm tra Tuổi (100% trong RAM), Mã Tạm, Nhật ký & Khóa `/sandbox`

- **Đọc ngày sinh trên CCCD để kiểm tra tuổi thuần trong RAM**:
  - Không sử dụng `UploadFile` của FastAPI/Starlette (do `SpooledTemporaryFile` tự ghi tệp tạm xuống đĩa khi vượt ngưỡng bộ nhớ 1 MB).
  - Endpoint `POST /api/v1/bookings/{booking_code}/verify-age` nhận trực tiếp thân nhị phân ảnh và đọc theo luồng `request.stream()` vào `bytearray` trong RAM với ngưỡng chặn cứng **`4 MB`** (`413` ngay nếu vượt ngưỡng), trích xuất ngày sinh để tính đủ 18 tuổi theo `UTC+7`, lưu kết quả + thời điểm kiểm tra, rồi xóa trắng bộ đệm `bytearray.clear()` trong khối `finally`. Không có tệp tạm nào được tạo và không có byte ảnh hay ngày sinh nào ghi vào log.
- **Mã tạm lấy đồ bỏ quên & Nhật ký thao tác không lưu số PIN**:
  - Chỉ quản lý có quyền tương ứng (`temp_code:approve`, `temp_code:view`, `temp_code:reset`, `temp_code:revoke`) mới được duyệt, xem mã tạm (chỉ sau khi khóa xác nhận đồng bộ), đặt lại mã tạm hoặc bấm `Hoàn tất` thu hồi mã tạm.
  - Bảng `audit_logs` chỉ ghi nhận **ai thực hiện (`actor_user_id`, `actor_role`), hành động gì, thời điểm và mã yêu cầu (`request_code` / `booking_code`)** — bỏ hoàn toàn cả phần đuôi 2 chữ số (như `56`), không lưu bất kỳ chữ số nào của mã cửa.
- **Khóa cứng `/sandbox` khỏi môi trường vận hành thật**:
  - Giao diện `/sandbox`, các API `/api/v1/sandbox/*`, đồng hồ tua nhanh `SimulatedClock` và trang/endpoint tạo webhook giả **chỉ được gắn vào ứng dụng khi `APP_ENV in ("development", "test")`**. Ở `APP_ENV="production"`, toàn bộ các thành phần này không tồn tại và bộ kiểm tra khởi động sẽ chặn chạy nếu phát hiện bất kỳ biến cấu hình giả lập nào.

---

## Thứ tự Triển khai Đề xuất (Implementation Order)

1. **Chặng 1 — Lược đồ DB, Ràng buộc GiST/SQLite, `scheduled_jobs` & Khóa Môi trường**: Thiết lập FastAPI, cấu hình `APP_ENV` chặn `/sandbox` ở Production, tạo đầy đủ bảng dữ liệu (`data-model.md`), ràng buộc `EXCLUDE USING gist` trên PostgreSQL + xử lý retry `SQLITE_BUSY` trên SQLite demo, Worker quét `scheduled_jobs` và dịch vụ `audit_service` không chứa chữ số PIN.
2. **Chặng 2 — Phòng, 4 Gói Giá, Bản chụp Nội quy & Lịch Trống**: Xây dựng quản lý phòng, 4 gói giá, phiên bản nội quy chung/riêng, chính sách hủy/đổi, số điện thoại hỗ trợ, chặn bảo trì và trang khách chọn gói tính giá/giờ nhận-trả tức thì (15 phút đệm cho lượt ở/giữ, khung giờ riêng cho bảo trì/lấy đồ).
3. **Chặng 3 — Luồng Stream Ảnh CCCD trong RAM, Giữ Phòng 10 Phút & Webhook Thanh toán**: Cài đặt bộ đọc stream ảnh giới hạn 4 MB trong RAM để **đọc ngày sinh trên CCCD kiểm tra tuổi**, giữ chỗ nguyên tử 10 phút kèm `payment_intents`, xác thực chữ ký webhook, đối chiếu 3 chiều (mã lượt đặt, loại khoản thu, số tiền) và phân biệt `provider_paid_at` với `webhook_received_at`.
4. **Chặng 4 — Mã Check-in 6 Số (`SYNCED` → `ACTIVATED` → `REVOKED`), Sự kiện Mở Cửa Lần Đầu, Thu 50% Còn Lại, Dọn Phòng & Gia hạn**: Cài đặt gửi mã `T - 15m` / sát giờ ngay khi đã nhận cọc 50% + khóa đồng bộ, kích hoạt mở cửa theo `READY`, ghi nhận check-in khi khóa báo mở cửa lần đầu bằng mã lượt đặt (hoặc quản lý xác nhận thủ công) để phát sinh đúng 1 yêu cầu thanh toán 50% còn lại + trạng thái `Chờ thanh toán` mà vẫn giữ hiệu lực mã đến `check_out_at + 15 phút`, xử lý năng lực khóa & mất mạng, nhân viên xác nhận dọn phòng và gia hạn lưu trú.
5. **Chặng 5 — Hủy/Đổi Lịch, Khách Không Đến & Mã Tạm Lấy Đồ Bỏ Quên**: Cài đặt hủy/đổi lịch hủy job cũ + thu hồi mã cũ, đánh dấu khách không đến, luồng yêu cầu bỏ quên đồ và phân quyền chi tiết cho quản lý xem/đặt lại/thu hồi mã tạm.
6. **Chặng 6 — Giao diện Quản lý 6 Trạng thái, Công cụ `/sandbox` (Dev/Test) & Kiểm thử Toàn diện**: Hoàn thiện giao diện 3 vai trò, trang `/sandbox` phục vụ demo ở `development`/`test` và chạy trọn bộ kiểm thử tự động trên cả PostgreSQL và SQLite.

---

## Danh mục Kịch bản Kiểm thử Bắt buộc (Test Plan)

1. **Kiểm thử Giá, 4 Gói, Lịch Qua Ngày & Phạm vi 15 Phút Đệm**:
   - Cả 4 gói tính đúng giá, cọc 50%, phần còn lại và lịch qua ngày (Ví dụ A & B); 15 phút đệm áp dụng đúng cho lượt ở & lượt giữ chỗ, còn lịch bảo trì và mã tạm lấy đồ dùng đúng khung giờ duyệt riêng.
2. **Kiểm thử Đặt Trùng Đồng thời trên PostgreSQL & Xử lý `SQLITE_BUSY`**:
   - Chạy bài kiểm thử nhiều khách bấm đặt trùng khung giờ đồng thời **trên PostgreSQL thật** (nghiệm thu `EXCLUDE USING gist` chỉ cho đúng 1 lượt thành công) và kiểm chứng xử lý mượt `SQLITE_BUSY` trên bản demo SQLite.
3. **Kiểm thử Đọc Ngày sinh trên CCCD Thuần trong RAM (Zero-Disk & Zero-Log)**:
   - Kiểm chứng khách tròn đúng 18 tuổi được duyệt, dưới 18 tuổi dừng lượt đặt, ảnh mờ giữ `Chưa xác minh`, ảnh `> 4 MB` bị chặn `413`.
   - Bơm ảnh kích thước `2.5 MB` – `3.5 MB` (vượt ngưỡng 1 MB của Starlette) và theo dõi thư mục tạm hệ điều hành + toàn bộ log để khẳng định **0 tệp tạm phát sinh trên đĩa và 0 dữ liệu ảnh/ngày sinh xuất hiện trong log**.
4. **Kiểm thử Đối chiếu Thanh toán & Khôi phục `scheduled_jobs`**:
   - Kiểm chứng sai chữ ký bị từ chối; webhook trùng `provider_txn_id` chỉ ghi nhận 1 lần; lệch số tiền hoặc loại khoản thu bị chuyển `NEEDS_RECONCILIATION`.
   - Kiểm chứng phân biệt `provider_paid_at` với `webhook_received_at`: trả đúng hạn nhưng webhook đến trễ khi phòng còn trống vs khi phòng đã cấp cho khách khác (`NEEDS_RECONCILIATION`).
   - Giả lập tắt ứng dụng trước mốc `11:45`, bật lại lúc `11:47` → `scheduled_jobs` tự gửi mã bù đúng 1 lần; nếu lượt đặt đã hủy trong lúc đó hoặc chạy lại lần 2 thì không gửi mã lặp và không cấp mã cho lượt đã hủy.
5. **Kiểm thử Vòng đời Mã Cửa (`SYNCED` / `ACTIVATED` / `REVOKED`), Check-in Mở Cửa Lần Đầu, Thu 50% Còn Lại, Mã Tạm & Khóa `/sandbox`**:
   - **Khách đã cọc 50% nhưng chưa trả đủ**: Kiểm chứng khách vẫn nhận được mã đúng mốc (`T - 15 phút` hoặc ngay khi đặt sát giờ `< 15 phút`) và mở được đúng phòng từ giờ nhận phòng khi phòng `READY`.
   - **Điều kiện phát sinh yêu cầu thanh toán 50% còn lại**: Kiểm chứng khi mới gửi mã, khi nhập sai mã trên khóa hoặc khi mở cửa bằng mã tạm lấy đồ bỏ quên đều **không** tính là check-in và chưa phát sinh yêu cầu thanh toán 50% còn lại; chỉ sau lần mở cửa thành công đầu tiên bằng đúng mã lượt đặt (hoặc quản lý xác nhận check-in thủ công) mới bật nút `Thanh toán 50% còn lại`, gửi thông báo, hiển thị trạng thái `Chờ thanh toán` cho khách & quản lý, và chỉ tạo đúng 1 yêu cầu thanh toán phần còn lại dù khách mở cửa thêm nhiều lần; trong suốt trạng thái `Chờ thanh toán`, mã cửa vẫn mở được bình thường cho tới `check_out_at + 15 phút` (tự ngắt qua đồng hồ RTC kể cả khi giả lập khóa mất mạng).
   - Nghiệm thu Ví dụ C (`16:00–16:10`), quyền RBAC xem/đặt lại/thu hồi mã tạm, giữ khóa lịch khi `REVOKE_PENDING` lúc mất mạng, kiểm tra `audit_logs` không chứa bất kỳ chữ số PIN nào (kể cả 2 số đuôi), và xác nhận khi đặt `APP_ENV=production` thì mọi đường dẫn `/sandbox*` đều trả `404` và cấm bật Mock/SimulatedClock.

---

## Complexity Tracking

> Không có vi phạm Hiến chương nào cần giải trình. Toàn bộ điều chỉnh đều củng cố độ tin cậy giao dịch, an toàn dữ liệu và tính thực tế khi kết nối phần cứng khóa mà vẫn giữ kiến trúc gọn nhẹ đúng nguyên tắc YAGNI.
