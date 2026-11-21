# MeshQuery AI: Wireframe & UI Flow

Tài liệu thiết kế giao diện cho **MeshQuery AI**, một AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh, gồm 2 domain: **Marketing** (chi phí quảng cáo) và **Sales** (doanh thu). Câu demo chính UC03: Reported ROAS vs Reconciled ROAS.

> Bản 19/11, bám [api_contract.md](../api_contract.md) + [architecture_diagram.md](../architecture_diagram.md). Lệch thì sửa các file ở đây.

| File | Nội dung |
|---|---|
| [ui-flow.md](ui-flow.md) | Vai trò, luồng giữa các màn, luồng chính UC03, luồng ngoại lệ |
| [wireframe.md](wireframe.md) | Bố cục + thành phần từng màn (ASCII), field contract, trạng thái ngoại lệ |
| [images/](images/) | Ảnh chụp 4 màn M1 · A1 · A2 · M2 từ app mock (`01-m1-…` → `04-m2-…`, xem [wireframe.md › Ảnh chụp](wireframe.md#ảnh-chụp-4-màn--navigation-map-d01)) · `01-home-chat.png` = ảnh Figma bản 17/11, chỉ còn tham khảo style |

## Màn hình

| Màn | Vai | Tên | Mốc |
|---|---|---|---|
| **M1** | Manager | Ticket (gửi, trả lời clarification, danh sách) | MVP1–MVP2 |
| **A1** | Analyst | Plan approval — Gate 1 | MVP2 (biến thể: MVP3) |
| **A2** | Analyst | Report approval — Gate 2 | MVP3 |
| **M2** | Manager | Final (`PublishedReport`) | MVP3 |
| T1–T3 | Analyst · Manager · Domain Owner | Data Catalog · Lịch sử · Quản trị domain | target |

## Persona

| Persona | Nhu cầu chính trên giao diện |
|---|---|
| **Manager** (`mgr_01`) | Gửi ticket bằng tiếng Việt, trả lời câu hỏi lại bằng chip, đọc báo cáo đã duyệt + nguồn. Không thấy plan / SQL / bảng thô |
| **Analyst** (`ana_all`, `ana_mkt`) — người dùng tool chính | Hàng đợi ticket; Gate 1 duyệt Plan + SQL + `est_cost` (tick từng biến thể); Gate 2 duyệt số liệu, sửa lời diễn giải. Chỉ mở được plan khi được cấp mọi domain trong plan |
| **Domain Owner** (target) | Xem audit log, SQL mẫu + semantic YAML của domain mình; thay đổi qua PR |
