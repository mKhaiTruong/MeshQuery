# MeshQuery AI: Wireframe & UI Flow

Tài liệu thiết kế giao diện cho **MeshQuery AI**, một AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh, gồm 2 domain: **Bán ô tô** và **Dịch vụ gọi xe**.

| File | Nội dung |
|---|---|
| [wireframe.md](wireframe.md) | Bố cục và thành phần của từng màn hình |
| [ui-flow.md](ui-flow.md) | Luồng di chuyển giữa các màn hình và luồng hỏi đáp chính |
| [images/](images/) | Ảnh chụp wireframe từ Figma Make |

## Nguồn thiết kế

- Prototype: Figma Make, project *Build Portfolio Sections* (React 19 + Vite + Tailwind CSS v4).
- Màn hình **đã có thiết kế** trên Figma: `01 – Trang chủ / Trò chuyện (trạng thái trống)`.
- Các màn hình còn lại là **đề xuất** dựa trên tài liệu đề bài (mục 3 – Giải pháp đề xuất) và các mục điều hướng đã có trong sidebar. Trong tài liệu, các màn hình này được gắn nhãn `[Đề xuất]` và cần được thiết kế tiếp trên Figma.

## Persona chính

| Persona | Nhu cầu chính trên giao diện |
|---|---|
| **Business Manager** (primary), ví dụ user mẫu *Minh Hoàng* | Hỏi bằng tiếng Việt, xem nhanh số liệu và biểu đồ, biết dữ liệu lấy từ đâu |
| **Business/Data Analyst** (secondary) | Xem SQL đã sinh, xem schema và định nghĩa chỉ số trong Data Catalog, kiểm tra lại số liệu |
| **Domain Owner** (secondary) | Quản lý data product của domain mình: xem catalog & định nghĩa chỉ số, access policy, audit log (ai truy vấn gì, truy vấn nào bị từ chối). Thay đổi làm qua PR sửa YAML — màn hình 07 chỉ xem |
