# Đặc tả Tính năng: Hệ thống Đặt phòng và Tự Check-in Smart Homestay

**Feature Branch**: `001-smart-homestay-booking`  
**Created**: 2026-12-13  
**Status**: Draft  
**Input**: Mô tả người dùng: "Đặc tả dự án Smart Homestay bằng tiếng Việt, tập trung vào luồng nghiệp vụ, ngoại lệ và tiêu chí nghiệm thu cho website xem phòng trống, đặt phòng theo giờ hoặc qua đêm, kiểm tra độ tuổi qua CCCD, thanh toán cọc và phần còn lại, tự check-in bằng mã cửa 6 chữ số, dọn phòng, gia hạn, hủy/đổi lịch, hỗ trợ lấy đồ bỏ quên bằng mã tạm và quản trị vận hành."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Xem phòng công khai, đăng nhập giữ ngữ cảnh, xác minh điều kiện và đặt cọc giữ chỗ (Priority: P1)

Khách chưa đăng nhập truy cập website Smart Homestay để tự do xem danh sách phòng, lịch trống, chọn một trong bốn gói lưu trú (3 giờ, 6 giờ, 12 giờ hoặc qua đêm) và xem ngay giờ nhận phòng, giờ trả phòng cùng chi tiết chi phí (tổng tiền, tiền cọc 50%, số tiền còn lại). Khi bấm `Đặt phòng`, nếu chưa đăng nhập thì hệ thống yêu cầu đăng nhập hoặc tạo tài khoản mới rồi tự động đưa khách trở lại đúng phòng, gói và khung giờ vừa chọn; sau đó khách xác nhận nội quy, thực hiện đọc ngày sinh trên CCCD để chứng minh đủ 18 tuổi trở lên và thanh toán tiền cọc 50% trong thời gian giữ phòng 10 phút để xác nhận lượt đặt mà không bị trùng lịch với khách khác.

**Why this priority**: Đây là luồng tạo doanh thu cốt lõi và là điểm bắt đầu bắt buộc của mọi lượt lưu trú; nếu không thể tra cứu lịch trống chính xác, kiểm tra điều kiện khách và thu cọc chống đặt trùng thì toàn bộ quy trình tự check-in phía sau không thể vận hành.

**Independent Test**: Có thể kiểm thử độc lập toàn trình từ bước khách chọn phòng và gói lưu trú trên giao diện, xác nhận nội quy, chụp/tải ảnh CCCD và đồng ý xử lý, kiểm tra kết quả đủ tuổi/không hợp lệ cho tới bước giữ phòng 10 phút và ghi nhận giao dịch đặt cọc 50%, kiểm chứng lịch phòng được khóa chính xác kèm 15 phút đệm.

**Acceptance Scenarios**:

1. **Given** khách chưa đăng nhập truy cập một phòng được cấu hình đủ giá cho 4 gói (3 giờ, 6 giờ, 12 giờ và qua đêm) và đang trống lịch, **When** khách lần lượt chọn hoặc chuyển đổi giữa gói 3 giờ (bắt đầu lúc 12:00 với giá 400.000đ) và gói qua đêm, **Then** hệ thống cho phép xem công khai và hiển thị tức thì theo giờ Việt Nam: với gói 3 giờ là nhận phòng 12:00, trả phòng 15:00 cùng ngày, tổng tiền 400.000đ, tiền cọc 200.000đ, còn lại 200.000đ; với gói qua đêm là giờ nhận phòng cố định 22:00 ngày đã chọn, giờ trả phòng 11:00 sáng hôm sau kèm đúng mức cọc 50% và phần còn lại.
9. **Given** khách chưa đăng nhập đã chọn phòng `P101`, gói `3 giờ` và khung giờ nhận phòng `12:00`, **When** khách bấm nút `Đặt phòng`, **Then** hệ thống chuyển sang bước yêu cầu Đăng nhập hoặc Đăng ký tài khoản khách hàng; ngay sau khi khách đăng nhập hoặc tạo tài khoản thành công, hệ thống tự động đưa khách trở lại đúng phòng `P101`, gói `3 giờ` và khung giờ `12:00` đã chọn để tiếp tục đặt phòng (nếu khách đã đăng nhập sẵn từ trước thì đi thẳng vào bước đặt phòng mà không cần đăng nhập lại).
2. **Given** khách chọn gói 6 giờ hoặc 12 giờ có giờ nhận phòng vào buổi tối (ví dụ 20:00) hoặc chọn gói qua đêm (22:00 đến 11:00 hôm sau), **When** hệ thống tính lịch trống và giữ lịch cho lượt đặt, **Then** giờ trả phòng được tính chính xác sang ngày hôm sau, đồng thời lịch bận của phòng bao phủ đầy đủ cả phần thời gian lưu trú ở hai ngày cộng thêm đúng 15 phút đệm sau giờ trả phòng.
3. **Given** trang chi tiết phòng hiển thị nội quy chung của homestay, quy định riêng của phòng, chính sách hủy/đổi và nút `Gọi quản lý`, **When** khách chưa đánh dấu xác nhận đã đọc nội quy mà bấm tiếp tục đặt phòng, **Then** hệ thống chặn chuyển sang bước tiếp theo và yêu cầu xác nhận; khi khách xác nhận, hệ thống gắn cố định phiên bản nội quy đó vào lượt đặt để khách và quản lý luôn xem lại được đúng nội dung đã đồng ý ngay cả khi quản lý cập nhật nội quy về sau.
4. **Given** khách đứng tên lượt đặt chụp hoặc tải ảnh CCCD lên và đồng ý xử lý trước bước thanh toán, **When** ngày sinh trên ảnh cho thấy khách vừa tròn 18 tuổi tính đến ngày đặt phòng, **Then** hệ thống ghi nhận trạng thái đã xác minh đủ tuổi kèm thời điểm kiểm tra, không lưu ảnh gốc và cho phép chuyển sang bước thanh toán cọc.
5. **Given** khách chụp hoặc tải ảnh CCCD lên, **When** ảnh bị mờ hoặc không đọc được ngày sinh, **Then** hệ thống giữ trạng thái `Chưa xác minh`, yêu cầu khách chụp/tải lại và không cho sang bước thanh toán; **When** đọc được ngày sinh nhưng khách chưa đủ 18 tuổi tại thời điểm đặt, **Then** hệ thống dừng lượt đặt ngay lập tức và thông báo rõ lý do không đủ điều kiện độ tuổi.
6. **Given** khách đã đủ điều kiện và bắt đầu thanh toán tiền cọc 50%, **When** hệ thống khởi tạo phiên thanh toán, **Then** mức giá áp dụng cho lượt đặt được chốt cố định tại thời điểm này và khung giờ (bao gồm 15 phút đệm) được giữ trong đúng 10 phút; nếu hai khách cùng bấm đặt khung giờ giao nhau của cùng một phòng, chỉ đúng một lượt được giữ/xác nhận và lượt còn lại bị từ chối ngay.
7. **Given** lượt đặt đang trong thời gian giữ phòng 10 phút, **When** lần thanh toán cọc đầu tiên thất bại nhưng vẫn còn thời hạn giữ chỗ, **Then** khách được phép thử thanh toán lại; **When** hết 10 phút mà hệ thống vẫn chưa ghi nhận giao dịch thành công, **Then** hệ thống tự động hủy giữ chỗ và giải phóng khung giờ cho khách khác.
8. **Given** lượt giữ phòng 10 phút đã hết hạn, **When** thông báo tiền cọc thành công mới gửi về muộn sau thời điểm hết hạn, **Then** hệ thống không tự động xác nhận đè vào lịch phòng mà ghi nhận giao dịch ở trạng thái `Cần đối soát` để quản lý xử lý; nếu cùng một giao dịch nhận nhiều thông báo thanh toán lặp lại, hệ thống chỉ ghi nhận đúng một lần duy nhất.

---

### User Story 2 - Nhận mã cửa 6 chữ số sau khi đặt cọc, tự check-in và thanh toán 50% còn lại (Priority: P1)

Sau khi khách đặt cọc 50% để xác nhận lượt đặt và khóa phòng xác nhận đã đồng bộ mã, hệ thống gửi mã check-in 6 chữ số cho khách trước giờ nhận phòng 15 phút (hoặc gửi ngay nếu đặt sát giờ dưới 15 phút) mà không yêu cầu phải trả trước khoản 50% còn lại. Khi đến giờ nhận phòng và phòng đã sẵn sàng, khách mở cửa vào phòng; ngay khi khóa xác nhận mở cửa thành công lần đầu bằng mã của đúng lượt đặt (hoặc quản lý xác nhận check-in thủ công nếu chưa có sự kiện từ khóa), hệ thống ghi nhận check-in thành công, phát sinh duy nhất một yêu cầu thanh toán phần còn lại, hiển thị nút `Thanh toán 50% còn lại` cùng trạng thái `Chờ thanh toán` và gửi thông báo cho khách, trong khi mã cửa vẫn tiếp tục dùng được bình thường đến đúng thời điểm hết hạn của lượt đặt.

**Why this priority**: Đảm bảo trải nghiệm tự nhận phòng không ma sát ngay sau khi đã đặt cọc 50%, gắn thời điểm thu 50% còn lại với sự kiện nhận phòng thực tế tại cửa khóa thông minh mà vẫn duy trì an ninh và quyền sử dụng phòng thông suốt cho khách lưu trú.

**Independent Test**: Có thể kiểm thử độc lập với một lượt đặt chỉ mới thanh toán cọc 50% (chưa trả 50% còn lại) để kiểm chứng khách vẫn nhận mã đúng mốc (trước 15 phút hoặc sát giờ) và mở được cửa đúng giờ khi phòng sẵn sàng; kiểm chứng việc gửi mã, nhập sai mã hoặc mở bằng mã tạm lấy đồ không làm phát sinh check-in; và kiểm chứng chỉ sau lần mở cửa thành công đầu tiên (hoặc xác nhận thủ công của quản lý) mới phát sinh duy nhất 1 yêu cầu thanh toán 50% còn lại, hiển thị trạng thái `Chờ thanh toán` nhưng vẫn cho dùng mã cửa đến 15 phút sau giờ trả phòng.

**Acceptance Scenarios**:

1. **Given** lượt đặt gói 3 giờ (12:00–15:00, tổng 400.000đ) đã được khách thanh toán cọc 50% (200.000đ), **When** hệ thống ghi nhận giao dịch cọc thành công, **Then** lượt đặt được xác nhận, hệ thống tự động tạo mã check-in gồm đúng 6 chữ số chỉ gắn với phòng đó, khác mã của lượt khách liền trước tại cùng phòng, tự đồng bộ với khóa phòng mà không ảnh hưởng mã của khách đang lưu trú hiện tại, và chưa phát sinh yêu cầu thanh toán 50% còn lại khi khách chưa check-in.
2. **Given** lượt đặt (như gói 12:00–15:00 ở Ví dụ A hoặc gói qua đêm 22:00–11:00 ở Ví dụ B) đã nhận cọc 50% và khóa phòng đã xác nhận đồng bộ mã (khách chưa thanh toán 50% còn lại), **When** đồng hồ điểm mốc 15 phút trước giờ nhận phòng (11:45 với Ví dụ A hoặc 21:45 với Ví dụ B), **Then** hệ thống gửi mã check-in 6 chữ số cho khách và cho phép khách xem lại mã trên trang đặt phòng; **When** khách đặt và hoàn tất cọc sát giờ dưới 15 phút trước giờ nhận phòng, **Then** hệ thống gửi mã ngay lập tức ngay khi đã nhận cọc và khóa xác nhận đồng bộ.
3. **Given** khách đã nhận mã check-in (dù chưa thanh toán 50% còn lại), **When** khách dùng mã trước giờ nhận phòng hoặc đến giờ nhận phòng nhưng phòng chưa `Sẵn sàng`, **Then** mã chưa mở được cửa (riêng khi đến giờ nhận mà phòng chưa `Sẵn sàng`, hệ thống thông báo cho cả khách và quản lý đồng thời giữ mã chưa kích hoạt mở cửa); **When** đến giờ nhận phòng và phòng đang `Sẵn sàng`, **Then** mã mở được đúng phòng đã đặt mà không phụ thuộc việc đã trả 50% còn lại hay chưa.
4. **Given** lượt đặt gói 12:00–15:00 đã nhận mã lúc **11:45** (sau khi đặt cọc 50% và khóa đồng bộ), **When** đồng hồ điểm **12:00** và phòng đang `Sẵn sàng`, **Then** mã chuyển sang trạng thái đã kích hoạt (có thể mở cửa) nhưng khi khách chưa mở cửa thì hệ thống vẫn chưa tính là check-in và chưa phát sinh khoản 50% còn lại (việc gửi mã lúc 11:45, nhập sai mã hoặc mở cửa bằng mã tạm lấy đồ bỏ quên cũng không được tính là check-in); **When** đến **12:03** khách bấm đúng mã của lượt đặt và khóa xác nhận mở cửa thành công lần đầu (hoặc quản lý bấm xác nhận check-in thủ công khi chưa có sự kiện từ khóa), **Then** đúng tại mốc **12:03** hệ thống mới ghi nhận check-in thành công.
5. **Given** lượt đặt vừa được ghi nhận check-in thành công, **When** trạng thái check-in được xác lập, **Then** hệ thống hiển thị nút `Thanh toán 50% còn lại`, hiển thị trạng thái `Chờ thanh toán` cho cả khách và quản lý, đồng thời gửi thông báo nhắc thanh toán cho khách; nếu sau đó khách tiếp tục mở cửa ra vào thêm nhiều lần bằng mã cửa, hệ thống vẫn chỉ duy trì duy nhất một yêu cầu thanh toán phần còn lại cho lượt đặt đó.
6. **Given** khách đã check-in nhưng chưa thanh toán 50% còn lại (đang ở trạng thái `Chờ thanh toán`), **When** khách sử dụng mã cửa trong suốt thời gian lưu trú, **Then** mã cửa vẫn mở được phòng bình thường và chỉ tự động hết hiệu lực đúng 15 phút sau giờ trả phòng (15:15 ở Ví dụ A hoặc 11:15 sáng hôm sau ở Ví dụ B); khi khách thanh toán xong 50% còn lại, trạng thái chuyển sang đã thanh toán đủ.
7. **Given** lượt đặt đã xác nhận cọc hoặc khách đang đứng trước cửa phòng trong khung giờ nhận phòng, **When** khóa phòng báo đồng bộ lỗi hoặc khách bấm báo không mở được cửa trên trang đặt phòng, **Then** giao diện khách hiển thị nổi bật nút `Gọi quản lý` (sử dụng đúng số điện thoại hỗ trợ của homestay) và hệ thống gửi cảnh báo tức thì cho quản lý kèm số phòng, mã lượt đặt và trạng thái khóa.

---

### User Story 3 - Trả phòng, điều phối dọn phòng và gia hạn lưu trú (Priority: P2)

Khi khách lưu trú muốn ở thêm giờ, khách có thể yêu cầu gia hạn và thanh toán phí gia hạn nếu lịch phòng kế tiếp còn trống; khi kết thúc lưu trú (khách báo trả phòng hoặc đến giờ trả phòng), phòng tự động chuyển sang trạng thái chờ dọn để nhân viên được phân quyền hoặc quản lý thực hiện dọn dẹp và xác nhận hoàn tất, đảm bảo phòng chỉ mở trạng thái sẵn sàng cho khách tiếp theo khi cả việc dọn phòng đã xong và mã cửa cũ đã hết hiệu lực.

**Why this priority**: Liên kết chặt chẽ giữa vận hành buồng phòng vật lý và an ninh mã khóa số, ngăn ngừa rủi ro khách mới vào phòng chưa dọn hoặc khách cũ vẫn còn mở được cửa khi phòng đã bàn giao, đồng thời tối ưu doanh thu từ nhu cầu ở thêm giờ.

**Independent Test**: Có thể kiểm thử độc lập bằng cách chuyển một lượt đặt đang lưu trú sang trả phòng, đăng nhập vai trò nhân viên dọn phòng để xem lịch và xác nhận dọn xong trước và sau mốc hết hạn mã 15 phút, kiểm tra cảnh báo khi dọn trễ, và thử nghiệm yêu cầu gia hạn trong cả hai trường hợp lịch trống và trùng lịch kế tiếp.

**Acceptance Scenarios**:

1. **Given** khách đang lưu trú tại phòng có giờ trả phòng là 15:00, **When** khách bấm báo trả phòng trên website hoặc thời gian chạm mốc 15:00, **Then** trạng thái phòng tự động chuyển sang `Chờ dọn` và xuất hiện trong lịch dọn phòng của nhân viên được phân quyền cũng như trang quản lý.
2. **Given** lượt đặt 12:00–15:00 có mã cửa hết hiệu lực lúc 15:15 (Ví dụ A), **When** nhân viên xác nhận đã dọn xong lúc 15:10, **Then** phòng vẫn chưa chuyển sang `Sẵn sàng` cho đến đúng 15:15 khi mã cũ hết hiệu lực; **When** nhân viên xác nhận dọn xong muộn hơn lúc 15:25, **Then** phòng chuyển sang `Sẵn sàng` đúng vào lúc 15:25.
3. **Given** phòng đang ở trạng thái `Chờ dọn` và có lượt đặt kế tiếp sắp đến giờ nhận phòng, **When** tiến độ dọn phòng bị trễ chạm hoặc vượt quá giờ nhận phòng của lượt kế tiếp, **Then** hệ thống tự động gửi thông báo cảnh báo cho quản lý và thông báo tình trạng chờ chuẩn bị phòng cho khách sắp nhận phòng.
4. **Given** khách đang lưu trú gửi yêu cầu gia hạn thêm thời gian, **When** hệ thống kiểm tra khoảng thời gian ở thêm cộng với 15 phút đệm mới không trùng với bất kỳ lượt đặt kế tiếp, lượt giữ chỗ, lịch lấy đồ bỏ quên hay lịch bảo trì nào, **Then** hệ thống hiển thị rõ mức phí gia hạn; chỉ sau khi gia hạn được xác nhận và khách thanh toán đủ phí gia hạn, hệ thống mới cập nhật giờ trả phòng mới và kéo dài thời hạn hiệu lực mã cửa thêm tương ứng (giờ trả phòng mới + 15 phút).
5. **Given** khách gửi yêu cầu gia hạn thêm 3 giờ nhưng 15 phút đệm sau giờ trả phòng mới sẽ lấn vào giờ nhận phòng của lượt khách kế tiếp, **When** hệ thống kiểm tra lịch trống, **Then** hệ thống từ chối yêu cầu gia hạn, thông báo rõ phòng đã có lịch kế tiếp và giữ nguyên giờ trả phòng cũng như thời hạn mã cửa hiện tại.

---

### User Story 4 - Hủy, đổi lịch, xử lý khách không đến và quản trị vận hành (Priority: P2)

Chủ homestay hoặc quản lý được phân quyền cấu hình toàn diện danh sách phòng, giá theo 4 gói, nội quy, chính sách hủy/đổi/không đến, số điện thoại hỗ trợ và lịch chặn bảo trì; khách hoặc quản lý thực hiện hủy hoặc đổi lịch/đổi phòng theo chính sách kèm thu hồi/cấp lại mã cửa tự động; quản lý theo dõi tiến độ 6 bước của từng lượt đặt trên một bảng điều khiển thống nhất, xử lý trường hợp khách không đến và tra cứu lịch sử thao tác minh bạch, an toàn.

**Why this priority**: Cung cấp bộ công cụ kiểm soát vận hành hàng ngày, xử lý các thay đổi thực tế (hủy/đổi/bảo trì/không đến) và đảm bảo khả năng đối soát tài chính — an ninh cho chủ cơ sở homestay.

**Independent Test**: Có thể kiểm thử độc lập thông qua giao diện quản lý bằng cách cấu hình phòng/giá/chính sách/số hỗ trợ/lịch bảo trì, thực hiện đổi lịch và hủy lượt đặt để kiểm chứng thu hồi mã cửa cũ và giải phóng lịch, đánh dấu một lượt đặt là khách không đến và kiểm tra nhật ký thao tác che giấu mã cửa.

**Acceptance Scenarios**:

1. **Given** quản lý đã cấu hình chính sách hủy, đổi lịch, giữ cọc/hoàn cọc và công bố trên trang đặt phòng trước bước thanh toán, **When** khách yêu cầu đổi sang khung giờ mới hoặc phòng mới, **Then** hệ thống kiểm tra khung giờ mới (kèm 15 phút đệm) còn trống trước khi xác nhận; ngay khi đổi thành công, hệ thống giải phóng lịch cũ, khóa lịch mới, cập nhật nghĩa vụ thanh toán theo chính sách, thu hồi mã cửa cũ (nếu đã tạo/cấp) và tạo/đồng bộ mã cửa mới tương ứng.
2. **Given** một lượt đặt đã được cấp hoặc tạo mã cửa, **When** khách hoặc quản lý hủy lượt đặt thành công theo chính sách, **Then** hệ thống thu hồi ngay mã cửa của lượt đặt đó trên khóa phòng, cập nhật trạng thái tiền cọc/hoàn tiền theo chính sách và mở lại khung giờ trống trên lịch phòng.
3. **Given** khách đã đặt phòng nhưng quá thời hạn nhận phòng theo chính sách công bố mà không đến nhận phòng và không báo hủy, **When** quản lý đánh dấu lượt đặt là `Khách không đến`, **Then** hệ thống bắt buộc ghi nhận thời điểm đánh dấu, người thực hiện, lý do và phương án xử lý tiền cọc theo chính sách, đồng thời thu hồi mã cửa (nếu có) và giải phóng phần lịch phòng còn lại.
4. **Given** quản lý truy cập trang quản trị homestay, **When** quản lý cập nhật số điện thoại hỗ trợ hoặc tạo khung giờ chặn lịch để bảo trì phòng, **Then** nút `Gọi quản lý` tại trang chi tiết phòng, trang xác nhận đặt phòng và mục hỗ trợ lượt đặt đều sử dụng ngay số điện thoại mới, còn khung giờ bảo trì được chặn không cho khách đặt hoặc gia hạn trùng vào.
5. **Given** danh sách các lượt đặt trên trang quản lý, **When** quản lý xem tổng quan hoặc chi tiết từng lượt đặt, **Then** hệ thống hiển thị rõ ràng trạng thái kiểm tra tuổi, tiền cọc, check-in và thanh toán phần còn lại (`Chờ thanh toán` hoặc `Đã thanh toán đủ`), đồng bộ khóa, gửi mã và dọn phòng để quản lý nhận biết ngay bước nào cần can thiệp (bao gồm nút xác nhận check-in thủ công khi khóa chưa gửi sự kiện mở cửa).
6. **Given** quản lý thực hiện các thao tác quan trọng (đổi lịch, hủy/hoàn tiền, đánh dấu không đến, cấp, xem, đặt lại hoặc thu hồi mã cửa), **When** tra cứu lịch sử thao tác, **Then** mọi sự kiện đều ghi nhận chính xác người thực hiện và thời điểm thực hiện theo giờ Việt Nam, đồng thời tuyệt đối không hiển thị toàn bộ 6 chữ số của mã cửa trong nhật ký.

---

### User Story 5 - Báo bỏ quên đồ và cấp mã tạm 6 chữ số theo khung giờ hẹn (Priority: P3)

Khách sau khi trả phòng phát hiện bỏ quên tài sản có thể gửi yêu cầu hỗ trợ lấy đồ bỏ quên kèm mã lượt đặt, mô tả món đồ và thời gian muốn quay lại; quản lý đối chiếu thông tin khách đứng tên và khi phòng thực sự trống, không vướng lịch đặt hay dọn phòng, hệ thống cho phép cấp mã tạm 6 chữ số chỉ mở đúng phòng trong khung giờ hẹn ngắn hạn (ví dụ 10 phút), hỗ trợ đặt lại mã hoặc thu hồi mã ngay khi khách lấy đồ xong.

**Why this priority**: Giải quyết trọn vẹn tình huống hậu lưu trú phổ biến trong mô hình homestay tự vận hành không có lễ tân trực 24/7, vừa tiện lợi cho khách vừa bảo vệ tuyệt đối an ninh và quyền riêng tư của các lượt khách khác.

**Independent Test**: Có thể kiểm thử độc lập bằng cách gửi yêu cầu `Bỏ quên đồ` cho một lượt đặt đã trả phòng, dùng tài khoản quản lý thử duyệt khi phòng đang bận (bị chặn) và khi phòng trống (Ví dụ C: 16:00–16:10), kiểm tra giữ lịch, xem mã sau đồng bộ, đặt lại mã tạm, bấm `Hoàn tất` thu hồi sớm lúc 16:05 và tự hết hạn lúc 16:10.

**Acceptance Scenarios**:

1. **Given** khách truy cập mục hỗ trợ và chọn `Bỏ quên đồ`, **When** khách nhập mã lượt đặt cũ, mô tả món đồ (ví dụ: bỏ quên sạc điện thoại) và khung thời gian mong muốn quay lại (ví dụ: 16:00–16:10) rồi gửi yêu cầu, **Then** yêu cầu xuất hiện trên danh sách theo dõi của quản lý gắn kèm thông tin lượt đặt cũ và khách đứng tên để quản lý đối chiếu xác minh.
2. **Given** quản lý xem xét duyệt cấp mã tạm cho yêu cầu lấy đồ lúc 16:00–16:10 (Ví dụ C), **When** tại khung giờ đó phòng đang trống và không trùng bất kỳ lượt đặt nào, không trùng giờ dọn phòng, thời gian bàn giao/đệm 15 phút cho khách kế tiếp hay lịch bảo trì, **Then** hệ thống giữ khung giờ 16:00–16:10 trên lịch phòng, tạo mã tạm 6 chữ số chỉ có hiệu lực cho đúng phòng đó trong khoảng 16:00–16:10 (mã của lượt đặt cũ vẫn giữ trạng thái hết hiệu lực), và chỉ cho phép quản lý được phân quyền xem mã tạm sau khi khóa phòng xác nhận đã đồng bộ thành công.
3. **Given** mã tạm cho khung giờ 16:00–16:10 đã được cấp và đồng bộ (Ví dụ C), **When** khách lấy đồ xong lúc 16:05 và quản lý bấm `Hoàn tất`, **Then** hệ thống thu hồi mã tạm ngay lập tức trên khóa và giải phóng phần thời gian giữ còn lại (16:05–16:10) sau khi xác nhận mã đã bị thu hồi; **When** quản lý chưa bấm `Hoàn tất`, **Then** mã tạm tự động hết hiệu lực đúng vào lúc 16:10.
4. **Given** yêu cầu lấy đồ bỏ quên đang còn trong thời hạn hiệu lực và quản lý cần đổi mã mới, **When** quản lý bấm `Đặt lại mã`, **Then** hệ thống vô hiệu hóa mã tạm cũ ngay lập tức, tạo và đồng bộ mã tạm 6 chữ số mới với khóa, chỉ hiển thị mã mới khi khóa xác nhận đồng bộ thành công, và giữ nguyên không làm ảnh hưởng đến mã cửa của bất kỳ lượt đặt nào khác.
5. **Given** khách yêu cầu lấy đồ vào khung giờ phòng đang có khách lưu trú, đang chờ dọn/bàn giao, trùng lượt đặt khác hoặc khóa phòng không đồng bộ được, **When** quản lý thao tác xử lý yêu cầu, **Then** hệ thống chặn không cho cấp mã tạm cho khung giờ đó để quản lý chủ động hẹn khung giờ trống khác hoặc trực tiếp hỗ trợ khách lấy đồ.

---

### User Story 6 - Chính sách hủy cọc, Công nợ 50% sau trả phòng & Bảo vệ dữ liệu cá nhân (Priority: P2)

Hệ thống áp dụng chính sách hoàn/giữ tiền cọc minh bạch theo các mốc thời gian từ lúc khách yêu cầu hủy đến giờ nhận phòng dự kiến (`>= 24 giờ` hoàn `100%` tiền cọc; `12 giờ` đến `< 24 giờ` hoàn `50%` tiền cọc; `< 12 giờ` hoặc `NO_SHOW` giữ `100%` tiền cọc và không tự động thu thêm 50% còn lại), lưu phiên bản chính sách tại thời điểm đặt cọc, theo dõi khoản nợ 50% sau trả phòng (`OVERDUE_DEBT`), thu hồi mã ngay khi trả phòng sớm và bảo đảm vòng đời dữ liệu cá nhân 12 tháng theo Luật số `91/2025/QH15`.

**Independent Test**: Kiểm thử độc lập các mốc biên hủy cọc đúng `24h`, đúng `12h`, `< 12h` và `NO_SHOW`; kiểm tra trả sớm thu hồi mã ngay, nhắc nợ `+2h`/`+24h`, khóa `debt_blocked` và tất toán nợ để mở khóa; kiểm tra ẩn danh hóa dữ liệu cá nhân sau 12 tháng.

**Acceptance Scenarios**:

1. **Given** khách hủy sau khi đã đặt cọc 50%, tính từ thời điểm yêu cầu hủy đến giờ nhận phòng dự kiến theo giờ Việt Nam (`UTC+7`), **When** khoảng cách thời gian đúng `24 giờ` trở lên (`>= 24h`), **Then** hệ thống hoàn `100%` tiền cọc đã thu; **When** từ đúng `12 giờ` đến dưới `24 giờ` (`12h <= t < 24h`), **Then** hoàn `50%` tiền cọc đã thu; **When** dưới `12 giờ` (`< 12h`) hoặc `NO_SHOW`, **Then** không hoàn tiền cọc (`0%`) và tuyệt đối không tự động thu thêm 50% còn lại.
2. **Given** chính sách hoàn hủy được cập nhật sau khi khách đã đặt cọc, **When** xử lý hủy cho lượt đặt cũ, **Then** hệ thống áp dụng đúng phiên bản chính sách đã lưu tại thời điểm khách đặt cọc.
3. **Given** khách đã check-in còn nợ 50% và bấm báo trả phòng sớm lúc `14:00` (trước hạn `15:00`), **When** hệ thống xử lý trả sớm, **Then** mã check-in của khách bị thu hồi ngay (`REVOKED`) để nhân viên vào dọn bằng `STAFF_CLEANING_PIN`; lượt đặt chuyển `OVERDUE_DEBT`, khóa quyền đặt mới (`debt_blocked = TRUE`), gửi nhắc nợ tại `0h`, `+2h`, `+24h` và tự động gỡ `debt_blocked` ngay sau khi khách tất toán xong khoản nợ.
4. **Given** hồ sơ lượt đặt chứa dữ liệu cá nhân đã qua 12 tháng kể từ ngày trả phòng (hoặc khách thực hiện quyền xem/sửa/xóa/rút đồng ý theo Luật `91/2025/QH15`), **When** tác vụ định kỳ hoặc yêu cầu hợp lệ chạy, **Then** hệ thống ẩn danh hóa thông tin định danh cá nhân (trừ phần chứng từ kế toán pháp luật bắt buộc lưu không chứa số CCCD thô).

---

### Edge Cases

- **Khách vừa tròn 18 tuổi đúng ngày đặt phòng**: Hệ thống tính tuổi chính xác theo ngày, tháng, năm sinh trên CCCD so với ngày hiện tại theo giờ Việt Nam; nếu ngày sinh cộng 18 năm bằng hoặc nhỏ hơn ngày đặt phòng thì khách được xác nhận hợp lệ để sang bước thanh toán.
- **Hai khách bấm thanh toán cọc cùng thời điểm cho khung giờ giao nhau**: Hệ thống xử lý giữ chỗ nguyên tử nên chỉ đúng một khách nhận được phiên giữ phòng 10 phút; khách còn lại nhận thông báo khung giờ vừa có người giữ chỗ và được gợi ý chọn khung giờ hoặc phòng khác.
- **Tiền cọc chuyển khoản thành công sau khi đã hết 10 phút giữ phòng**: Khung giờ đã được giải phóng (và có thể đã được khách khác đặt), do đó hệ thống tuyệt đối không tự kích hoạt lại lượt đặt cũ mà đánh dấu giao dịch là `Cần đối soát` và thông báo trên bảng quản lý để quản lý hoàn tiền hoặc hỗ trợ đổi lịch cho khách.
- **Nhận thông báo thanh toán thành công lặp lại nhiều lần cho cùng một giao dịch**: Hệ thống đối chiếu mã định danh giao dịch để chỉ ghi nhận thanh toán đúng một lần duy nhất, không cộng dồn số tiền đã trả và không phát sinh trùng mã cửa hay thông báo lặp.
- **Gói theo giờ hoặc qua đêm kéo dài qua mốc 00:00 sang ngày hôm sau**: Lịch trống của cả ngày bắt đầu và ngày kết thúc (bao gồm 15 phút đệm sau giờ trả phòng) đều được tính bận chính xác, ngăn khách khác đặt trùng vào phần thời gian tràn sang ngày hôm sau.
- **Quản lý thay đổi bảng giá hoặc cập nhật nội quy khi khách đang giữ phòng hoặc đã đặt phòng**: Lượt đặt đã bắt đầu thanh toán cọc giữ nguyên mức giá đã chốt tại thời điểm bắt đầu thanh toán cọc và giữ nguyên phiên bản nội quy mà khách đã xác nhận trước đó.
- **Dọn phòng xong sớm hơn mốc hết hạn mã cửa 15 phút sau giờ trả phòng**: Dù nhân viên xác nhận đã dọn xong lúc 15:05 (với lượt trả phòng 15:00), phòng vẫn chờ đến khi mã của khách cũ hết hiệu lực lúc 15:15 (hoặc được xác nhận thu hồi xong) mới chuyển sang `Sẵn sàng`.
- **Khóa cửa thông minh mất kết nối hoặc đồng bộ thất bại sát giờ nhận phòng / khi thu hồi mã tạm**: Hệ thống không gửi mã chưa đồng bộ cho khách, hiển thị nút `Gọi quản lý` cho khách, cảnh báo ngay cho quản lý kèm trạng thái khóa; với trường hợp hủy/hoàn tất sớm yêu cầu lấy đồ bỏ quên, hệ thống giữ khóa khung giờ trên lịch phòng cho tới khi xác nhận mã tạm đã thực sự bị thu hồi hoặc hết hạn để đảm bảo an toàn.
- **Khách mở cửa ra vào nhiều lần hoặc khóa chưa gửi kịp sự kiện mở cửa lần đầu**: Chỉ lần mở cửa thành công đầu tiên bằng đúng mã của lượt đặt (hoặc thao tác xác nhận check-in thủ công của quản lý) mới kích hoạt trạng thái đã check-in và tạo đúng một yêu cầu thanh toán 50% còn lại; các lần mở cửa tiếp theo, thao tác nhập sai mã, việc gửi mã hay mở cửa bằng mã tạm lấy đồ không làm tạo lặp yêu cầu thanh toán hay ghi nhận nhầm check-in.
- **Khách đã check-in nhưng chưa thanh toán 50% còn lại**: Giao diện khách và quản lý cùng hiển thị trạng thái `Chờ thanh toán`, nhưng mã cửa của lượt đặt vẫn duy trì hiệu lực mở cửa bình thường cho đến đúng mốc hết hạn 15 phút sau giờ trả phòng.
- **Nhân viên dọn phòng truy cập hệ thống**: Nhân viên chỉ nhìn thấy lịch dọn phòng được phân công và thao tác xác nhận đã dọn xong, hoàn toàn không xem được mã cửa, dữ liệu xác minh CCCD hay thông tin doanh thu/thanh toán.

## Requirements *(mandatory)*

### Functional Requirements

#### Tài khoản, Đăng nhập và Phân quyền

- **FR-001**: Hệ thống **PHẢI** quản lý tài khoản và phân quyền chặt chẽ cho bốn nhóm người dùng: **Khách hàng** (xem phòng/giá/lịch trống công khai; sau khi đăng nhập được đặt phòng, thanh toán, nhận/xem mã cửa, gia hạn, hủy/đổi lịch và gửi yêu cầu hỗ trợ cho chính lượt đặt thuộc tài khoản của mình), **Chủ homestay** (toàn quyền cấu hình cơ sở và phân quyền nhân sự), **Quản lý được phân quyền** (quản trị phòng, giá, lịch đặt, chặn lịch bảo trì, thanh toán/đối soát, tình trạng phòng, nội quy, chính sách, số hỗ trợ, yêu cầu lấy đồ bỏ quên, mã tạm theo quyền chi tiết và lịch sử thao tác), và **Nhân viên dọn phòng** (chỉ xem lịch dọn phòng và xác nhận đã dọn xong).
- **FR-045**: Hệ thống **PHẢI** cung cấp chức năng **Đăng ký tài khoản** cho khách hàng, cùng chức năng **Đăng nhập** và **Đăng xuất** cho cả khách hàng, chủ homestay, quản lý và nhân viên dọn phòng; mọi thao tác đặt phòng của khách và mọi thao tác nghiệp vụ của chủ homestay, quản lý, nhân viên dọn phòng đều **PHẢI** yêu cầu đã đăng nhập và có quyền hạn phù hợp.
- **FR-046**: Khách chưa đăng nhập **PHẢI** được xem danh sách phòng, chi tiết phòng, bảng giá 4 gói, nội quy và kiểm tra lịch trống; khi khách chưa đăng nhập bấm `Đặt phòng`, hệ thống **PHẢI** yêu cầu đăng nhập hoặc tạo tài khoản mới, lưu giữ lựa chọn hiện tại và ngay sau khi xác thực thành công **PHẢI** đưa khách trở lại đúng phòng, gói lưu trú và khung giờ đã chọn để tiếp tục đặt phòng.

#### Quản lý Phòng, Gói Lưu trú, Tính Giá và Lịch Trống

- **FR-002**: Hệ thống **PHẢI** cho phép cấu hình mức giá riêng biệt bằng đồng Việt Nam (VNĐ) cho từng phòng theo đúng 4 gói lưu trú: gói **3 giờ**, gói **6 giờ**, gói **12 giờ** và gói **qua đêm**, cùng biểu phí gia hạn của phòng.
- **FR-003**: Với các gói 3 giờ, 6 giờ và 12 giờ, hệ thống **PHẢI** cho phép khách chọn ngày và giờ nhận phòng, sau đó tự động tính chính xác giờ trả phòng theo thời lượng gói, kể cả khi thời gian lưu trú kéo dài sang ngày hôm sau.
- **FR-004**: Với gói qua đêm, hệ thống **PHẢI** cho phép khách chọn ngày nhận phòng và tự động ấn định giờ nhận phòng là **22:00** ngày đã chọn, giờ trả phòng là **11:00** sáng ngày hôm sau.
- **FR-005**: Ngay khi khách chọn hoặc thay đổi phòng hay gói lưu trú, hệ thống **PHẢI** hiển thị tức thì giờ nhận phòng, giờ trả phòng, tổng tiền phòng, số tiền cọc **50%** và số tiền còn lại **50%**.
- **FR-006**: Hệ thống **PHẢI** chốt và lưu cố định mức giá áp dụng cho lượt đặt tại thời điểm khách bắt đầu thanh toán tiền cọc; mọi thay đổi bảng giá sau thời điểm đó không làm thay đổi chi phí của lượt đặt.
- **FR-007**: Hệ thống **PHẢI** tính toán và kiểm tra lịch phòng trống theo cả ngày và giờ trên cùng múi giờ Việt Nam (UTC+7), luôn cộng thêm **15 phút đệm** ngay sau giờ trả phòng của mỗi lượt đặt, đồng thời xét đầy đủ các lượt đang giữ chỗ 10 phút, lượt đã xác nhận, khung giờ lấy đồ bỏ quên đã duyệt và khung giờ chặn bảo trì.

#### Nội quy Homestay và Xác nhận Phiên bản

- **FR-008**: Hệ thống **PHẢI** cho phép quản lý tạo và cập nhật nội quy chung của toàn homestay cũng như bổ sung quy định riêng cho từng phòng (bao gồm giờ nhận/trả phòng, số khách tối đa, tiếng ồn, hút thuốc, thú cưng, sử dụng thiết bị, xử lý hư hỏng và hướng dẫn liên hệ khi bỏ quên đồ).
- **FR-009**: Hệ thống **PHẢI** hiển thị đầy đủ nội quy áp dụng trên trang chi tiết phòng và bắt buộc khách đánh dấu xác nhận đã đọc nội quy trước khi cho phép bắt đầu thanh toán tiền cọc.
- **FR-010**: Hệ thống **PHẢI** lưu trữ bất biến phiên bản nội quy mà khách đã xác nhận gắn với từng lượt đặt để cả khách và quản lý có thể tra cứu lại đúng nội dung đó bất kỳ lúc nào, bất kể nội quy gốc có được chỉnh sửa về sau.

#### Kiểm tra Độ tuổi qua CCCD và Quyền Riêng tư

- **FR-011**: Hệ thống **PHẢI** cho khách đứng tên lượt đặt chụp bằng camera hoặc tải ảnh mặt trước CCCD lên, sau khi đồng ý xử lý ảnh, để đọc ngày sinh và kiểm tra tuổi; chỉ khách từ **đủ 18 tuổi trở lên** mới được chuyển sang bước thanh toán. Ảnh chỉ được xử lý trong RAM của ứng dụng và không lưu thành tệp.
- **FR-012**: Nếu ảnh CCCD bị mờ hoặc không trích xuất được ngày sinh, hệ thống **PHẢI** thông báo yêu cầu khách chụp/tải lại và giữ trạng thái `Chưa xác minh`; nếu ngày sinh hợp lệ nhưng khách chưa đủ 18 tuổi, hệ thống **PHẢI** dừng ngay lượt đặt và thông báo không đủ điều kiện lưu trú.
- **FR-013**: Hệ thống **PHẢI** không lưu ảnh CCCD hoặc ngày sinh trích xuất. Sau khi khách đồng ý riêng việc lưu số CCCD và xác minh đủ 18 tuổi, số CCCD đọc được **PHẢI** được mã hóa AES-256-GCM bằng khóa riêng, gắn với lượt đặt và xóa ciphertext sau 12 tháng kể từ trả phòng. Số CCCD rõ không được ghi vào log/audit hoặc trả qua API; dữ liệu xác minh chỉ được truy cập theo quyền tối thiểu.

#### Giữ Phòng, Đặt Cọc và Thanh toán

- **FR-014**: Khi khách đã thỏa điều kiện nội quy và độ tuổi và bắt đầu thanh toán tiền cọc 50%, hệ thống **PHẢI** thực hiện giữ khung giờ phòng trong đúng **10 phút** bằng cơ chế chống xung đột để đảm bảo nếu có nhiều khách đặt trùng khung giờ của cùng một phòng thì chỉ duy nhất một lượt được giữ và xác nhận.
- **FR-015**: Khách đặt cọc **50% tổng tiền phòng** để xác nhận lượt đặt; hệ thống **PHẢI** chỉ chuyển lượt đặt sang trạng thái đã xác nhận khi ghi nhận giao dịch thanh toán cọc thành công, và nếu giao dịch thất bại khi thời hạn giữ phòng 10 phút vẫn còn thì khách **PHẢI** được phép thử thanh toán lại.
- **FR-016**: Nếu hết 10 phút giữ phòng mà chưa ghi nhận thanh toán cọc thành công, hệ thống **PHẢI** tự động hủy hiệu lực giữ chỗ và giải phóng ngay khung giờ phòng.
- **FR-017**: Nếu tiền thanh toán báo về thành công sau khi lượt giữ phòng 10 phút đã hết hạn và phòng đã cấp cho khách khác (hoặc khách trả sau hạn giữ chỗ), hệ thống **PHẢI** đánh dấu giao dịch ở trạng thái `Cần đối soát` để quản lý xử lý thay vì tự động xác nhận đè lên lịch phòng.
- **FR-018**: Hệ thống **PHẢI** đảm bảo tính duy nhất của mỗi giao dịch thanh toán: mỗi giao dịch chỉ được ghi nhận đúng một lần duy nhất ngay cả khi nhận thông báo kết quả thanh toán lặp lại nhiều lần.
- **FR-019**: Sau khi lượt đặt được ghi nhận check-in thành công, hệ thống **PHẢI** hiển thị nút `Thanh toán 50% còn lại` trên trang đặt phòng, gửi thông báo cho khách và hiển thị trạng thái `Chờ thanh toán` cho cả khách lẫn quản lý cho đến khi khoản 50% còn lại được thanh toán xong; hệ thống **PHẢI** chỉ tạo duy nhất một yêu cầu thanh toán phần còn lại cho mỗi lượt đặt kể cả khi khách mở cửa nhiều lần, đồng thời luôn hiển thị rõ số tiền đã trả, số tiền còn lại và trạng thái thanh toán.

#### Cấp Mã Cửa 6 Chữ số và Tự Check-in

- **FR-020**: Ngay sau khi xác nhận tiền cọc 50%, hệ thống **PHẢI** tự động sinh mã check-in gồm **đúng 6 chữ số** dành riêng cho lượt đặt, chỉ mở được đúng phòng đã đặt, bắt buộc khác với mã của lượt khách liền trước tại phòng đó và không làm mất hiệu lực mã của khách hiện đang lưu trú trong phòng.
- **FR-021**: Hệ thống **PHẢI** tự động đồng bộ mã check-in với khóa thông minh của phòng và ghi nhận trạng thái xác nhận đồng bộ từ khóa.
- **FR-022**: Hệ thống **PHẢI** gửi mã check-in 6 chữ số cho khách vào mốc **15 phút trước giờ nhận phòng** nếu đã nhận cọc 50% và khóa phòng đã xác nhận đồng bộ thành công; nếu khách đặt sát giờ dưới 15 phút trước giờ nhận phòng, hệ thống **PHẢI** gửi mã ngay lập tức khi đủ hai điều kiện này và cho phép khách xem lại mã trên trang đặt phòng (khoản 50% còn lại không phải là điều kiện để gửi mã).
- **FR-023**: Hệ thống **PHẢI** đảm bảo mã check-in chỉ mở đúng phòng tính từ **giờ nhận phòng** VÀ khi phòng đã ở trạng thái **Sẵn sàng** (khoản 50% còn lại không phải là điều kiện để kích hoạt mã); nếu đến giờ nhận phòng mà phòng chưa `Sẵn sàng`, hệ thống **PHẢI** giữ mã ở trạng thái chưa kích hoạt mở cửa và gửi thông báo ngay cho cả khách lẫn quản lý.
- **FR-024**: Mã check-in **PHẢI** vẫn dùng được bình thường cho đến thời điểm hết hạn của lượt đặt ngay cả khi khách đã check-in nhưng chưa thanh toán 50% còn lại (đang ở trạng thái `Chờ thanh toán`), và **PHẢI** tự động hết hiệu lực mở cửa vào đúng mốc **15 phút sau giờ trả phòng** — **TRỪ TRƯỜNG HỢP** khách chủ động bấm báo trả phòng sớm (khi đó mã **PHẢI** bị thu hồi ngay lập tức `REVOKED` để đảm bảo an toàn cho nhân viên vào dọn phòng).
- **FR-025**: Khi khóa phòng đồng bộ lỗi hoặc khách báo không mở được cửa, hệ thống **PHẢI** hiển thị ngay nút `Gọi quản lý` cho khách và đồng thời gửi cảnh báo cho quản lý kèm số phòng, mã lượt đặt và trạng thái khóa hiện tại.
- **FR-044**: Hệ thống **PHẢI** ghi nhận lượt đặt đã check-in thành công khi khóa phòng xác nhận mở cửa thành công lần đầu bằng mã check-in của đúng lượt đặt đó, đồng thời cho phép quản lý được phân quyền xác nhận check-in thủ công nếu chưa nhận được sự kiện xác nhận từ khóa; việc hệ thống gửi mã, khách nhập sai mã hoặc mở cửa bằng mã tạm lấy đồ bỏ quên **TUYỆT ĐỐI KHÔNG** được tính là check-in.

#### Trả Phòng, Dọn Phòng và Gia hạn

- **FR-026**: Khi khách bấm báo trả phòng sớm hoặc khi thời gian chạm mốc giờ trả phòng của lượt đặt, hệ thống **PHẢI** tự động chuyển trạng thái phòng sang `Chờ dọn` (`CLEANING_PENDING`) và hiển thị trong danh sách công việc của nhân viên dọn phòng và quản lý; riêng trường hợp khách báo trả phòng sớm, hệ thống **PHẢI** gửi lệnh thu hồi ngay mã check-in của khách (`REVOKED`) để khách cũ không thể quay lại phòng trong lúc nhân viên đang dọn.
- **FR-027**: Hệ thống **PHẢI** chỉ chuyển trạng thái phòng sang `Sẵn sàng` khi đồng thời thỏa cả hai điều kiện: (1) mã cửa của lượt khách trước đã hết hiệu lực hoặc đã xác nhận thu hồi (`EXPIRED`/`REVOKED`), và (2) quản lý hoặc nhân viên được phân quyền đã xác nhận dọn phòng xong. Nhân viên dọn phòng vào phòng bằng **mã dọn phòng riêng của nhân viên (`STAFF_CLEANING_PIN`)** (chỉ mở khi phòng `CLEANING_PENDING`) hoặc chìa khóa cơ dự phòng có ký nhận, tuyệt đối không xem hoặc dùng mã của khách.
- **FR-028**: Nếu việc dọn phòng hoàn tất trễ gây ảnh hưởng đến giờ nhận phòng của lượt đặt kế tiếp, hệ thống **PHẢI** tự động thông báo cho cả quản lý và khách của lượt đặt kế tiếp, kèm phương án xử lý cho khách: (a) **bù thời gian lưu trú tương ứng** (dời giờ trả nếu không đụng lượt sau + 15 phút đệm), (b) **đổi sang phòng trống tương đương**, hoặc (c) **giảm/hoàn 100% tiền cọc** nếu khách chọn hủy do lỗi homestay.
- **FR-029**: Khi khách gửi yêu cầu gia hạn lưu trú, hệ thống **PHẢI** kiểm tra toàn bộ khoảng thời gian ở thêm cộng với **15 phút đệm mới** không bị trùng với lượt đặt kế tiếp, lượt đang giữ chỗ, lịch lấy đồ bỏ quên hoặc lịch bảo trì, sau đó hiển thị rõ phí gia hạn; hệ thống **PHẢI** chỉ cập nhật giờ trả phòng mới và gia hạn hiệu lực mã cửa sau khi yêu cầu gia hạn được xác nhận và phí gia hạn đã được thanh toán thành công.

#### Hủy, Đổi Lịch và Khách Không Đến

- **FR-030**: Hệ thống **PHẢI** cho phép quản lý cấu hình chính sách hủy phòng, đổi lịch, điều kiện giữ cọc hoặc hoàn cọc và hiển thị rõ chính sách này cho khách trước khi thanh toán.
- **FR-031**: Khi thực hiện đổi lịch hoặc đổi phòng, hệ thống **PHẢI** kiểm tra lịch mới (kèm 15 phút đệm) còn trống trước khi xác nhận; ngay sau khi hủy hoặc đổi lịch/đổi phòng thành công, hệ thống **PHẢI** cập nhật đồng bộ lịch phòng, nghĩa vụ/trạng thái thanh toán, thu hồi mã cửa cũ (nếu đã tạo/cấp) và tạo/đồng bộ mã cửa mới khi cần.
- **FR-032**: Hệ thống **PHẢI** cho phép quản lý đánh dấu lượt đặt là `Khách không đến` theo đúng chính sách đã công bố, bắt buộc ghi nhận thời điểm thực hiện, người thực hiện, lý do và cách xử lý tiền cọc, đồng thời thu hồi mã cửa liên quan và giải phóng lịch phòng.

#### Hỗ trợ Khách và Cấp Mã Tạm Lấy Đồ Bỏ Quên

- **FR-033**: Hệ thống **PHẢI** cho phép quản lý được phân quyền cập nhật số điện thoại hỗ trợ của homestay và hiển thị số điện thoại này kèm nút `Gọi quản lý` tại trang chi tiết phòng, trang xác nhận đặt phòng và mục hỗ trợ của từng lượt đặt.
- **FR-034**: Tại mục hỗ trợ, hệ thống **PHẢI** cung cấp lựa chọn `Bỏ quên đồ` cho phép khách gửi yêu cầu kèm mã lượt đặt, mô tả món đồ bỏ quên và khung thời gian mong muốn quay lại lấy đồ.
- **FR-035**: Trước khi cấp mã tạm, hệ thống **PHẢI** hỗ trợ quản lý đối chiếu yêu cầu với lượt đặt cũ để xác nhận đúng khách đứng tên và **CHỈ** cho phép duyệt cấp mã tạm khi phòng đang trống và khung giờ hẹn lấy đồ không trùng với bất kỳ lượt đặt nào, giờ dọn phòng, thời gian bàn giao/đệm 15 phút cho khách kế tiếp hoặc khung giờ chặn bảo trì.
- **FR-036**: Khi quản lý duyệt yêu cầu lấy đồ bỏ quên, hệ thống **PHẢI** khóa khung giờ lấy đồ trên lịch phòng và sinh một mã tạm gồm **đúng 6 chữ số** chỉ có hiệu lực cho đúng phòng đó, đúng yêu cầu đó và đúng trong khung giờ đã hẹn, trong khi vẫn giữ nguyên trạng thái đã hết hiệu lực đối với mã check-in của lượt đặt cũ.
- **FR-037**: Hệ thống **PHẢI** chỉ cho phép quản lý được phân quyền xem mã tạm sau khi khóa phòng xác nhận đã đồng bộ thành công để quản lý cung cấp cho khách.
- **FR-038**: Mã tạm **PHẢI** bị thu hồi ngay lập tức khi quản lý bấm `Hoàn tất` sau khi khách lấy đồ xong, hoặc tự động hết hiệu lực ngay khi kết thúc khung giờ hẹn.
- **FR-039**: Khi quản lý bấm `Đặt lại mã` trong lúc yêu cầu lấy đồ còn hiệu lực, hệ thống **PHẢI** vô hiệu hóa ngay mã tạm cũ, sinh và đồng bộ mã tạm 6 chữ số mới với khóa, chỉ hiển thị mã mới sau khi khóa xác nhận đồng bộ, và tuyệt đối không làm thay đổi mã cửa của bất kỳ lượt đặt nào khác.
- **FR-040**: Khi quản lý hủy yêu cầu lấy đồ hoặc bấm `Hoàn tất` kết thúc sớm trước giờ hẹn, hệ thống **PHẢI** chỉ giải phóng phần thời gian giữ còn lại trên lịch phòng sau khi đã nhận xác nhận mã tạm bị thu hồi thành công trên khóa; nếu phòng đang có khách hoặc khóa không đồng bộ được, hệ thống không cấp mã tạm để quản lý hẹn giờ khác hoặc hỗ trợ trực tiếp.

#### Quản trị Vận hành và Nhật ký Thao tác

- **FR-041**: Trang quản lý **PHẢI** cho phép quản lý được phân quyền xem và cập nhật danh sách phòng, giá theo 4 gói, lịch đặt phòng, nội quy chung/riêng, chính sách hủy/đổi, số điện thoại hỗ trợ và các khung giờ chặn lịch để bảo trì phòng.
- **FR-042**: Trên danh sách và chi tiết lượt đặt dành cho quản lý, hệ thống **PHẢI** hiển thị tách bạch các trạng thái vận hành gồm: trạng thái kiểm tra tuổi, tiền cọc, check-in & thanh toán phần còn lại (`Chờ thanh toán` / `Thanh toán đủ`), đồng bộ khóa, gửi mã và dọn phòng.
- **FR-043**: Hệ thống **PHẢI** ghi nhật ký thao tác bất biến gồm người thực hiện, thời điểm thực hiện (giờ Việt Nam) và mã yêu cầu/lượt đặt đối với mọi thao tác quan trọng: thay đổi cấu hình giá/chính sách, chặn lịch bảo trì, xác nhận check-in thủ công, đổi lịch, hủy/hoàn tiền, đánh dấu khách không đến, đối soát thanh toán, cấp, xem, đặt lại hoặc thu hồi mã cửa (cả mã check-in và mã tạm), và **TUYỆT ĐỐI KHÔNG** hiển thị chữ số mã cửa trong nhật ký.

#### Công nợ 50% sau Trả phòng, Chính sách Hủy cọc & Bảo vệ Dữ liệu Cá nhân (Luật 91/2025/QH15)

- **FR-047 (Lưu trữ mật khẩu an toàn)**: Mật khẩu tài khoản trong cơ sở dữ liệu **TUYỆT ĐỐI KHÔNG** được lưu ở dạng văn bản thuần; hash mới **PHẢI** dùng `Argon2id` với cấu hình tối thiểu `m=19456 KiB, t=2, p=1`, salt ngẫu nhiên riêng từng tài khoản và đối chiếu an toàn khi đăng nhập. Mật khẩu mới dài `12–100` ký tự, không chứa khoảng trắng. Hash `bcrypt` đã tồn tại vẫn được xác minh để giữ quyền truy cập tài khoản cũ và tự nâng cấp sang `Argon2id` sau lần đăng nhập hợp lệ, không buộc khách đổi mật khẩu.
- **FR-048 (Thu thập danh sách người ở & Tạm hoãn gửi thông báo lưu trú)**: Khách đứng tên **PHẢI** khai báo danh sách người ở cùng (`stay_guests`: họ tên, giới tính, ngày sinh, quốc tịch, `CCCD`/`PASSPORT`, tổng số người `<= max_guests`) để quản lý lưu trú tại phòng; tính năng kết nối/gửi thông báo lưu trú lên cổng cơ quan Công an được **tạm hoãn** ngoài phạm vi bản v1 theo quyết định của chủ dự án.
- **FR-049 (Quy tắc Hủy, Không đến & Hoàn tiền cụ thể)**: Chính sách hoàn/giữ cọc của homestay **PHẢI** áp dụng theo thời gian từ lúc khách yêu cầu hủy đến giờ nhận phòng dự kiến (giờ Việt Nam `UTC+7`), tính trên **số tiền cọc đã thu** và lưu cố định phiên bản chính sách tại thời điểm khách đặt cọc: (1) Từ **24 giờ trở lên** (`>= 24h`, bao gồm đúng `24h`) → hoàn **100%** tiền cọc; (2) Từ **12 giờ đến dưới 24 giờ** (`12h <= t < 24h`, bao gồm đúng `12h`) → hoàn **50%** tiền cọc; (3) **Dưới 12 giờ** (`< 12h`) hoặc **`NO_SHOW`** → không hoàn tiền cọc (**0%**), đồng thời **không tự động thu thêm 50% còn lại** đối với `NO_SHOW`; (4) Chủ/Homestay hủy do sự cố → hoàn **100%** tiền đã trả hoặc đổi phòng tương đương; (5) Khách trả sớm sau check-in → không hoàn tiền gói và vẫn thanh toán đủ 50% còn lại.
- **FR-050 (Theo dõi và Xử lý Khoản 50% Còn nợ sau Trả phòng)**: Nếu lượt đặt đã kết thúc lưu trú (`COMPLETED`) nhưng khoản 50% còn lại vẫn chưa được thanh toán, hệ thống **PHẢI** chuyển trạng thái thu tiền sang `Quá hạn / Còn nợ` (`OVERDUE_DEBT`), tự động gửi thông báo nhắc thanh toán (tại lúc trả phòng, +2 giờ, +24 giờ), tạm khóa quyền tạo lượt đặt mới của tài khoản khách (`debt_blocked`) cho đến khi tất toán công nợ và hiển thị trong danh sách công nợ cho Quản lý xử lý/đối soát.
- **FR-051 (Bảo vệ dữ liệu cá nhân theo Luật số 91/2025/QH15 — Chính sách lưu trữ 12 tháng của homestay)**: Trước khi khách chụp/tải ảnh CCCD hoặc nhập danh sách người ở cùng, hệ thống **PHẢI** hiển thị thông báo xử lý dữ liệu cá nhân và thu nhận sự đồng ý rõ ràng; ảnh CCCD chỉ xử lý thuần trên RAM máy chủ ứng dụng (`0` lưu ổ đĩa, `0` log). Theo **chính sách lưu trữ đã được chủ homestay phê duyệt** (phù hợp mục đích quản lý lưu trú và đối chiếu vận hành theo Luật `91/2025/QH15`), dữ liệu cá nhân gắn với lượt đặt trên `bookings` và `stay_guests` được lưu **12 tháng** kể từ ngày trả phòng rồi tự động ẩn danh hóa (`anonymized_at`); khách có quyền xem, sửa, rút lại đồng ý hoặc yêu cầu xóa/hạn chế xử lý dữ liệu (trừ chứng từ kế toán không chứa ảnh/số CCCD thô mà pháp luật bắt buộc lưu).

### Key Entities *(include if feature involves data)*

- **Homestay (Cơ sở lưu trú)**: Đại diện cho cơ sở homestay đang vận hành; chứa tên cơ sở, số điện thoại hỗ trợ khách, nội quy chung hiện hành và chính sách hủy/đổi/không đến hiện hành.
- **Phòng & Biểu giá Gói (Room & Package Pricing)**: Đại diện cho từng phòng vật lý có gắn khóa cửa thông minh; bao gồm thông tin mô tả phòng, số khách tối đa, quy định riêng của phòng, trạng thái vận hành hiện tại (`Sẵn sàng`, `Đang có khách`, `Chờ dọn`, `Đang bảo trì`), bảng giá riêng cho 4 gói (`3 giờ`, `6 giờ`, `12 giờ`, `Qua đêm`) và biểu phí gia hạn.
- **Phiên bản Nội quy & Chính sách (Rule & Policy Snapshot)**: Bản chụp bất biến của nội quy (chung + riêng của phòng) và chính sách hủy/đổi tại thời điểm khách xác nhận đặt phòng, gắn trực tiếp với từng lượt đặt để phục vụ tra cứu và đối chiếu về sau.
- **Tài khoản Người dùng (User Account)**: Đại diện cho tài khoản xác thực của Khách hàng (`GUEST`), Chủ homestay (`OWNER`), Quản lý (`MANAGER`) và Nhân viên dọn phòng (`HOUSEKEEPING_STAFF`); lưu thông tin định danh đăng nhập, hash mật khẩu `Argon2id` có salt riêng (hash `bcrypt` cũ được nâng cấp khi đăng nhập), họ tên, số điện thoại, vai trò, danh sách quyền chi tiết, cờ khóa đặt mới do còn nợ quá hạn (`debt_blocked`) và trạng thái hoạt động.
- **Lượt Đặt phòng (Booking)**: Hồ sơ lưu trú gắn với tài khoản Khách hàng đã đặt; gồm mã lượt đặt, thông tin liên hệ khách đứng tên, phòng được chọn, loại gói, giờ nhận phòng, giờ trả phòng, thời gian đệm 15 phút, mức giá đã chốt (tổng tiền, tiền cọc 50%, số tiền đã trả, số tiền còn lại), mốc hết hạn giữ phòng 10 phút, phiên bản nội quy đã xác nhận, thời điểm và nguồn xác nhận check-in (từ khóa mở cửa lần đầu hoặc xác nhận thủ công của quản lý), cùng chuỗi trạng thái vận hành thành phần (kiểm tra tuổi, tiền cọc, thanh toán phần còn lại `Chờ thanh toán`/`Thanh toán đủ`, đồng bộ khóa, gửi mã, dọn phòng).
- **Hồ sơ Kiểm tra Độ tuổi (Age Verification Record)**: Lưu trạng thái xác minh CCCD (`Chưa xác minh`, `Đủ điều kiện`, `Không đủ tuổi`), kết quả đủ 18 tuổi hay không và thời điểm kiểm tra gắn với lượt đặt; mặc định không chứa tệp ảnh CCCD.
- **Giao dịch Thanh toán (Payment Transaction)**: Ghi nhận từng lần thanh toán tiền cọc, thanh toán 50% còn lại, phí gia hạn hoặc hoàn tiền; gồm mã giao dịch duy nhất (chống ghi nhận lặp), số tiền, loại thanh toán, thời điểm ghi nhận và trạng thái (`Thành công`, `Thất bại`, `Cần đối soát`, `Đã hoàn tiền`).
- **Mã Cửa Thông minh (Smart Lock Access Code)**: Đại diện cho mã PIN đúng 6 chữ số gắn với một phòng cụ thể, phân loại thành `Mã check-in lượt đặt` hoặc `Mã tạm lấy đồ bỏ quên`; lưu trạng thái đồng bộ với khóa (`Đang chờ đồng bộ`, `Đã đồng bộ`, `Lỗi đồng bộ`, `Đã thu hồi`, `Đã hết hạn`), khung thời gian hiệu lực mở cửa và thời điểm gửi/hiển thị cho khách hoặc quản lý.
- **Yêu cầu Gia hạn (Extension Request)**: Yêu cầu ở thêm thời gian của một lượt đặt đang hiệu lực; gồm giờ trả phòng mới dự kiến (kèm 15 phút đệm mới), phí gia hạn tương ứng và trạng thái thanh toán/xác nhận.
- **Yêu cầu Lấy đồ Bỏ quên (Lost Item Request)**: Hồ sơ hỗ trợ hậu lưu trú; liên kết tới lượt đặt cũ, thông tin khách đứng tên, mô tả món đồ, khung giờ hẹn lấy đồ, trạng thái duyệt của quản lý và mã tạm hiện hành (nếu được cấp).
- **Khung giờ Chặn lịch Bảo trì (Maintenance Block)**: Khoảng thời gian do quản lý thiết lập trên một phòng cụ thể để bảo trì/sửa chữa, ngăn mọi lượt đặt mới, đổi lịch, gia hạn hoặc cấp mã tạm trùng vào khoảng này.
- **Nhật ký Thao tác (Audit Log)**: Bản ghi truy vết an ninh và vận hành; lưu người thực hiện, vai trò, thời điểm theo giờ Việt Nam, loại thao tác, đối tượng tác động (lượt đặt, phòng, giao dịch, yêu cầu lấy đồ), lý do/ghi chú và định danh mã cửa đã được che giấu.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Khách đủ điều kiện (đủ 18 tuổi, có sẵn CCCD và phương thức thanh toán) có thể hoàn tất toàn bộ quy trình từ chọn phòng, chọn gói, xác nhận nội quy, chụp/tải ảnh CCCD và đồng ý xử lý đến đặt cọc giữ phòng thành công trong vòng dưới **3 phút** trên thiết bị di động.
- **SC-002**: Đạt tỷ lệ **0%** trường hợp đặt trùng phòng (double-booking) hoặc cấp mã tạm trùng khung giờ có khách/dọn phòng trong mọi kịch bản kiểm thử đồng thời (nhiều khách cùng đặt một khung giờ hoặc đặt vắt qua mốc 00:00 và 15 phút đệm).
- **SC-003**: **100%** lượt đặt đủ điều kiện (đã nhận cọc 50% và khóa xác nhận đồng bộ, không phụ thuộc việc đã trả 50% còn lại hay chưa) được hệ thống gửi mã cửa 6 chữ số đúng mốc 15 phút trước giờ nhận phòng, hoặc trong vòng **dưới 30 giây** kể từ lúc hoàn tất hai điều kiện trên đối với các lượt đặt sát giờ dưới 15 phút.
- **SC-004**: **100%** mã cửa check-in chỉ có thể mở đúng phòng đã đặt từ giờ nhận phòng (khi phòng đã `Sẵn sàng`) và tiếp tục dùng được đến đúng **15 phút sau giờ trả phòng** (kể cả khi đang ở trạng thái `Chờ thanh toán` phần 50% còn lại); chỉ lần mở cửa thành công đầu tiên bằng mã của đúng lượt đặt (hoặc xác nhận thủ công của quản lý) mới phát sinh đúng **1 yêu cầu thanh toán phần còn lại** duy nhất, và **100%** mã tạm lấy đồ bỏ quên không còn mở được cửa ngay sau khi hết khung giờ hẹn hoặc ngay sau khi quản lý bấm `Hoàn tất` / `Đặt lại mã`.
- **SC-005**: **100%** thông báo kết quả thanh toán gửi lặp lại được xử lý đúng một lần duy nhất (không nhân đôi số dư thanh toán), và **100%** khoản tiền cọc về muộn sau mốc giữ phòng 10 phút được gắn nhãn `Cần đối soát` cho quản lý mà không làm sai lệch lịch phòng.
- **SC-006**: **0%** hình ảnh CCCD gốc được lưu lại trên hệ thống theo cấu hình mặc định sau bước kiểm tra tuổi, và **0%** bản ghi trong nhật ký thao tác làm lộ đầy đủ 6 chữ số của bất kỳ mã cửa nào.
- **SC-007**: Trong vòng **30 giây** kể từ khi phát sinh sự cố đồng bộ khóa hoặc phòng dọn trễ ảnh hưởng đến giờ nhận phòng kế tiếp, quản lý và khách liên quan nhận được cảnh báo kèm phương án liên hệ trực tiếp qua nút `Gọi quản lý` hoặc chọn bù giờ / đổi phòng / hoàn cọc.
- **SC-008**: **100%** lượt hủy cọc áp dụng đúng mốc `>= 24h` (hoàn `100%`), `12h <= t < 24h` (hoàn `50%`), `< 12h` và `NO_SHOW` (hoàn `0%`, không tự động thu thêm 50% còn lại) theo đúng phiên bản chính sách đã lưu tại thời điểm đặt cọc.
- **SC-009**: **100%** trường hợp khách báo trả phòng sớm được thu hồi mã check-in ngay lập tức (`REVOKED`); **100%** lượt trả phòng còn nợ 50% được gắn `OVERDUE_DEBT`, khóa đặt mới (`debt_blocked`) và tự động mở khóa ngay sau khi tất toán; **100%** dữ liệu cá nhân gắn lượt đặt quá 12 tháng được tự động ẩn danh hóa.

## Assumptions

- Mỗi phòng trong homestay đều được trang bị khóa cửa thông minh có kết nối mạng, hỗ trợ nạp từ xa nhiều mã PIN 6 chữ số độc lập theo khung thời gian, thu hồi mã tức thời và trả về xác nhận trạng thái đồng bộ cho hệ thống.
- Khách sử dụng camera của thiết bị hoặc chọn ảnh CCCD đã chụp để gửi xác minh tuổi tại thời điểm đặt phòng.
- Tài khoản khách hàng được tạo trực tiếp qua chức năng Đăng ký trên website; tài khoản nội bộ (Chủ homestay, Quản lý, Nhân viên dọn phòng) do Chủ homestay khởi tạo và phân quyền để đảm bảo an ninh vận hành. Khách chỉ có thể truy cập mã cửa 6 chữ số và thao tác trên các lượt đặt thuộc đúng tài khoản đã đăng nhập của mình.
- Biểu phí gia hạn lưu trú và các mốc thời gian hoàn/giữ cọc trong chính sách hủy, đổi lịch và khách không đến do chủ homestay/quản lý chủ động cấu hình trên trang quản lý để phù hợp với quy định vận hành thực tế của cơ sở.
- Kênh gửi thông báo cho khách và quản lý (hiển thị trực tiếp trên trang đặt phòng/trang quản lý kết hợp kênh nhắn tin/thông báo của cơ sở) sẽ được lựa chọn chi tiết ở bước lập kế hoạch kỹ thuật mà không làm thay đổi quy tắc nghiệp vụ trong đặc tả này.
