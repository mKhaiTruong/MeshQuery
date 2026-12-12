# Frontend: quyết định và hợp đồng trước khi code (bản 19/11)

> Đổi hướng 19/11: **Ticket → 2 cổng duyệt của Analyst**, domain **Marketing + Sales** (ROAS).
> Nguồn chuẩn: [api_contract.md](../api_contract.md), [architecture_diagram.md](../architecture_diagram.md),
> [ui-flow.md](../wireframe-ui-flow/ui-flow.md), [wireframe.md](../wireframe-ui-flow/wireframe.md). Thư mục này **không** được mâu thuẫn với chúng.

Đọc theo thứ tự:

| # | File | Trả lời câu hỏi |
|---|---|---|
| 0 | [ADR-003](adr/003-ticket-two-gates-analyst.md), [ADR-004](adr/004-rbac-by-x-user-at-gates.md) | Ai duyệt, duyệt ở đâu? Kiểm quyền ở đâu, thiếu quyền thì sao? |
| 1 | [state-machine.md](state-machine.md) | Ticket / plan có những trạng thái nào, mỗi vai thấy gì, lỗi HTTP xử lý ra sao? |
| 2 | [api_contract.md](../api_contract.md) (**nguồn chuẩn duy nhất**) + [contract/types.ts](contract/types.ts) | Endpoint, field, mã lỗi theo contract chung; type TypeScript map 1-1 theo contract đó. Frontend gọi qua BFF `/api/v1/*` (gắn `X-Role` / `X-User` từ user demo) |
| 3 | [contract/mocks/](contract/mocks/README.md) | Mock 10 kịch bản + 8 ticket seed + luật mock engine để dựng UI không cần backend |
| 4 | [../nextjs-design/](../nextjs-design/README.md) | **Thiết kế app Next.js**: stack, route, design system, component, state, kế hoạch triển khai |

Giao diện từng màn (wireframe ASCII + field contract): [wireframe.md](../wireframe-ui-flow/wireframe.md). Thư mục này không vẽ lại wireframe.

## Lịch sử quyết định

| File | Trạng thái |
|---|---|
| [ADR-001](adr/001-hitl-plan-review.md) — người hỏi tự duyệt plan trong chat | ❌ Superseded bởi ADR-003 |
| [ADR-002](adr/002-rbac-precheck-before-plan-review.md) — RBAC pre-check, chạy phần được phép | ❌ Superseded bởi ADR-004 |
| `mvp-wireframes.md` (02 / 02b / 03 / 04) | 🗑 Đã xóa, thay bằng [wireframe.md](../wireframe-ui-flow/wireframe.md) |
| Mock `happy-cross-domain`, `partial-precheck`, `forbidden-precheck`… | 🗑 Đã xóa, thay bằng [kịch bản mới](contract/mocks/README.md#kịch-bản) |

## Phạm vi theo mốc (plan v2.2)

| Mốc | Frontend cần có |
|---|---|
| **MVP1** (21/11) | Dev-only phía backend. Frontend: khung app + M1 chạy mock (tùy chọn) |
| **MVP2** (28/11) | M1 đầy đủ (chip clarification) · A1 Gate 1 (Mẫu, `too_broad`, `403`, `failed`, `409`) · chạy được trên backend thật |
| **MVP3** (05/12) | A2 Gate 2 · M2 · A1 biến thể · dashboard UC03 · nhãn "số tạm" |
| **Final** | Image `web` chạy Cloud Run cùng backend (A15) |

Chi tiết chia việc: [nextjs-design/06-ke-hoach-trien-khai.md](../nextjs-design/06-ke-hoach-trien-khai.md).

## Lưu ý về code `web/` hiện có

Code trong `web/` (commit `c0f8a7b`) dựng theo bản **17/11** (chat, `Turn`, `useChat`, mock cũ). **Chưa chạy `npm run sync:contract`**:
script đó copy `types.ts` + mock mới sang `web/lib/`, sẽ làm vỡ code cũ cho tới khi refactor theo
[06-ke-hoach-trien-khai.md mục 2](../nextjs-design/06-ke-hoach-trien-khai.md#2-refactor-code-web-hiện-có).
