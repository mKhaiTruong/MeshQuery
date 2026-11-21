# ADR-001: HITL = người hỏi duyệt kế hoạch truy vấn trước khi chạy SQL

> ⚠️ **Đã bị thay thế (2026-11-19) bởi [ADR-003](003-ticket-two-gates-analyst.md).** Giữ lại để biết lịch sử quyết định, **không** dùng để code.

- **Trạng thái:** ~~Đã chốt (2026-11-16)~~ → **Superseded** bởi ADR-003
- **Liên quan:** [ADR-002](002-rbac-precheck-before-plan-review.md), [ui-flow.md](../../wireframe-ui-flow/ui-flow.md), [architecture_diagram.md](../../architecture_diagram.md)

## Bối cảnh

Đề DATA-08 yêu cầu "HITL xem kế hoạch truy vấn trước khi chạy". Có 2 cách hiểu:

| | (a) Duyệt kế hoạch | (b) Duyệt câu trả lời |
|---|---|---|
| Ai duyệt | Chính người hỏi | Một Reviewer khác |
| Dừng ở đâu | Sau khi lập kế hoạch, **trước** khi chạy SQL | Sau khi có câu trả lời, trước khi gửi |
| Role / màn hình mới | Không (02b đã có trong thiết kế) | Role Reviewer, trang `/review`, hàng đợi, thông báo |
| Tiết kiệm truy vấn | Có: Reject thì không chạy SQL nào | Không: SQL đã chạy |

## Quyết định

Chọn **(a)**. Agent dừng bằng `interrupt()` của LangGraph sau khi lập kế hoạch và qua pre-check (ADR-002).
Người hỏi thấy màn **02b** và chọn một trong 3 hành động:

| Hành động | Kết quả |
|---|---|
| **Approve** | Resume graph: chạy truy vấn → ghép → viết câu trả lời → 03 / 04 |
| **Sửa** + góp ý (bắt buộc nhập) | Planner lập lại kế hoạch (version + 1) → 02b. **Tối đa 3 lần Sửa / lượt hỏi** |
| **Reject** | Dừng, không chạy truy vấn nào, lượt hỏi chuyển sang trạng thái `cancelled` |

## Phương án đã loại

**(b) Reviewer duyệt câu trả lời**: để sau MVP. Lý do: thêm role, hàng đợi lưu DB, trang review, cơ chế thông báo.
Khối lượng gần gấp đôi phần HITL, không kịp deadline 21/11. Đề cũng không yêu cầu.

## Hệ quả

- Không có role Reviewer, không có trang `/review`.
- `POST /chat/resume` phải nhận thêm hành động `edit` kèm `feedback`, cùng `plan_id` / `plan_version` để không duyệt nhầm kế hoạch cũ.
  Hiện [src/api/routes.py](../../../src/api/routes.py) chỉ nhận chuỗi `approve` | `reject`.
- Một session (LangGraph thread) chỉ có tối đa **1 lượt đang chờ duyệt**. Trong lúc chờ, UI khóa ô nhập câu hỏi.
- Kế hoạch đang chờ duyệt phải sống qua việc người dùng rời trang. Khi mở lại hội thoại, 02b hiện lại.
  Nếu backend mất state (MemorySaver restart), resume trả HTTP 409 `plan_stale`, UI báo "Kế hoạch không còn hiệu lực" kèm nút **Hỏi lại**.
- Chi tiết state machine: [docs/frontend/state-machine.md](../state-machine.md).
