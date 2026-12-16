# Smart Homestay

Ứng dụng quản lý đặt phòng homestay theo giờ và qua đêm. Mã nguồn dịch vụ sử dụng FastAPI; thư mục `site/` chứa bản giao diện tĩnh dành cho GitHub Pages.

## Trang xem trước

Sau khi GitHub Actions triển khai thành công, mở [Smart Homestay trên GitHub Pages](https://thungan216.github.io/SmartHomestay/).

Trang này là bản mô phỏng giao diện theo thiết kế đã duyệt. Người xem có thể thử chọn ngày, gói lưu trú và giờ nhận phòng. Trang không kết nối cơ sở dữ liệu, không tạo lượt đặt, không đăng nhập và không nhận thanh toán. Không nhập dữ liệu cá nhân vào bản xem trước.

## Cấu trúc thư mục

```text
SmartHomestay/
├── .github/
│   └── workflows/
│       └── pages.yml                 # Tự động đưa site/ lên GitHub Pages
├── .specify/                         # Cấu hình quy trình Spec Kit
├── app/                              # Ứng dụng FastAPI và giao diện máy chủ
├── docs/                             # Tài liệu và báo cáo dự án
├── site/                             # Trang xem trước tĩnh, được GitHub Pages xuất bản
│   ├── assets/
│   │   ├── css/styles.css            # Kiểu dáng giao diện
│   │   ├── js/app.js                 # Tương tác chọn lịch mẫu
│   │   └── images/                   # Ảnh phòng và biểu tượng từ thiết kế Figma
│   └── index.html                    # Điểm vào của trang công khai
├── specs/                            # Đặc tả, kế hoạch và tác vụ
├── tests/                            # Kiểm thử tự động
├── .env.example                      # Mẫu biến môi trường, không chứa bí mật
├── alembic.ini                       # Cấu hình migration cơ sở dữ liệu
├── pyproject.toml                    # Cấu hình công cụ Python
└── requirements.txt                  # Thư viện Python
```

## Xem trang tĩnh trên máy

Mở PowerShell tại thư mục dự án rồi chạy:

```powershell
python -m http.server 8000 --directory site
```

Truy cập `http://127.0.0.1:8000`. Dừng máy chủ bằng `Ctrl+C`.

## Chạy ứng dụng FastAPI

GitHub Pages chỉ phục vụ các tệp tĩnh trong `site/`. Để thử hệ thống FastAPI, hãy làm theo hướng dẫn trong `specs/001-smart-homestay-booking/quickstart.md`. Ứng dụng đầy đủ cần máy chủ Python và cơ sở dữ liệu riêng.
