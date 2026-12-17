# Đặc tả Thiết kế Giao diện Người dùng (Đã chốt Hướng 2): Smart Homestay

**Tính năng**: `001-smart-homestay-booking`  
**Ngày chốt hướng thiết kế**: 2026-12-13  
**Hướng thiết kế đã chọn**: **Hướng 2 — Hiện Đại Thông Minh & Sắc Nét (`Smart Urban Crisp`)**  
**Trạng thái**: Đã thiết kế chi tiết 5 màn hình chính ưu tiên điện thoại — Chờ duyệt để chuyển sang viết mã nguồn (`/speckit-tasks` → `/speckit-implement`).

---

## 1. Hệ thống Quy chuẩn Thiết kế (Design System Tokens)

### 1.1. Bảng màu Chính thức (Mã HEX)
| Vai trò màu | Mã HEX | Ứng dụng trên giao diện |
|-------------|--------|-------------------------|
| Nền trang chính (`Background`) | `#F4F6F9` | Nền xám băng sáng, tách bạch rõ các khối thẻ thông tin trên điện thoại |
| Nền thẻ (`Card Surface`) | `#FFFFFF` | Thẻ phòng, thẻ chi phí, thẻ nội quy, thẻ lượt đặt (viền `#DCE3EC`) |
| Khối Timeline Giờ & Hộp Mã Khóa (`Slate Dark`) | `#0F172A` | Nền thanh Giờ nhận → Giờ trả và hộp hiển thị 6 ô số mã cửa thông minh |
| Chữ nổi trên nền tối (`Mint Cyan`) | `#5EEAD4` | Làm nổi bật Giờ nhận phòng và 6 chữ số mã cửa trên nền `#0F172A` |
| Màu thương hiệu & Nút chính (`Primary Teal`) | `#0F766E` | Gói lưu trú đang chọn, nút Đặt cọc 50%, nút Thanh toán 50% còn lại (chữ `#FFFFFF`) |
| Nền nhấn tiền cọc (`Soft Teal Tint`) | `#ECFDF5` | Tô nổi dòng `Tiền cọc 50%` và huy hiệu `Đã thanh toán đủ` / `Trống lịch` |
| Màu chú ý / Đếm ngược (`Amber Accent`) | `#F59E0B` / `#D97706` | Đồng hồ đếm ngược giữ phòng 10 phút và nhãn `Chờ thanh toán` sau khi check-in |
| Màu cảnh báo / Thu hồi (`Danger Red`) | `#DC2626` | Nút `Không mở được cửa`, `Khách không đến` và `Hoàn tất / Thu hồi mã tạm` |
| Chữ chính / Chữ phụ & Độ tương phản | `#0F172A` / `#475569` | Tiêu chí tương phản theo từng cặp màu (WCAG 2.1): `#0F172A` trên `#FFFFFF`/`#F4F6F9` đạt `> 15:1` (AAA); `#475569` trên `#FFFFFF` đạt `~7.5:1` (AAA); `#5EEAD4` trên `#0F172A` đạt `~12:1` (AAA); `#FFFFFF` trên `#0F766E` đạt `~5.4:1` (AA). |

### 1.2. Hệ chữ (Typography hỗ trợ 100% Tiếng Việt)
- **Font tiêu đề**: `Plus Jakarta Sans` (`700–800`) — Gọn khỏe, dấu tiếng Việt sắc nét trên màn hình hẹp (`18px–24px`).
- **Font nội dung & nhãn biểu mẫu**: `Inter` (`400–600`) — Nội dung chính dùng cỡ **`14px–16px`** (chỉ dùng `12px` cho thông tin phụ / chú thích).
- **Font hiển thị mốc giờ, giá tiền & mã PIN 6 chữ số**: `JetBrains Mono` (`600–800`, `tabular-nums`) — Đảm bảo các con số giờ `12:00 → 15:00`, giá `400.000đ` / `200.000đ` và 6 ô mã cửa ví dụ `4 8 2 9 1 5` tách bạch tuyệt đối, không nhầm lẫn.

### 1.3. Quy tắc Bố cục Ưu tiên Điện thoại (Mobile-First)
- Thiết kế chuẩn cho chiều rộng `360px – 430px` trước, tự động mở rộng thành lưới 2–3 cột trên máy tính bảng/máy tính cho Quản lý.
- Vùng chạm (touch target) giữ tối thiểu **`44px`** cho các nút phụ/chip chọn, và ưu tiên **`48px`** cho các nút thao tác quan trọng (CTA đặt cọc, thanh toán 50%, chụp/tải ảnh CCCD, gọi quản lý).
- Nút `Gọi quản lý` (sử dụng `support_phone` của homestay) luôn hiện diện cố định ở góc phải thanh đầu trang chi tiết phòng, trang lượt đặt và mục hỗ trợ.

---

## 2. Đặc tả Chi tiết 5 Màn hình Chính

### 2.1. Màn hình 1 — Danh sách Phòng (`/` — Guest Mobile)
- **Thanh đầu trang**: Tên thương hiệu Smart Homestay và nút `Gọi quản lý`.
- **Khối lọc gói & thời gian ghim đầu danh sách**:
  - Trên màn hình hẹp `360px`, 4 lựa chọn gói (`3 giờ` | `6 giờ` | `12 giờ` | `Qua đêm`) hiển thị dạng **chip cuộn ngang** hoặc **bố cục lưới 2×2** (chiều cao mỗi chip tối thiểu `44px`), kèm bộ chọn ngày & giờ nhận phòng (tự động khóa `22:00 → 11:00 hôm sau` khi chọn gói `Qua đêm`).
  - **Thu gọn bộ lọc sau khi khách đã chọn** (chỉ giữ thanh tóm tắt gọn `3 giờ • 12:00 → 15:00` + nút `Đổi`) để nhường không gian hiển thị cho danh sách phòng.
  - Thanh Timeline nền `#0F172A` tóm tắt ngay bên dưới: `Nhận: 12:00 (13/12) → Trả: 15:00 (13/12)`.
- **Danh sách thẻ phòng**:
  - Ảnh phòng tỷ lệ `16:10`, góc trên trái gắn nhãn `● TRỐNG LỊCH • KHÓA SỐ` (hoặc với phòng đang có khách thì ghi rõ mốc trống kế tiếp đã cộng 15 phút đệm, ví dụ `● BẬN ĐẾN 15:15`).
  - Chân thẻ hiển thị song song **Tổng giá gói** và **Cọc 50%** bằng font `JetBrains Mono` cùng nút `Chọn gói →`.

### 2.2. Màn hình 2 — Chi tiết Phòng và Chọn Gói (`/rooms/{id}`)
- **Thanh điều hướng**: Nút quay lại tên phòng và nút `Gọi quản lý`.
- **Thư viện ảnh phòng `16:9` / `16:10`**: Hiển thị chỉ báo số ảnh (`1/6`) và huy hiệu `● PHÒNG SẴN SÀNG | KHÓA SỐ 6 SỐ`.
- **Khối 1 — Bộ chọn 4 gói & Thanh Timeline Giờ Nhận – Trả**:
  - 4 ô chọn gói bố cục 2×2 hoặc chip cuộn ngang hiển thị tên gói và giá rút gọn (`3 giờ 400k`, `6 giờ 650k`, `12 giờ 950k`, `Qua đêm 800k`).
  - Ngay bên dưới là thanh Timeline `#0F172A` hiển thị cỡ chữ lớn `GIỜ NHẬN PHÒNG` (`#5EEAD4`) ━━▶ `GIỜ TRẢ PHÒNG` (`#FFFFFF`), cập nhật tức thì từ máy chủ qua HTMX mỗi khi khách chạm đổi gói.
  - **Kiểm tra lại khi quay về từ Đăng nhập**: Nếu khách chưa đăng nhập bấm `Đặt phòng`, sau khi đăng nhập/đăng ký thành công và quay lại đúng phòng, gói và giờ đã chọn, hệ thống tự động kiểm tra lại lịch trống và giá hiện hành; nếu phòng vừa có người giữ/đặt hoặc giá vừa thay đổi thì hiển thị thông báo rõ ràng để khách xác nhận lại (tuyệt đối không âm thầm tự đổi lựa chọn).
- **Khối chi phí tách bạch + Dòng thông báo nhận mã**:
  1. `Tổng giá gói (chốt khi đặt cọc)`: `400.000đ`
  2. `Tiền cọc 50% (để giữ & xác nhận đặt phòng)` *(tô nền `#ECFDF5`, chữ `#0F766E` đậm)*: `200.000đ`
  3. `50% còn lại (thu sau khi mở cửa)`: `200.000đ`
  4. Dòng thông báo riêng rõ ràng: **`“Mã dự kiến gửi 11:45 — mở được từ 12:00 nếu phòng sẵn sàng.”`**
- **Khối 2 — Nội quy & Chính sách hoàn hủy theo phiên bản**:
  - Ghi rõ số phiên bản hiện hành (ví dụ `Phiên bản v1.2`), chính sách hoàn cọc (`>= 24h` hoàn `100%`, `12h–<24h` hoàn `50%`, `< 12h / NO_SHOW` giữ `100%`), nút mở xem toàn văn và ô tick bắt buộc `Tôi đã đọc & xác nhận nội quy v1.2`.
- **Thanh hành động đáy màn hình**: Bên trái hiển thị lại mức `Cọc 50% ngay: 200.000đ`, bên phải là nút chính `#0F766E` cao `48px`: `Đặt phòng ngay` (nếu chưa đăng nhập sẽ chuyển Đăng nhập giữ ngữ cảnh) hoặc `Kiểm tra tuổi CCCD →`.

### 2.3. Màn hình 3 — Xác minh CCCD (18+) và Đặt cọc 50% (`/bookings/{code}/verify-and-deposit`)
- **Thanh trạng thái đỉnh & Điều kiện khởi động đồng hồ 10 phút**:
  - Ở bước đang chụp/tải và xác minh ảnh CCCD, **chưa hiển thị đồng hồ 10 phút**.
  - **Đồng hồ đếm ngược giữ chỗ `⏱ Giữ chỗ: 09:59` (nền vàng `#FEF3C7`) CHỈ bắt đầu chạy khi khách đã xác minh đủ 18 tuổi VÀ bấm nút bắt đầu thanh toán cọc** (lúc này hệ thống kiểm tra lại phòng còn trống, chốt giá/nội quy và khóa slot nguyên tử 10 phút).
- **Khối 1 — Thông tin khách đứng tên**: Họ tên và số điện thoại liên hệ nhận mã cửa.
- **Khối 2 — Đọc ngày sinh trên thẻ CCCD để kiểm tra tuổi (18+)**:
  - Trên web thật **chỉ có duy nhất thao tác `Chụp hoặc tải ảnh CCCD`** kèm đồng ý xử lý ảnh và lưu số CCCD. Nhãn nêu rõ ảnh và ngày sinh trích xuất không được lưu, số CCCD chỉ lưu mã hóa tối đa 12 tháng sau trả phòng; không hiển thị nút giả lập tuổi trên web thật.
  - Hiển thị rõ 3 trạng thái phản hồi:
    - `Đủ 18 tuổi hợp lệ` (nền xanh `#ECFDF5`) → Mở khóa nút **`Bắt đầu thanh toán cọc 50%`** (`48px`).
    - `Chưa xác minh — Ảnh mờ` (nền vàng `#FFFBEB`) → Cho phép bấm `Quét lại CCCD`, khóa nút thanh toán.
    - `Dừng lượt đặt — Chưa đủ 18 tuổi` (nền đỏ `#FEF2F2`) → Dừng lượt đặt ngay, không thu cọc.
- **Khối 3 — Tóm tắt chốt giá & Thanh toán Cọc 50%**:
  - Khung nền `#0F172A` khóa lại phòng, khung giờ, phiên bản nội quy đã đồng ý và số tiền `Cọc 50% thanh toán ngay`, kèm nút `#0F766E` cao `48px` chuyển sang cổng thanh toán (và cho phép thử lại nếu giao dịch lỗi khi đồng hồ 10 phút vẫn còn).

### 2.4. Màn hình 4 — Trang Lượt Đặt và Mã Check-in 6 Chữ Số (`/bookings/{code}`)
- **Thanh đầu trang**: Mã lượt đặt (`#SH-261213 • P101`), khung giờ lưu trú và nút `Gọi quản lý` + `Đăng xuất`.
- **Hộp Mã Cửa Thông Minh 6 Chữ Số (`#0F172A`)**:
  - Hiển thị 6 ô số riêng biệt cỡ lớn (ví dụ minh họa `[4] [8] [2] [9] [1] [5]` — chỉ là mã minh họa trên bản thiết kế, không dùng làm mã mặc định hay mã thật; font `JetBrains Mono` màu `#5EEAD4`).
  - **Phân tách môi trường Demo vs Web thật**: Các nút tua giờ thử nghiệm (`11:45`, `12:00`, `12:03`) **chỉ xuất hiện trong môi trường thử nghiệm có nhãn `Chế độ mô phỏng` (`/sandbox`)**; web thật chỉ hiển thị trạng thái thực tại của lượt đặt:
    - **Trước 15 phút (`11:45`)**: Gửi/hiển thị mã ngay khi đã nhận cọc 50% và khóa `SYNCED`; nhãn `SYNCED • CHỜ 12:00`; chưa hiện nút trả 50% còn lại.
    - **Đúng giờ nhận khi phòng Sẵn sàng (`12:00`)**: Nhãn `ACTIVATED • MỞ ĐƯỢC CỬA`; khi khách chưa mở cửa thì vẫn chưa tính là check-in và chưa hiện nút trả 50% còn lại.
    - **Nhánh Phòng chưa sẵn sàng lúc `12:00`**: Mã vẫn giữ trạng thái chưa kích hoạt mở cửa (`SYNCED`), hệ thống thông báo rõ cho khách *"Phòng đang hoàn tất dọn dẹp"* và hiển thị 3 lựa chọn xử lý: `(1) Chờ dọn & bù giờ trả phòng`, `(2) Đổi phòng trống tương đương`, hoặc `(3) Hoàn 100% tiền cọc`.
    - **Khách mở cửa lần đầu (`12:03`)**: Đổi nhãn sang `ĐÃ CHECK-IN LÚC 12:03`; thẻ thanh toán chuyển sang nhãn hổ phách **`CHỜ THANH TOÁN`** và bật nút lớn `#0F766E` cao `48px` **`Thanh toán 50% còn lại (200.000đ) →`** (ghi rõ mã cửa vẫn dùng bình thường tới `15:15`).
    - **Sau khi trả nốt 50%**: Nhãn xanh `ĐÃ THANH TOÁN ĐỦ 100%`, số tiền còn lại `0đ`.
- **Lưới nút thao tác nhanh (2x2)**: `+ Gia hạn giờ ở`, `Đổi lịch / Hủy`, `Không mở được cửa` (cảnh báo ngay cho quản lý + bật gọi nhanh), `Báo bỏ quên đồ`, kèm liên kết mở lại đúng `Nội quy đã xác nhận`.

### 2.5. Màn hình 5 — Trang Quản lý Lịch Phòng & Mã Tạm (`/admin` & `/staff/cleaning` — Đã chốt theo Bản mẫu Desktop & Mobile `360px`)
- **Bản mẫu tham chiếu**: [smart_homestay_admin_desktop_prototype.html](../../docs/pttkht/giao-dien/smart_homestay_admin_desktop_prototype.html) và ảnh kiểm tra bề rộng chuẩn `360px` [11_mobile_360_bottom_sheet.png](../../docs/pttkht/hinh/11_mobile_360_bottom_sheet.png).
- **Thanh điều hành đỉnh (`#0F172A`)**: Hiển thị tài khoản đang đăng nhập, vai trò RBAC (`OWNER` / `MANAGER` / `HOUSEKEEPING_STAFF`), SĐT hỗ trợ (`support_phone`), nút `+ Bảo trì`, nút `Phân quyền RBAC` (**chỉ hiển thị cho `OWNER`**) và `Đăng xuất`.
- **Khối 1 — Lưới lịch phòng trực quan theo giờ qua ngày (Desktop & Mobile)**:
  - Trục giờ kéo liên tục qua mốc nửa đêm (`08:00 (13/12)` → `00:00 (14/12)` → `12:00 (14/12)`) để hiển thị **trọn vẹn lượt gói Qua đêm `22:00 → 11:00` nối liền đoạn đệm `15 phút` tới `11:15` hôm sau**, tránh đọc nhầm phòng trống.
  - **Đúng tỷ lệ thời gian thực tế**: Thanh lấy đồ `16:00–16:10` (10 phút) giữ mảnh đúng tỷ lệ thực tế, gắn **đường nối Callout bấm xem chi tiết `#LR-018`** (không kéo giãn thanh 10 phút để nhét chữ).
  - **Bố cục trên điện thoại (`360px`)**: Hỗ trợ cuộn ngang trục giờ hoặc xem **danh sách thẻ theo từng phòng**; chạm vào thẻ lượt đặt (ví dụ `P101`) sẽ mở **Bottom Sheet chi tiết trượt từ đáy màn hình** hiển thị đầy đủ trạng thái, ràng buộc nút và thao tác `48px` không cắt chữ.
- **Khối 2 — Quy tắc khóa/ẩn nút theo trạng thái thực tế trên từng lượt đặt**:
  - 6 ô huy hiệu gọn: `1. Tuổi (18+)` | `2. Cọc 50%` | `3. Phần còn lại (Chờ thanh toán / Đã đủ / OVERDUE_DEBT)` | `4. Khóa (SYNCED/ACTIVATED/REVOKED)` | `5. Gửi mã` | `6. Dọn phòng`.
  - **Ràng buộc tương tác (không chỉ tô màu)**:
    - Với lượt đã **`Đang ở / Chờ thanh toán` (`CHECKED_IN`)** (ví dụ `P101` sau `12:03`): **ẩn hoặc vô hiệu hóa hoàn toàn cả hai nút `Check-in thủ công` và `Khách không đến`**.
    - Chỉ cho phép **`Check-in thủ công`** khi: đã đến giờ nhận phòng, phòng đã `Sẵn sàng` và chưa nhận sự kiện mở cửa từ khóa.
    - Chỉ cho phép **`Khách không đến` (`NO_SHOW`)** khi: đã qua hạn nhận phòng và chưa có sự kiện check-in (giữ 100% cọc, không tự động thu thêm 50% còn lại).
- **Khối 3 — Chế độ Nhân viên dọn phòng (`/staff/cleaning`)**:
  - Khi đăng nhập bằng `HOUSEKEEPING_STAFF`, giao diện tự thu gọn chỉ hiển thị danh sách phòng `CHỜ DỌN` (`CLEANING_PENDING`) và nút `Xác nhận đã dọn xong` (`48px`), ghi chú vào phòng bằng `STAFF_CLEANING_PIN` / chìa cơ, ẩn hoàn toàn mã cửa khách, CCCD và doanh thu.
- **Khối 3 — Duyệt & Quản lý Mã tạm lấy đồ bỏ quên (RBAC)**:
  - Hiển thị thông tin đối chiếu khách đứng tên lượt đặt cũ và khung giờ hẹn khi phòng trống.
  - Ba nút tách quyền rõ rệt: `Xem mã` (chỉ mở cho quản lý có quyền `temp_code:view` sau khi khóa đồng bộ), `Đặt lại mã` (`temp_code:reset` — vô hiệu mã cũ, không ảnh hưởng lượt đặt khác) và `Hoàn tất` (`temp_code:revoke` — thu hồi ngay và giải phóng lịch sau khi khóa xác nhận). Nhật ký thao tác lưu người bấm, giờ và mã yêu cầu (`#LR-018`) với `0` chữ số PIN.
- **Màn hình/Khối Danh sách Người ở (`stay_guests`), Đồng ý Dữ liệu Cá nhân (Luật `91/2025/QH15`), Công nợ & Dọn trễ (`FR-048` – `FR-051`)**:
  - Ở luồng khách hàng (`360px`):
    - **Trước khi chụp/tải ảnh CCCD hoặc nhập danh sách người ở**: hiển thị hộp thông báo xử lý dữ liệu cá nhân (mục đích quản lý lưu trú & kiểm tra tuổi, đơn vị nhận dữ liệu, chính sách lưu giữ đã xác nhận, quyền xem/sửa/rút đồng ý/yêu cầu xóa) kèm checkbox đồng ý bắt buộc.
    - **Biểu mẫu Danh sách người ở cùng (`/bookings/{code}/stay-guests`)**: cho phép thêm từng người ở cùng (tối đa `max_guests` của phòng) với các trường `Họ tên`, `Giới tính`, `Ngày sinh`, `Quốc tịch`, `Loại giấy tờ (CCCD / Hộ chiếu)`, `Số giấy tờ`; nút chạm tối thiểu `44px`, CTA lưu `48px`.
    - **Màn hình Hồ sơ Quyền riêng tư (`/guests/me/privacy`)**: xem, chỉnh sửa, rút lại đồng ý hoặc gửi yêu cầu xóa/hạn chế xử lý dữ liệu cá nhân.
    - **Xử lý dọn trễ & Công nợ**: màn hình chọn phương án khi phòng dọn trễ (bù giờ / đổi phòng / hoàn 100% cọc) và biểu ngữ cảnh báo công nợ `OVERDUE_DEBT` kèm nút tất toán để gỡ `debt_blocked`.
  - Ở trang quản trị (`MANAGER`/`OWNER`): bổ sung thẻ `Công nợ 50% quá hạn (OVERDUE_DEBT)` và bảng chính sách hoàn cọc theo mốc `>= 24h / 12h–<24h / <12h`.

---

## 3. Phạm vi & Quy chuẩn Dựng Figma Đã Duyệt (Sau T001–T048)

### 3.1. Các quyết định phạm vi đã chốt với Chủ dự án
1. **Môi trường hiển thị**: Thiết kế **100% theo Web Production thật** (không đưa thanh `Chế độ mô phỏng /sandbox` vào màn hình chính; chỉ đặt chú thích đối chiếu ở Page `06_States_Errors_RBAC`).
2. **Chế độ màu (Theme)**: Hỗ trợ song song **Light Mode (Hướng 2 mặc định)** và **Dark Mode** (giữ nguyên toàn bộ quyết định Hướng 2 hiện có ở Mục 1–2).
3. **Prototype tương tác (`07_Interactive_Prototype`)**: Nối luồng bấm cho cả **4 nhóm người dùng**: Khách (`360px`), Chủ/Quản lý (`1280px` & `360px` Bottom Sheet), Nhân viên dọn phòng (`360px`) và Quản trị phân quyền RBAC (`OWNER`).
4. **Bàn giao Design Tokens**: Xuất kèm tệp JSON chuẩn hóa tại [tokens.json](./tokens.json) để nhập trực tiếp vào Figma Variables.
5. **Tài liệu dựng Figma chi tiết**: Xem [figma-build-guide.md](./figma-build-guide.md) (phương án (c) — chuẩn bị sẵn sàng toàn bộ thông số frame, component variants và prototype flows trong khi chưa kết nối plugin Figma).

### 3.2. Bảng màu Dark Mode bổ sung (Hướng 2 — `Smart Urban Crisp Dark`)
*Giữ nguyên toàn bộ bảng màu Light Mode tại Mục 1.1; chế độ Dark Mode ánh xạ 1-1 theo cùng tên biến token:*

| Vai trò Token | Light Mode (Mặc định) | Dark Mode (Bổ sung) | Ghi chú tương phản (WCAG 2.1) |
|---|---|---|---|
| `bg.canvas` | `#F4F6F9` | `#0B1120` | Nền tổng thể (`Slate 950`) |
| `bg.surface` | `#FFFFFF` | `#111827` | Nền thẻ phòng, thẻ lượt đặt, modal/sheet |
| `bg.surface.elevated` | `#F8FAFC` | `#1E293B` | Nền khối phụ, hàng bảng xen kẽ |
| `border.subtle` | `#DCE3EC` | `#334155` | Viền thẻ và đường phân cách |
| `bg.timeline_pin` | `#0F172A` | `#020617` | Khối Timeline giờ & Hộp mã PIN 6 ô |
| `text.pin_highlight` | `#5EEAD4` | `#5EEAD4` | Chữ giờ nhận phòng & 6 chữ số mã cửa (`> 13:1`) |
| `brand.primary` | `#0F766E` | `#14B8A6` | Nút chính CTA `48px` & chip gói đang chọn |
| `text.on_primary` | `#FFFFFF` | `#042F2E` | Chữ trên nút chính (`#042F2E` trên `#14B8A6` đạt `> 7.5:1`) |
| `brand.soft_bg` | `#ECFDF5` | `#042F2E` | Nền nhấn tiền cọc 50% & trạng thái `READY` / `PAID` |
| `brand.soft_text` | `#0F766E` | `#5EEAD4` | Chữ nhấn tiền cọc & huy hiệu hợp lệ |
| `status.warning_bg` | `#FEF3C7` | `#451A03` | Nền giữ chỗ `10 phút` & `Chờ thanh toán` |
| `status.warning_text` | `#B45309` | `#FDE68A` | Chữ cảnh báo / đếm ngược (`> 10:1` trên nền tối) |
| `status.danger_bg` | `#FEF2F2` | `#450A0A` | Nền lỗi `Chưa đủ 18 tuổi`, `Không mở được cửa` |
| `status.danger_text` | `#DC2626` | `#FCA5A5` | Chữ/viền hành động thu hồi & báo lỗi |
| `text.primary` | `#0F172A` | `#F8FAFC` | Tiêu đề & nội dung chính (`> 15:1`) |
| `text.secondary` | `#475569` | `#94A3B8` | Nhãn phụ & chú thích `12px` (`> 6:1`) |

### 3.3. Cấu trúc 8 Page Figma & Phạm vi Màn hình
- **`00_Overview & Flow Map`**: Bản đồ luồng 4 vai trò (`GUEST`, `HOUSEKEEPING_STAFF`, `MANAGER`, `OWNER`) + quy ước `360px` / `1280px`.
- **`01_Design_System`**: Figma Variables (`Light` / `Dark` modes), Typography (`Plus Jakarta Sans`, `Inter`, `JetBrains Mono`), Spacing (`4/8px`), Radius, Touch Targets (`44px`/`48px`), SVG Icon set (Lucide/Heroicons, không dùng emoji).
- **`02_Components`**: Thư viện component có variants cho cả Light & Dark Mode.
- **`03_Guest_Mobile_360`** (`G01`–`G10`): Toàn bộ luồng Khách trên `360px` (tìm phòng, chi tiết phòng, đăng nhập giữ ngữ cảnh, chụp/tải ảnh CCCD trong RAM & đồng hồ 10 phút, thanh toán cọc, hộp PIN 6 số theo 4 mốc, nhánh dọn trễ 3 lựa chọn, gia hạn/hủy/công nợ `OVERDUE_DEBT`, danh sách người ở cùng `stay_guests`, quyền riêng tư 12 tháng).
- **`04_Admin_Desktop & Mobile_360`** (`A01`–`A06`): Bảng điều hành Desktop `1280px` & Mobile `360px` (Bottom Sheet), đối soát & công nợ, mã tạm `#LR-018` (`approve`/`view`/`reset`/`revoke`), nhật ký `0` số PIN, cấu hình phòng/giá/nội quy (`settings:manage`), quản trị phân quyền RBAC (`OWNER`).
- **`05_Staff_Mobile_360`** (`S01`–`S02`): Danh sách phòng `CLEANING_PENDING`, hướng dẫn `STAFF_CLEANING_PIN`/chìa cơ và điều kiện kép `15:10` vs `15:15`.
- **`06_States_Errors_RBAC`** (`E01`–`E06`): Skeleton loading, Spinner xử lý thanh toán/CCCD, Empty states có CTA, Focusable Error Summary + inline `role="alert"`, lỗi khóa mất mạng (`SYNC_FAILED` / `REVOKE_PENDING`) và ma trận ẩn/khóa nút RBAC + chú thích `/sandbox` ngoài phạm vi Production.
- **`07_Interactive_Prototype`**: Kết nối luồng bấm hoàn chỉnh cho Khách, Quản lý/Chủ, Dọn phòng và RBAC.
