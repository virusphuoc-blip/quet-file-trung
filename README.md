# VHP Duplicate File Scanner

Ứng dụng Windows 64-bit tìm các tệp có nội dung trùng khớp trên ổ cứng. Giao diện tiếng Việt, xử lý tại máy. Có thể chạy trực tiếp `dist\VHP-Duplicate-File-Scanner.exe` mà không cần cài Python.

## Quét và dọn tệp

1. Chọn ổ đĩa hoặc thư mục. Mặc định ứng dụng xét tất cả loại tệp từ 1 MiB (1.048.576 byte). Đặt mức tối thiểu bằng 0 để xét cả tệp rỗng.
2. Chọn bộ lọc, nhập các đuôi tùy chọn cách nhau bằng dấu phẩy hoặc khoảng trắng, hoặc thêm thư mục loại trừ. Bấm **Quét tệp trùng**. Có thể tạm dừng và tiếp tục.
3. Đọc bảng kết quả theo số nhóm. Mỗi hàng hiển thị tên, đường dẫn, số byte và ngày sửa theo giờ địa phương. Ảnh được tải hình xem trước theo các hàng đang hiển thị nếu Qt đọc được định dạng. Tab **Tệp bỏ qua** ghi đường dẫn và lỗi truy cập hoặc xác minh.
4. Đánh dấu từng bản muốn chuyển vào Thùng rác. Ban đầu không có tệp nào được chọn. Mỗi nhóm phải còn ít nhất một bản. Chọn **Xem lại và chuyển vào Thùng rác…** để đối chiếu từng đường dẫn với bản giữ lại và kiểm tra tổng dung lượng.
5. Xác nhận rồi chọn **tên CSV mới**. Nếu hủy hoặc ghi CSV thất bại, ứng dụng dừng trước khi chuyển tệp. CSV UTF-8 có BOM ghi kế hoạch đã xác nhận. Kết quả thực hiện và lỗi từng tệp xuất hiện trong cửa sổ. Quét lại để cập nhật danh sách.
6. Có thể khôi phục tệp bằng lệnh **Restore** trong Recycle Bin của Windows. Dữ liệu trong Thùng rác vẫn chiếm dung lượng trên ổ đĩa.

## Cách kiểm tra nội dung

Bộ quét duyệt thư mục ở luồng nền, nhóm theo số byte, so băm 4 KiB đầu và 4 KiB cuối, sau đó tính SHA-256 toàn bộ theo khối 1 MiB với tối đa bốn luồng. Tên tệp và ngày sửa không quyết định việc xếp nhóm. Chỉ số GB là tổng kích thước các tệp đã duyệt. Thời gian còn lại ước tính theo từng giai đoạn băm.

Trước mỗi lần chuyển tệp, ứng dụng mở lại bản giữ và bản chọn, kiểm tra định danh trên ổ đĩa, dung lượng, thời điểm sửa, so từng khối byte và xác minh SHA-256. Trong khi chuyển, bản giữ được mở ở chế độ chặn ghi và xóa. Thao tác dùng Send2Trash với bộ xử lý Windows hiện đại và kiểm tra yêu cầu chuyển vào Thùng rác. Tệp bị khóa, đã thay đổi hoặc không còn bản giữ hợp lệ sẽ được báo lỗi. Chỉ hỗ trợ chuyển vào Thùng rác của ổ cục bộ cố định.

Mặc định bỏ qua Windows, Program Files, Program Files (x86), AppData, Thùng rác và System Volume Information. Quét gốc ổ hệ thống cần xác nhận. Bộ quét bỏ qua điểm chuyển hướng, liên kết tượng trưng, hard link nhiều tên và tệp có luồng dữ liệu phụ NTFS. Tệp có thể thay đổi sau khi hiển thị kết quả. Hãy hoàn tất việc di chuyển hoặc đổi tên thư mục trước khi dọn.

## Chạy từ mã nguồn

Mở PowerShell tại thư mục chứa README. Kiểm tra phiên bản trước. Nếu máy chưa có Python 3.12, dừng ở bước kiểm tra.

```powershell
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py
```

## Build bản portable

```powershell
.\.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed --hidden-import win32timezone --name VHP-Duplicate-File-Scanner app.py
```

Tệp đầu ra là `dist\VHP-Duplicate-File-Scanner.exe`. Có thể chép riêng tệp này sang máy Windows x64. Lần mở đầu cần thời gian để giải nén thư viện Qt.

## Tự kiểm thử

Chạy tại một thư mục trên ổ NTFS cục bộ, bên ngoài AppData. Các bài thử tự tạo thư mục riêng trong thư mục làm việc. Bài thử Thùng rác để lại bản thử đã chuyển trong Recycle Bin để có thể kiểm tra trực tiếp.

```powershell
.\.venv\Scripts\python -m unittest -v test_scanner test_ui test_cleanup test_large
```

- `test_scanner.py` tạo hai bản 50 MiB khác tên, hai tệp cùng tên khác nội dung, hai tệp cùng kích thước và hai đầu giống nhau nhưng khác nội dung giữa, và một tệp duy nhất.
- `test_ui.py` chạy giao diện với thư mục 10.000 tệp, theo dõi nhịp phản hồi, tạm dừng/tiếp tục, thumbnail và giới hạn giữ một bản.
- `test_cleanup.py` xác minh CSV, chặn chọn cả nhóm, xử lý bản giữ đã thay đổi và tìm tệp đã chuyển qua Windows Shell.
- `test_large.py` tạo hai tệp sparse 5 GiB, đọc và băm đủ toàn bộ 10 GiB rồi đo bộ nhớ đỉnh của tiến trình.

Để thử chính file EXE, đóng các cửa sổ VHP Duplicate File Scanner khác và chạy lệnh dưới đây trên desktop đang mở khóa. Bài thử điều khiển cửa sổ bằng Windows UI Automation, xác nhận CSV và kiểm tra Thùng rác cho dữ liệu thử.

```powershell
.\.venv\Scripts\python -m pip install pywinauto==0.6.9
.\.venv\Scripts\python test_portable.py dist\VHP-Duplicate-File-Scanner.exe
```

© 2026 VH Phước — Liên hệ: lienhe@vhphuoc.io.vn
