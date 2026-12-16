<!--
Sync Impact Report
- Version change: 1.0.0 → 1.1.0
- Modified principles:
  - I. Giao tiếp và Tài liệu Tiếng Việt Toàn diện (BẮT BUỘC) → bổ sung liên kết bắt buộc với quy tắc thường trực trong AGENTS.md
  - II. Tính Toàn vẹn Dữ liệu Đặt phòng và Lịch Trống (BẮT BUỘC) → II. Tính Toàn vẹn Lịch Phòng, Định Giá và Thanh Toán (BẮT BUỘC) (mở rộng bao phủ gói theo giờ/qua đêm, giữ phòng 10 phút, đệm 15 phút, bản chụp phiên bản nội quy và tính lũy đẳng giao dịch)
  - III. Bảo mật và Quyền Riêng tư Thông tin Khách Lưu trú → III. Bảo mật Mã Cửa Thông minh và Quyền Riêng tư Khách Lưu trú (BẮT BUỘC) (bổ sung quy tắc không lưu ảnh CCCD mặc định, vòng đời an toàn của mã cửa 6 chữ số và che giấu mã cửa trong nhật ký thao tác)
  - IV. Trải nghiệm Minh bạch và Ưu tiên Thiết bị Di động → bổ sung yêu cầu kênh liên hệ hỗ trợ trực tiếp (Gọi quản lý) khi có sự cố khóa/vận hành
  - V. Kiến trúc Mô-đun Đơn giản và Kiểm thử Tự động (YAGNI) → cập nhật danh mục luồng trọng yếu cần kiểm thử tự động sát với nghiệp vụ Smart Homestay
- Added sections: None
- Removed sections: None
- Templates requiring updates:
  - ✅ .specify/templates/spec-template.md (đọc hiến chương động khi chạy lệnh, không sửa tệp mẫu gốc)
  - ✅ .specify/templates/plan-template.md (đọc mục Constitution Check động khi chạy lệnh)
  - ✅ .specify/templates/tasks-template.md (tương thích hoàn toàn)
  - ✅ AGENTS.md (đã khởi tạo tại thư mục gốc dự án với quy tắc giao tiếp và viết tài liệu bằng tiếng Việt)
- Follow-up TODOs: None
-->

# Smart Homestay Constitution

## Core Principles

### I. Giao tiếp và Tài liệu Tiếng Việt Toàn diện (BẮT BUỘC)

- Mọi câu trả lời, lời giải thích kỹ thuật, báo cáo đánh giá và toàn bộ tài liệu dự án — bao gồm đặc tả tính năng (`spec.md`), kế hoạch triển khai (`plan.md`), nghiên cứu kỹ thuật (`research.md`), mô hình dữ liệu (`data-model.md`), danh sách tác vụ (`tasks.md`), danh sách kiểm tra (`checklists/*.md`), tài liệu kiến trúc và hướng dẫn vận hành — **PHẢI** được viết bằng tiếng Việt rõ ràng, chính xác và nhất quán; quy tắc này đồng thời được thiết lập bắt buộc trong tệp `AGENTS.md` ở thư mục gốc dự án.
- Định danh trong mã nguồn (tên biến, hàm, lớp, bảng cơ sở dữ liệu, đường dẫn giao tiếp) **NÊN** dùng tiếng Anh chuẩn hóa để tương thích với hệ sinh thái công nghệ, nhưng chú thích giải thích quy tắc nghiệp vụ phức tạp và toàn bộ nội dung hiển thị cho người dùng cuối **PHẢI** sử dụng tiếng Việt tự nhiên.
- **Lý do**: Đảm bảo sự thống nhất tuyệt đối giữa chủ vận hành homestay, nhân viên, lập trình viên và các tác nhân AI, loại bỏ hoàn toàn rào cản ngôn ngữ khi trao đổi, rà soát và nghiệm thu nghiệp vụ.

### II. Tính Toàn vẹn Lịch Phòng, Định Giá và Thanh Toán (BẮT BUỘC)

- Mọi thao tác giữ phòng (10 phút), xác nhận lượt đặt (theo giờ hoặc qua đêm), gia hạn lưu trú, đổi lịch, hủy phòng, chặn lịch bảo trì và giữ khung giờ lấy đồ bỏ quên **PHẢI** thực thi trong giao dịch nguyên tử (atomic transaction) kèm cơ chế khóa hoặc kiểm tra xung đột thời gian thực — tính đầy đủ cả thời gian lưu trú vắt qua ngày và 15 phút đệm sau giờ trả phòng — để **TUYỆT ĐỐI KHÔNG** xảy ra tình trạng đặt trùng phòng (double-booking).
- Toàn bộ quy tắc tính giá (giá gói 3 giờ, 6 giờ, 12 giờ, qua đêm, tiền cọc 50%, phần thanh toán còn lại, phí gia hạn và chính sách hoàn/giữ cọc) **PHẢI** được tính toán và xác thực tập trung ở phía máy chủ, lưu lại bất biến mức giá đã chốt và phiên bản nội quy khách đã xác nhận tại thời điểm bắt đầu thanh toán tiền cọc.
- Xử lý giao dịch thanh toán **PHẢI** đảm bảo tính lũy đẳng (idempotent — mỗi giao dịch chỉ ghi nhận đúng một lần dù nhận thông báo lặp lại) và chuyển sang trạng thái `Cần đối soát` khi tiền về muộn sau thời hạn giữ phòng thay vì tự động ghi đè lên lịch phòng.
- **Lý do**: Lịch phòng trống theo từng khung giờ và tính chính xác của dòng tiền là nền tảng sống còn của mô hình homestay tự vận hành; sai lệch dữ liệu gây xung đột nhận phòng trực tiếp và thiệt hại tài chính.

### III. Bảo mật Mã Cửa Thông minh và Quyền Riêng tư Khách Lưu trú (BẮT BUỘC)

- Quy trình kiểm tra độ tuổi (đủ 18 tuổi trở lên) qua CCCD **PHẢI** tuân thủ nguyên tắc tối thiểu hóa dữ liệu cá nhân: theo mặc định chỉ lưu kết quả xác minh và thời điểm kiểm tra, **TUYỆT ĐỐI KHÔNG** lưu trữ hình ảnh CCCD gốc của khách.
- Mã cửa thông minh 6 chữ số (bao gồm mã check-in lượt đặt và mã tạm lấy đồ bỏ quên) **PHẢI** chỉ gắn với đúng phòng và đúng khung giờ hiệu lực, chỉ mở được cửa từ giờ nhận phòng khi phòng ở trạng thái `Sẵn sàng` (sau khi đã dọn xong và mã cũ hết hiệu lực), tự động thu hồi/hết hạn đúng mốc quy định và **TUYỆT ĐỐI KHÔNG** hiển thị đầy đủ 6 chữ số dưới dạng rõ trong nhật ký thao tác (audit log).
- Hệ thống **PHẢI** áp dụng phân quyền tối thiểu theo vai trò (Khách, Nhân viên dọn phòng, Chủ homestay/Quản lý được phân quyền); mã nguồn và tệp cấu hình trong kho lưu trữ **TUYỆT ĐỐI KHÔNG** chứa khóa bí mật, mật khẩu, token cổng thanh toán hay khóa kết nối thiết bị khóa cửa thông minh.
- **Lý do**: Bảo vệ an toàn thể chất, tài sản trong phòng lưu trú và quyền riêng tư hợp pháp của khách hàng trước mọi rủi ro lộ lọt giấy tờ tùy thân hoặc truy cập trái phép vào phòng.

### IV. Trải nghiệm Minh bạch và Ưu tiên Thiết bị Di động

- Giao diện xem phòng, chọn gói lưu trú, kiểm tra lịch trống, thanh toán và nhận mã tự check-in **PHẢI** thiết kế ưu tiên thiết bị di động (mobile-first), hiển thị minh bạch giờ nhận phòng, giờ trả phòng, tổng tiền, tiền cọc 50%, số tiền còn lại, nội quy và chính sách hủy/đổi trước khi khách thanh toán, đồng thời luôn hiển thị phương thức liên hệ hỗ trợ trực tiếp (`Gọi quản lý`) ở các điểm chạm trọng yếu và khi xảy ra sự cố khóa.
- Mọi thao tác bất đồng bộ (quét CCCD, giữ chỗ thanh toán, đồng bộ mã khóa) hoặc biểu mẫu nhập liệu **PHẢI** cung cấp trạng thái đang xử lý rõ ràng và thông báo lỗi bằng tiếng Việt dễ hiểu kèm hướng dẫn khắc phục cụ thể.
- **Lý do**: Khách đặt homestay theo giờ hoặc tự check-in chủ yếu thao tác nhanh trên điện thoại ngay trước thời điểm lưu trú; thông tin minh bạch và lối thoát hỗ trợ tức thì giúp tối đa hóa tỷ lệ đặt phòng thành công và xử lý êm thấm sự cố tại cửa phòng.

### V. Kiến trúc Mô-đun Đơn giản và Kiểm thử Tự động (YAGNI)

- Kiến trúc hệ thống **PHẢI** phân tách rạch ròi giữa tầng giao diện, tầng điều phối, tầng nghiệp vụ cốt lõi (quản lý phòng & gói giá, lịch trống & thời gian đệm, kiểm tra điều kiện lưu trú, đặt phòng & thanh toán, quản lý vòng đời mã khóa thông minh, điều phối dọn phòng) và tầng lưu trữ/tích hợp thiết bị ngoài.
- Các luồng nghiệp vụ trọng yếu — gồm chống đặt trùng đồng thời, tính lịch qua ngày kèm 15 phút đệm, kiểm tra tuổi tròn 18, xử lý thanh toán lặp/tiền về muộn, điều kiện kép chuyển phòng sang `Sẵn sàng`, vòng đời cấp/đặt lại/thu hồi mã cửa và phân quyền — **PHẢI** có bài kiểm thử tự động bao phủ cả luồng chuẩn lẫn trường hợp biên trước khi hợp nhất mã nguồn.
- Giải pháp kỹ thuật **PHẢI** tuân thủ nguyên tắc đơn giản hóa (YAGNI), chỉ xây dựng đúng nhu cầu đã được đặc tả; việc bổ sung thư viện lớn hoặc lớp trừu tượng phức tạp **PHẢI** được giải trình lý do rõ ràng trong kế hoạch kỹ thuật (`plan.md`).
- **Lý do**: Giữ cho hệ thống gọn nhẹ, tin cậy, dễ kiểm chứng các quy tắc thời gian/khóa cửa phức tạp và dễ bảo trì lâu dài mà không tích tụ nợ kỹ thuật sớm.

## Ràng buộc Nghiệp vụ & Tiêu chuẩn Kỹ thuật

- **Chuẩn Thời gian & Tiền tệ**: Toàn bộ mốc nhận phòng, trả phòng, giữ chỗ 10 phút, gửi mã trước 15 phút, đệm hết hạn mã 15 phút và khung giờ mã tạm **PHẢI** xử lý nhất quán theo múi giờ Việt Nam (`Asia/Ho_Chi_Minh` / UTC+7, lưu trữ chuẩn ISO 8601). Mọi phép tính tiền tệ (VNĐ) **PHẢI** sử dụng kiểu số nguyên (đơn vị đồng) hoặc kiểu thập phân chính xác cao (`Decimal`), **TUYỆT ĐỐI KHÔNG** dùng số thực dấu phẩy động (`float`/`double`).
- **Truy vết Vận hành An toàn (Audit Trail)**: Mọi thao tác quan trọng (thay đổi giá/chính sách, chặn lịch bảo trì, đổi lịch, hủy/hoàn tiền, đánh dấu khách không đến, đối soát thanh toán, cấp, xem, đặt lại hoặc thu hồi mã cửa) **PHẢI** ghi lại người thực hiện, thời điểm và lý do, đồng thời che giấu mã cửa 6 chữ số và dữ liệu nhạy cảm trong nhật ký.
- **Quản lý Cấu hình**: Toàn bộ thông tin kết nối cơ sở dữ liệu, cổng thanh toán, dịch vụ đồng bộ khóa cửa thông minh và kênh thông báo **PHẢI** truyền qua biến môi trường, đi kèm tệp mẫu `.env.example` mô tả rõ ràng bằng tiếng Việt.

## Quy trình Phát triển & Cổng Chất lượng

- **Phát triển Dẫn dắt bởi Đặc tả (Spec-Driven Workflow)**: Mọi tính năng mới hoặc thay đổi quy tắc nghiệp vụ **PHẢI** tuân thủ trình tự chuẩn: đặc tả yêu cầu (`/speckit-specify`) → làm rõ nếu cần (`/speckit-clarify`) → lập kế hoạch kỹ thuật kèm bước đối chiếu Hiến chương (`/speckit-plan`) → phân rã tác vụ (`/speckit-tasks`) → triển khai và kiểm chứng (`/speckit-implement`).
- **Cổng Chất lượng Bắt buộc (Quality Gates)**: Trước khi đánh dấu hoàn thành tính năng hoặc hợp nhất nhánh mã nguồn, bản thay đổi **PHẢI** vượt qua kiểm tra tĩnh (lint/typecheck), vượt qua toàn bộ bộ kiểm thử tự động hiện hành và không có vi phạm Hiến chương nào chưa được giải trình trong mục `Complexity Tracking` của `plan.md`.
- **Nghiệm thu Nghiệp vụ**: Mọi thay đổi tác động đến luồng đặt phòng, giá tiền, mã khóa cửa, dọn phòng hoặc dữ liệu khách hàng **PHẢI** được đối chiếu nghiệm thu với từng kịch bản chấp nhận (Acceptance Scenarios) đã định nghĩa trong `spec.md`.

## Governance

- Hiến chương này là quy chuẩn quản trị cao nhất của dự án Smart Homestay và có hiệu lực ưu tiên trên mọi quy ước ngầm định khác; mọi đặc tả, kế hoạch kỹ thuật và đợt đánh giá mã nguồn **PHẢI** kiểm tra tính tuân thủ với các nguyên tắc tại đây, kết hợp sử dụng `AGENTS.md` làm tài liệu chỉ dẫn thường trực cho các tác nhân AI làm việc trong dự án.
- **Quy trình Sửa đổi**: Mọi đề xuất bổ sung, thay đổi hoặc bãi bỏ nguyên tắc trong Hiến chương **PHẢI** được thực hiện thông qua cập nhật tệp `.specify/memory/constitution.md`, nêu rõ lý do thay đổi, đánh giá tác động tới các đặc tả/kế hoạch hiện hành và kèm theo phương án chuyển đổi nếu có thay đổi bất tương thích.
- **Chính sách Phiên bản (Semantic Versioning)**:
  - `MAJOR`: Xóa bỏ hoặc định nghĩa lại nguyên tắc cốt lõi/quy tắc quản trị theo hướng không tương thích ngược.
  - `MINOR`: Bổ sung nguyên tắc mới, mục quản trị mới hoặc mở rộng đáng kể phạm vi quy tắc bắt buộc.
  - `PATCH`: Hiệu đính câu chữ, làm rõ diễn đạt, sửa lỗi chính tả mà không làm thay đổi bản chất quy tắc.
- **Rà soát Tuân thủ**: Bước `Constitution Check` trong mọi tệp `plan.md` và bước phân tích chéo `/speckit-analyze` đóng vai trò cổng kiểm soát tuân thủ bắt buộc cho từng tính năng.

**Version**: 1.1.0 | **Ratified**: 2026-12-13 | **Last Amended**: 2026-12-13
