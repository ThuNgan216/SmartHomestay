# Hướng dẫn Dựng File Figma & Đặc tả Component (Phương án c): Smart Homestay

> **Trạng thái Figma hiện tại**: **Chưa tạo file Figma trực tiếp**, vì môi trường hiện tại chưa cài đặt hoặc kết nối plugin/MCP Figma (`antigravity-plugins-partners/plugin/figma` chưa được cài và chưa có tài khoản plugin kết nối). Tài liệu này cung cấp đầy đủ thông số để bạn hoặc designer dựng trực tiếp file Figma chuẩn 1-1 với [ui-design.md](./ui-design.md) và [tokens.json](./tokens.json) (hoặc nạp tự động ngay sau khi bật plugin Figma).

---

## 1. Quy ước Chung & Thiết lập Figma Variables

1. **Nhập Tokens**:
   - Tạo Collection `SmartHomestay_Tokens` với 2 Mode: **`Light`** (mặc định Hướng 2) và **`Dark`** (bổ sung theo quyết định đã duyệt).
   - Ánh xạ toàn bộ các khóa màu trong [tokens.json](./tokens.json) (`bg.*`, `border.*`, `brand.*`, `status.*`, `text.*`).
2. **Text Styles**:
   - `Heading/H1` (`Plus Jakarta Sans Bold 24/32`), `Heading/H2` (`20/28`), `Heading/H3` (`18/24`).
   - `Body/LG` (`Inter Regular/Medium 16/24`), `Body/MD` (`Inter 14/20`), `Meta/SM` (`Inter 12/16`).
   - `Mono/PIN` (`JetBrains Mono Bold 28/32`, `tabular-nums`), `Mono/Price` (`16/22`, `tabular-nums`), `Mono/Timeline` (`14/20`).
3. **Quy chuẩn Accessibility & UI UX Pro Max**:
   - Mọi icon dùng **SVG vector** (Lucide/Heroicons, kích thước `16px`/`20px`/`24px`); **tuyệt đối không dùng emoji**.
   - Vùng chạm tối thiểu **`44px`** cho chip/nút phụ, **`48px`** cho nút hành động chính (CTA).
   - Mọi màn hình biểu mẫu có **Focusable Error Summary** ở đầu form + lỗi inline `role="alert"`.
   - Không đưa khối `Chế độ mô phỏng (/sandbox)` vào các màn hình chính (Web Production 100%).

---

## 2. Đặc tả Component Library (`02_Components`)

| Component | Variants bắt buộc | Thông số Auto Layout & Hành vi |
|---|---|---|
| `Topbar/Guest` | `Guest_Public`, `Guest_LoggedIn`, `Light` / `Dark` | Cao `56px`, ngang `padding 12px 16px`, trái logo `SH Smart Homestay`, phải `Gọi quản lý` (`>=44px`) + `Đăng nhập`/`Đăng xuất`. |
| `Topbar/Admin` | `OWNER` (có nút `Phân quyền RBAC`), `MANAGER`, `STAFF`, `Light`/`Dark` | Nền `bg.timelinePin`, hiển thị tên + vai trò RBAC + `Hotline`, nút `+ Bảo trì` (`>=44px`), `Đăng xuất`. |
| `PackageChipGroup` | `Selected`, `Default`, `Overnight_Locked`, `Light`/`Dark` | Lưới `2×2` trên `360px` (`gap 8px`), mỗi chip cao tối thiểu `44px`, góc bo `12px`. |
| `FilterSummaryBar` | `Collapsed`, `Expanded` | Khi `Collapsed`: thanh gọn `3 giờ • 12:00 → 15:00` + nút `Đổi gói / giờ`. |
| `StayTimelineBar` | `Light` / `Dark` | Nền `bg.timelinePin`, chữ giờ nhận `brand.pinHighlight` (`#5EEAD4`) → mũi tên → giờ trả (`#FFFFFF`). |
| `PinBox6Digits` | `SYNCED`, `ACTIVATED`, `REVOKED`, `SYNC_FAILED`, `Light`/`Dark` | 6 ô vuông `44×52px` (`gap 6px`), font `Mono/PIN`, kèm nhãn trạng thái và lưu ý mã minh họa. |
| `BookingStatusRow6` | `CONFIRMED`, `CHECKED_IN`, `CHECKED_OUT`, `OVERDUE_DEBT`, `CANCELLED` | 6 huy hiệu: `1.Tuổi`, `2.Cọc 50%`, `3.Còn lại`, `4.Khóa`, `5.Gửi mã`, `6.Dọn phòng` + cột nút khóa/ẩn theo trạng thái. |
| `BottomSheet360` | `BookingDetail`, `LostItemApprove`, `MaintenanceCreate`, `Light`/`Dark` | Rộng `360px`, bo góc trên `16px`, thanh kéo trên đỉnh, nút thao tác chính cao `48px` không cắt chữ. |
| `CountdownHold10m` | `Active_Warning`, `Expired_Danger` | Nền `status.warningBg`, **chỉ hiện sau khi qua 18+ và bấm bắt đầu cọc**. |
| `AlertBanner` | `ErrorSummary`, `InlineError`, `LateCleaning3Choices`, `DebtBlocked` | Có icon SVG cảnh báo, viền trái `4px` màu semantic, gắn action link/nút khắc phục cụ thể. |
| `EmptyState` | `NoRooms`, `NoReconcile`, `NoCleaningTasks`, `NoAuditLogs` | Icon SVG `40px`, tiêu đề ngắn, mô tả hướng dẫn + nút CTA (ví dụ `Đổi khung giờ khác`). |
| `SkeletonLoader` | `RoomCardSkeleton`, `AdminRowSkeleton` | Khối shimmerbo `12px` đúng kích thước thẻ thật để tránh giật bố cục (CLS = 0). |

---

## 3. Danh sách Frame cần dựng theo Page

### Page `03_Guest_Mobile_360` (Khung `360×800`, dựng cả bản `Light` & `Dark`)
- `G01_Rooms_List`: Thanh lọc gói `2×2` (thu gọn khi đã chọn) + danh sách phòng `P101`/`P102`/`P201` (`Trống lịch` / `Bận đến HH:MM`).
- `G02_Room_Detail`: Thư viện ảnh `16:10`, bộ chọn 4 gói + `StayTimelineBar`, tách bạch Tổng / Cọc 50% / 50% còn lại + dòng dự kiến gửi mã `11:45`, nội quy `v1.2` + chính sách hoàn cọc, thanh đáy `48px`.
- `G03_Auth_Return`: Đăng nhập/Đăng ký + banner xác nhận lại khi lịch/giá vừa đổi lúc đăng nhập.
- `G04_CCCD_Verify_And_Deposit`: Checkbox đồng ý Luật `91/2025/QH15` (`Không lưu ảnh`), nút `Quét CCCD`, 3 biến thể kết quả (`18+` / `Ảnh mờ` / `<18 tuổi dừng ngay`), biến thể hiện `CountdownHold10m` khi bấm bắt đầu cọc.
- `G05_Deposit_Checkout_States`: Đang xác nhận thanh toán / Lỗi thử lại trong 10p / Hết hạn 10p / Tiền về muộn `Cần đối soát`.
- `G06_Booking_Detail_PIN`: 4 biến thể theo mốc (`11:45 SYNCED`, `12:00 ACTIVATED`, `12:03 CHECKED_IN` bật nút trả 50%, `PAID 100%`) + lưới `2×2` thao tác nhanh.
- `G07_Late_Cleaning_3_Choices`: Phòng chưa `READY` lúc `12:00` với 3 lựa chọn (`Chờ dọn & bù giờ` / `Đổi phòng` / `Hoàn 100% cọc`).
- `G08_Extend_Cancel_Debt`: Gia hạn kiểm tra `+15p` đệm, hủy theo mốc `24h`/`12h`/`<12h`, cảnh báo `OVERDUE_DEBT` (`debt_blocked`) + nút tất toán.
- `G09_Stay_Guests`: Checkbox đồng ý + danh sách người ở cùng (`CCCD`/`Hộ chiếu`, chặn vượt `max_guests`).
- `G10_Privacy_Profile`: Xem/sửa/rút đồng ý/yêu cầu xóa dữ liệu cá nhân (chính sách 12 tháng).

### Page `04_Admin_Desktop & Mobile_360` (`1280×800` & `360×800`, `Light` & `Dark`)
- `A01_Admin_Dashboard_Desktop`: Trục lịch qua ngày `08:00 → 12:00 (+1)` (kèm đoạn đệm `15p` và callout `#LR-018`), bảng `BookingStatusRow6`, bảng đối soát, Nhật ký `0` PIN.
- `A02_Admin_Mobile_360_BottomSheet`: Danh sách thẻ phòng + `BottomSheet360` chi tiết lượt đặt & nút `48px`.
- `A03_Reconcile_Debt_Maintenance`: Xử lý `NEEDS_RECONCILIATION`, `OVERDUE_DEBT`, modal/sheet tạo `maintenance_blocks`, đánh dấu `NO_SHOW`, hủy do chủ.
- `A04_LostItem_TempCode_RBAC`: Duyệt `#LR-018` khi `READY`, 3 nút tách quyền (`Xem mã`, `Đặt lại`, `Hoàn tất`), nhật ký `0` PIN.
- `A05_Settings_Management`: Cấu hình phòng, 4 gói giá, nội quy, SĐT hỗ trợ (`settings:manage`).
- `A06_Users_RBAC_OwnerOnly`: Màn hình quản trị tài khoản & quyền chi tiết (chỉ hiện với `OWNER`).

### Page `05_Staff_Mobile_360` (`360×800`, `Light` & `Dark`)
- `S01_Staff_Cleaning_List`: Chỉ hiện phòng `CLEANING_PENDING`, hướng dẫn `STAFF_CLEANING_PIN`/chìa cơ, nút `Xác nhận đã dọn xong` (`48px`), ẩn hoàn toàn PIN khách/CCCD/doanh thu.
- `S02_Staff_Dual_Condition_States`: So sánh trạng thái bấm dọn xong lúc `15:10` (chờ mã hết hạn `15:15`) vs `15:15+` (`READY` ngay).

### Page `06_States_Errors_RBAC`
- `E01_Loading_Skeletons`, `E02_Empty_States`, `E03_Validation_And_Lock_Errors` (`SYNC_FAILED`, `REVOKE_PENDING` + `Gọi quản lý`), `E04_RBAC_Button_Matrix`, `E05_Sandbox_Reference_Only` (ghi chú riêng biệt ngoài luồng Production).

---

## 4. Bản đồ Nối dây Prototype (`07_Interactive_Prototype`)

1. **Luồng Khách (Mobile `360px`)**:
   `G01` → chạm phòng `P101` → `G02` → tick nội quy & bấm `Đặt phòng` → `G03` (đăng nhập) → `G04` (quét CCCD `18+` → bấm bắt đầu cọc bật `09:59`) → `G05` → `G06 (11:45 SYNCED)` → `G06 (12:00 ACTIVATED)` / nhánh `G07` → `G06 (12:03 CHECKED_IN + Trả 50%)` → `G06 (PAID 100%)` → nhánh `G09` / `G10`.
2. **Luồng Quản lý & Chủ (Desktop `1280px` + Mobile `360px`)**:
   `A01` → chạm thẻ `P101` trên mobile → `A02 (BottomSheet360)` → chạm `#LR-018` → `A04` (`Duyệt` → `Xem mã` → `Đặt lại` → `Hoàn tất`) → từ `A01` bấm `Phân quyền RBAC` (vai trò `OWNER`) → `A06`.
3. **Luồng Nhân viên Dọn phòng (Mobile `360px`)**:
   `S01` → chạm `Xác nhận đã dọn xong` → `S02` (trường hợp `15:10` chờ `15:15` vs `15:25` sang `READY` ngay).
4. **Chuyển đổi Theme**: Nối nút toggle ở Page `01`/`07` chuyển qua lại giữa chế độ Variable `Light` và `Dark` trên toàn bộ frame mẫu.
