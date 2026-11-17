# Wireframe – MeshQuery AI

## 01. Trang chủ / Trò chuyện

![Trang chủ](images/01-home-chat.png)

**Sidebar (bên trái)**
- **Logo MeshQuery AI** và nút **+ Cuộc trò chuyện mới** để mở phiên hỏi đáp mới.
- **Menu điều hướng**: Trò chuyện, Khám phá dữ liệu, Lịch sử truy vấn.
- **Gần đây**: danh sách các hội thoại trước, gom theo ngày.
- **Trạng thái nguồn dữ liệu**: chấm xanh cho biết các domain đang hoạt động.
- **Thẻ người dùng**: tên và vai trò (Business Manager).

**Top bar**
- Breadcrumb `Workspace / Phân tích kinh doanh`, ô **Tìm kiếm** (`⌘K`), nút trợ giúp `?` và avatar.

**Nội dung chính**
- **Lời chào** theo thời điểm trong ngày và câu hỏi mở "Bạn muốn tìm hiểu điều gì?".
- **Mô tả ngắn** về khả năng kết nối và tổng hợp dữ liệu từ nhiều lĩnh vực.
- **Ô nhập câu hỏi** bằng ngôn ngữ tự nhiên, có câu hỏi mẫu làm placeholder.
- **Bộ chọn nguồn dữ liệu**: Tất cả / Bán ô tô / Dịch vụ gọi xe. "Tất cả" = tất cả domain **được cấp quyền**;
  domain chưa được cấp hiện 🔒 và không chọn được ([ADR-002](../frontend/adr/002-rbac-precheck-before-plan-review.md)).
- **Nút gửi** câu hỏi.

## Các màn hình đề xuất (chưa có thiết kế)

> Wireframe thô (ASCII) cho 02 / 02b / 03 / 04 và phạm vi MVP: [docs/frontend/mvp-wireframes.md](../frontend/mvp-wireframes.md).

- **02. Đang xử lý**: hiển thị tiến trình **7 bước, 2 giai đoạn** của Agent (bước 1–4 trước khi duyệt, 5–7 sau khi duyệt),
  xem [state-machine.md](../frontend/state-machine.md#2-stepper-7-bước-2-giai-đoạn).
  - **02b. Duyệt kế hoạch** (trạng thái trong 02, sau bước 4 "Kiểm tra quyền & ngân sách", trước khi chạy SQL; [ADR-001](../frontend/adr/001-hitl-plan-review.md)):
    danh sách câu con theo domain (domain, chỉ số, bộ lọc, SQL thu gọn có nhãn READ-ONLY nếu backend sinh trước) và
    khóa join giữa các domain (tháng × `region_code`).
    3 nút: **Approve** (chạy truy vấn), **Sửa** (ô góp ý bắt buộc → Agent lập lại kế hoạch, tối đa 3 lần), **Reject** (dừng, không chạy truy vấn).
    Câu con thuộc domain người dùng **chưa được cấp** hiện nhãn ⛔ (lý do, Domain Owner, mã audit; ẩn SQL và bảng), khi đó nút
    Approve đổi thành **"Chỉ chạy phần được phép (1/2)"** ([ADR-002](../frontend/adr/002-rbac-precheck-before-plan-review.md)).
- **03. Kết quả**: câu trả lời, biểu đồ/bảng số liệu, nguồn dữ liệu, định nghĩa chỉ số và SQL (thu gọn).
  Nếu đã bỏ qua câu con ⛔: banner "Đã bỏ qua domain … do chưa được cấp quyền", kết quả chỉ có domain được phép (không ghép).
- **04. Lỗi / Từ chối**: hỏi lại khi câu hỏi mơ hồ, báo khi câu hỏi ngoài phạm vi, từ chối yêu cầu ghi/xóa dữ liệu, cùng 4 trường hợp sau:
  - **Không có quyền truy cập domain** (RBAC, kiểm tra **trước** khi hiện 02b, khi **không domain nào** trong kế hoạch được phép): từ chối, ghi chú đã ghi audit log, gợi ý liên hệ Domain Owner.
  - **Câu hỏi quá rộng** (vượt query budget): đề nghị thu hẹp câu hỏi, kèm chip gợi ý (thời gian, khu vực, chỉ số).
  - **Không ghép được dữ liệu** (Grain check fail): cảnh báo, hiện bảng kết quả thô riêng từng domain (không join) kèm SQL và nguồn.
  - **Chưa diễn giải được** (Number check fail): cảnh báo, hiện bảng kết quả thô kèm SQL và nguồn, không có câu trả lời bằng lời.
  Chi tiết từng trường hợp xem [ui-flow.md mục 4](ui-flow.md#4-luồng-rẽ-nhánh--ngoại-lệ).
- **05. Khám phá dữ liệu**: Data Catalog gồm bảng, cột và định nghĩa chỉ số của từng domain.
- **06. Lịch sử truy vấn**: danh sách câu hỏi đã hỏi, cho phép mở lại hoặc chạy lại.
  Nút **Chạy lại** đi qua cache (cache hit → trả kết quả đã lưu kèm thời điểm lấy dữ liệu) và nếu phải query lại DB
  thì **tính vào query budget**, cần duyệt lại kế hoạch ở 02b (xem [ui-flow.md mục 5.2](ui-flow.md#52-xem-lại-phân-tích-cũ)).
- **07. Quản trị domain** (chỉ hiện với role **Domain Owner**, mỗi owner chỉ thấy domain của mình). **Chỉ xem** —
  thay đổi định nghĩa / policy làm qua PR sửa file YAML, không sửa trên giao diện. Gồm 3 tab:
  - **Catalog & định nghĩa chỉ số**: bảng, cột, metric của domain, cột `region_code` và cột thời gian dùng để cắt tháng.
    Nút **Mở file YAML / tạo PR**. Banner cảnh báo khi schema thật lệch với YAML (schema drift).
  - **Access policy**: role nào được truy vấn domain này.
  - **Audit log**: mọi truy vấn chạm vào domain (kể cả bị từ chối) — người hỏi, plan, SQL, trạng thái, cost, thời gian;
    lọc theo người hỏi / trạng thái / khoảng thời gian.

  **Ngoài phạm vi MVP:** sửa YAML / policy trực tiếp trên giao diện; Domain Owner duyệt truy vấn (HITL thứ 2).
