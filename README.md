# HANDU Flow UI · bản thử nghiệm cho Windows

Nhánh độc lập dành cho [gflow-cli](https://github.com/ffroliva/gflow-cli) của Flavio Oliva, giấy phép MIT. Các bộ chọn giao diện tham khảo mã nguồn [develop tại thời điểm đối chiếu](https://github.com/ffroliva/gflow-cli/commit/e19b39c69ade783e1724a7e33ef84a827e29add6), nhất là _mc_common, _mc_settings_pane và migrated_upscale. Đây là bản rút gọn, không duy trì toàn bộ lệnh của upstream. Lịch sử và nhánh develop của fork vẫn chứa mã gốc. Chỉ cài từ thư mục này hoặc nhánh handu-flow-ui.

## Cài trên máy dùng Claude

1. Cần Python 3.11 trở lên, Google Chrome và mạng để tải thư viện. Giải nén vào một thư mục cố định, thí dụ C:\HANDU\FlowUI. Không đặt trong thư mục công khai.
2. Mở install.cmd. Lệnh tạo .venv, cài thư viện và chạy cả kiểm thử Chrome trên trang giả lập. Khi qua kiểm thử, Chrome hiện ra với hồ sơ mới. Anh tự đăng nhập Google, mở đúng một dự án riêng ở https://flow.google.com/project/..., tắt Agent, để trống ô prompt và chọn model, tỷ lệ, thời lượng cho từng chế độ. Kiểm tra chi phí trực tiếp trên Flow. Nhấn Enter tại cửa sổ lệnh để lưu mã dự án. Không gửi mật khẩu, cookie hoặc mã xác minh cho trợ lý.
3. Chạy dòng claude mcp add do trình cài in ra trong Command Prompt trên máy đã có Claude Code. Kiểm tra bằng claude mcp list và mở phiên Claude mới. Tên máy chủ là handu-flow-ui. Với ứng dụng nhận cấu hình JSON, ghép mục máy chủ bên dưới vào mcpServers hiện có, thay đường dẫn theo thư mục thật và mở lại ứng dụng.

```json
{
  "mcpServers": {
    "handu-flow-ui": {
      "command": "C:\\HANDU\\FlowUI\\.venv\\Scripts\\python.exe",
      "args": ["C:\\HANDU\\FlowUI\\handu.py", "serve"]
    }
  }
}
```

## Hướng dẫn cho Claude

> Đọc README và mã nguồn của bản HANDU Flow UI. Chỉ cài bản này, không cài gflow-cli từ PyPI hoặc nhánh develop. Hỗ trợ tôi chạy install.cmd, để tôi tự đăng nhập và xác minh trong Chrome, rồi đăng ký MCP bằng lệnh trình cài in ra. Kiểm tra danh sách công cụ. Chưa tạo ảnh hoặc video khi tôi chưa yêu cầu. Mỗi lượt tạo có thể tốn credit. Khi tôi yêu cầu tạo, dùng flow_generate với job_id duy nhất, kind là image hoặc video và prompt. Dùng flow_status cùng job_id mỗi 3–5 giây. Nếu thấy WAITING_FOR_USER hãy báo tôi xác minh trong cửa sổ Chrome và tiếp tục theo dõi. Khi DONE trả đường dẫn output. Nếu STOPPED, CHECK_PROJECT, mất kết nối hoặc không rõ kết quả, dừng và kiểm tra dự án với tôi. Không tự đổi mã để gửi lại.

## Giới hạn

- Chỉ hỗ trợ văn bản thành ảnh hoặc video, một kết quả mỗi lượt, giao diện flow.google.com có nút cài đặt và các lựa chọn Image, Video, x1. Dùng cấu hình model hiện tại của Flow. Chưa hỗ trợ ảnh tham chiếu, chọn model qua MCP, chế độ Agent, labs.google hoặc nâng độ phân giải.
- Chỉ dùng Chrome hiện rõ. Trang Google tự vận hành xác minh của họ. Chương trình không lấy token reCAPTCHA, không giải thử thách, không gọi API nội bộ, không đổi phiên khi bị từ chối và không bấm tạo lại. Khi phát hiện xác minh, trình duyệt được đưa ra trước và trạng thái thay đổi. Nếu Google đưa về đúng dự án, chương trình tiếp tục bước đang chờ. Nếu phiên hoặc giao diện thay đổi, chương trình có thể dừng. Không có thông báo nền ngoài việc chuyển cửa sổ và phản hồi trạng thái.
- Chỉ sử dụng một phiên MCP và một dự án riêng, tránh thao tác đồng thời. Chương trình nhận diện kết quả qua mã media mới trên trang. Kết quả cũ tải chậm, thông báo lỗi ngoài tiếng Anh/Việt hoặc thay đổi giao diện có thể làm nhận diện sai. Kiểm tra tệp đầu ra. Tool chỉ kiểm tra chữ ký định dạng tệp. Nếu không tìm được nút tải bản gốc, mở lại dự án để tải thủ công.
- Giới hạn chờ khoảng 15 phút và thêm tối đa 120 giây để lưu tệp. Bộ đếm bắt đầu sau khi tải trang. Trạng thái attempted=1 có nghĩa là tool đã định bấm tạo, chưa chứng minh Google nhận yêu cầu. flow_cancel chỉ dừng theo dõi trên máy. Mở lại với cùng job_id chỉ xem kết quả cũ. Không tự tạo mã mới khi chưa kiểm tra Google đã tính phí hay chưa.
- Dữ liệu nằm tại %USERPROFILE%\.handu-flow-ui gồm hồ sơ Chrome, mã dự án, jobs.sqlite và outputs. Giữ riêng tư. SQLite lưu băm yêu cầu, mã công việc, trạng thái và đường dẫn, không lưu prompt dạng rõ. Chrome và Flow có thể lưu nội dung nhập. Đổi dự án bằng cách chạy lại setup sau khi dừng máy chủ.
- Đã kiểm tra cục bộ giao thức MCP và mô phỏng. Chưa xác nhận với tài khoản Google Flow thật hoặc Claude trên Windows. Nếu Google chặn đăng nhập, dừng tại đó.

## GitHub tùy chọn

Để đưa bản này lên tài khoản GitHub có gh CLI đã đăng nhập, chạy hai lệnh sau trong thư mục đã giải nén. Lệnh đầu chỉ xem trước. Lệnh thứ hai tạo fork công khai nếu thiếu và tạo nhánh mới handu-flow-ui. Thay USERNAME bằng tên tài khoản GitHub của anh. Lệnh từ chối sai tài khoản, repo trùng tên khác nguồn hoặc nhánh đã tồn tại. Không đổi nhánh mặc định, không ghi đè và không đẩy hồ sơ Chrome, .venv hay dữ liệu công việc.

```cmd
py -3 publish.py --account USERNAME
py -3 publish.py --account USERNAME --publish
```

## Kiểm thử

Trong thư mục chứa handu.py, chạy các lệnh sau từ Command Prompt. Không lệnh nào trong đoạn này gửi job thật. Các bài kiểm thử trang giao diện dùng HTML giả lập, chặn mọi yêu cầu mạng của trang bằng Playwright. Trong kiểm thử có thể chạy Chrome không cửa sổ. Khi tạo nội dung luôn dùng Chrome hiện rõ.

```cmd
set HANDU_TEST_BROWSER=1
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
