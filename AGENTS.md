# Hướng dẫn dành cho AI Agent (AGENTS.md)

Tệp này quy định các nguyên tắc làm việc bắt buộc cho mọi tác nhân AI (AI Agents) khi tham gia phân tích, lập kế hoạch, viết mã, kiểm thử và biên soạn tài liệu trong dự án **Smart Homestay**.

## 1. Quy tắc Ngôn ngữ Tiếng Việt (BẮT BUỘC)

- **Luôn trả lời bằng tiếng Việt**: Mọi câu trả lời, trao đổi, hỏi đáp làm rõ yêu cầu, thông báo tiến độ và báo cáo kết quả cho người dùng **PHẢI** được viết hoàn toàn bằng tiếng Việt rõ ràng, tự nhiên và chuyên nghiệp.
- **Luôn giải thích bằng tiếng Việt**: Mọi lời giải thích về luồng nghiệp vụ, quyết định thiết kế kiến trúc, phân tích lỗi, đánh đổi kỹ thuật và hướng dẫn sử dụng/vận hành **PHẢI** trình bày bằng tiếng Việt dễ hiểu.
- **Luôn viết tài liệu dự án bằng tiếng Việt**: Toàn bộ tài liệu trong kho lưu trữ — bao gồm Hiến chương (`.specify/memory/constitution.md`), đặc tả tính năng (`spec.md`), kế hoạch kỹ thuật (`plan.md`), tài liệu nghiên cứu (`research.md`), mô hình dữ liệu (`data-model.md`), hướng dẫn chạy nhanh (`quickstart.md`), danh sách tác vụ (`tasks.md`), danh sách kiểm tra (`checklists/*.md`), `README.md` và tệp mẫu `.env.example` — **PHẢI** được biên soạn bằng tiếng Việt nhất quán.
- **Quy ước trong mã nguồn**:
  - Định danh kỹ thuật trong mã nguồn (tên biến, hàm, lớp, mô-đun, bảng cơ sở dữ liệu, đường dẫn API) **NÊN** đặt bằng tiếng Anh chuẩn hóa.
  - Toàn bộ nội dung hiển thị trên giao diện người dùng, thông báo lỗi cho người dùng cuối và các chú thích giải thích quy tắc nghiệp vụ phức tạp trong mã nguồn **PHẢI** viết bằng tiếng Việt.

## 2. Tuân thủ Hiến chương và Quy trình Spec-Driven

- Trước khi lập kế hoạch kỹ thuật hoặc triển khai mã nguồn, AI Agent **PHẢI** đọc và đối chiếu nghiêm ngặt với Hiến chương dự án tại `.specify/memory/constitution.md`.
- Tuân thủ đầy đủ các nguyên tắc cốt lõi của **Smart Homestay**:
  1. **Toàn vẹn lịch phòng & thanh toán**: Thực thi nguyên tử chống đặt trùng phòng (tính cả giữ chỗ 10 phút và thời gian đệm 15 phút sau giờ trả phòng theo giờ Việt Nam UTC+7), chốt giá và phiên bản nội quy khi bắt đầu đặt cọc, xử lý thanh toán lũy đẳng (idempotent) và đánh dấu đối soát khi tiền về muộn.
  2. **Bảo mật mã cửa & quyền riêng tư CCCD**: Mặc định không lưu ảnh CCCD gốc sau khi kiểm tra đủ 18 tuổi; quản lý chặt vòng đời mã cửa 6 chữ số (mã check-in và mã tạm lấy đồ bỏ quên); tuyệt đối không ghi đầy đủ 6 chữ số mã cửa vào nhật ký thao tác (audit log).
  3. **Trải nghiệm minh bạch & ưu tiên di động**: Hiển thị rõ ràng chi phí, giờ nhận/trả phòng, nội quy, chính sách hoàn hủy và nút `Gọi quản lý`.
  4. **Đơn giản & kiểm thử tự động (YAGNI)**: Chỉ cài đặt đúng phạm vi đã đặc tả trong `specs/` và viết đầy đủ kiểm thử tự động cho các luồng nghiệp vụ và trường hợp biên trọng yếu.
