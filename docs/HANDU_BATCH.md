# Batch Render với First Frame hoặc nhiều ảnh tham chiếu riêng

Công cụ MCP `gflow_batch_render` gọi `gflow_generate_video` tuần tự ở chế độ I2V hoặc R2V theo từng cảnh. Mỗi cảnh tạo một clip, chờ tải về rồi mới chuyển cảnh. Dùng một project Flow có sẵn, cùng một profile và đầu ra cục bộ. Không trộn ảnh tham chiếu R2V vào cảnh I2V.

## Cập nhật trên Windows

Đóng phiên MCP đang chạy. Trong Command Prompt, ở thư mục clone trên nhánh `handu-flow-v2`, kiểm tra `git status` rồi chạy các lệnh sau khi không có thay đổi cục bộ. Nếu có lỗi, dừng tại bước đó.

```cmd
git pull --ff-only origin handu-flow-v2
.venv\Scripts\python.exe -m pip install .
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_handu*.py" -v
.venv\Scripts\python.exe scripts\handu_check.py
```

Khởi động lại Claude Code. Khi máy chủ bật đầy đủ công cụ, danh sách gồm 41 công cụ cũ và Batch Render. Chế độ no-spend ẩn các công cụ có thể phát sinh phí, gồm cả Batch Render. Giữ nguyên chế độ này nếu đang giới hạn chi tiêu.

## Kiểm tra trước khi render

Thay project, đường dẫn và mức credit minh họa bằng giá trị thực tế. Mỗi cảnh cần id duy nhất, prompt và max_credits. Có thể trộn hai loại cảnh trong một lô.

- **I2V** dùng `initial_frame` và có thể thêm `end_frame`. Các lô cũ giữ nguyên định dạng.
- **R2V** dùng `reference_images` theo thứ tự mong muốn và bắt buộc chọn `model`. Không đặt initial_frame hoặc end_frame trong cảnh R2V. Có thể dùng lại ảnh giữa các cảnh. Trong một cảnh, mỗi đường dẫn chỉ xuất hiện một lần.
- Có thể ghi rõ `mode` là `i2v` hoặc `r2v`. Nếu bỏ qua, công cụ nhận diện theo các trường ảnh. Preview trả về mode và reference_count từng cảnh. Trước khi chạy tiếp, giữ nguyên cả thứ tự lẫn nội dung ảnh.
- Theo giới hạn của mã nguồn, Veo 3.1 Fast và Lite nhận 1–3 ảnh, thời lượng 8 giây. Veo Quality không hỗ trợ R2V. Omni Flash và Omni 1.2 Flash nhận 1–7 ảnh tùy tùy chọn thực tế trên tài khoản Flow.

 Chỉ dùng tệp ảnh cục bộ mà máy chủ được phép đọc. Với máy chủ HTTP, ảnh phải nằm trong thư mục đầu vào được phép. Hỗ trợ từ 1 đến 100 cảnh. Tham số `end_frame`, `model` (chỉ tùy chọn với I2V), `aspect`, `duration` và `resolution` là tùy chọn. Mặc định video dọc 9:16. Chỉ đặt độ phân giải 360p hoặc 720p với model Omni phù hợp.

```json
{
  "action": "preview",
  "project": "11111111-2222-4333-8444-555555555555",
  "run_id": "tvc-01",
  "scenes": [
    {
      "id": "s01",
      "prompt": "Máy quay tiến chậm về phía hộp sản phẩm trên bàn.",
      "initial_frame": "C:/HANDU/frames/01.png",
      "model": "veo_3_1_fast",
      "duration": 4,
      "aspect": "9:16",
      "max_credits": 10
    },
    {
      "id": "s02",
      "prompt": "Bàn tay mở nắp hộp, giữ nguyên nhãn sản phẩm.",
      "initial_frame": "C:/HANDU/frames/02.png",
      "end_frame": "C:/HANDU/frames/02-end.png",
      "model": "veo_3_1_fast",
      "duration": 6,
      "aspect": "9:16",
      "max_credits": 10
    },
    {
      "id": "s03",
      "mode": "r2v",
      "prompt": "Người mẫu cầm hộp sản phẩm trong căn bếp, giữ đúng nhãn hộp.",
      "reference_images": ["C:/HANDU/refs/product.png", "C:/HANDU/refs/person.jpg", "C:/HANDU/refs/kitchen.png"],
      "model": "veo_3_1_fast",
      "duration": 8,
      "max_credits": 10
    },
    {
      "id": "s04",
      "mode": "r2v",
      "prompt": "Cận cảnh hộp và nắp trên bàn.",
      "reference_images": ["C:/HANDU/refs/product.png", "C:/HANDU/refs/lid.png"],
      "model": "omni_1_2_flash",
      "duration": 5,
      "max_credits": 10
    }
  ]
}
```

- **preview** là mặc định. Kiểm tra đầu vào và cộng trần credit, không mở Flow, không tạo công việc. Tổng trần là giới hạn đặt trước theo báo giá giao diện, không phải chi phí thực tế. Nếu cấu hình GFLOW_CLI_MAX_CREDITS có giá trị, tổng trần của cả danh sách phải nằm trong mức này.
- **run** chỉ dùng khi đã được phép tiêu credit. Gửi lại cấu hình trên với action đổi thành run. Có thể đặt `"limit": 1` ở cấp ngoài cùng để chạy thử một cảnh hoặc giới hạn thời gian mỗi lượt. Sau khi xem kết quả, gọi lại với cùng danh sách và run_id để chạy tiếp. Mỗi lần gọi chờ đồng bộ. Nếu máy khách ngắt, kiểm tra trạng thái trước.
- **status** chỉ cần project, run_id và profile nếu có. Đọc tiến độ lưu cục bộ. Không hỏi Flow, không mở lại job. Mỗi cảnh lưu trạng thái, task_id, flow_media_id và files khi có. Lấy đường dẫn thành phẩm trong files.
- **retry_unbilled** chỉ dùng khi đã kiểm tra và cho phép thử lại cảnh được xác nhận chưa tính phí. Gửi đủ danh sách cũ. Lệnh tiếp tục các cảnh sau khi thành công, nên đặt limit bằng 1 nếu chỉ muốn thử một cảnh.

## Khi gián đoạn

Trạng thái nằm trong `handu-batches.sqlite3` cạnh cơ sở dữ liệu gflow. Không xóa tệp này khi cập nhật. Giữ nguyên run_id, profile, project, thứ tự, tham số và nội dung ảnh khi tiếp tục. Cảnh đã hoàn thành được bỏ qua. Nếu clip mất, kiểm tra thư viện và tải lại bằng mã media. Không tự đổi run_id để chạy lại vì có thể phát sinh chi phí lần nữa.

Với review hoặc in_progress sau khi mất kết nối, kiểm tra Chrome, dự án và task_id trước. Nếu đã có clip, tải xuống. Với cảnh không xác định được kết quả, chương trình không tự gửi lại. Sau khi đối soát, có thể tạo lô mới chỉ gồm các cảnh chắc chắn chưa gửi. Khi Google yêu cầu xác minh, tự thực hiện trong Chrome. Nếu chưa rõ tình trạng tính phí, dừng.

Kiểm thử ngoại tuyến dùng mô phỏng tại ranh giới gửi yêu cầu và tải clip. Cần chạy thử trên Windows để xác nhận giao diện, quyền tài khoản, khả năng chọn model, tải ảnh và chất lượng video.
