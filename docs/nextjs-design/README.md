# Thiết kế ứng dụng Next.js — MeshQuery AI (bản 19/11)

> ⚠️ **Tài liệu lịch sử.** Các màn mô tả ở đây (`/ask`, `/tickets`, `/queue`) đã xoá ngày 2026-12-25, thay bằng `/manager` và `/analyst`.
> Xem lại code cũ: `git show cbcde94:web/components/…`.

> Bản thiết kế kỹ thuật cho frontend `web/`, dựng từ:
> [api_contract.md](../api_contract.md) · [architecture_diagram.md](../architecture_diagram.md) ·
> [ui-flow.md](../wireframe-ui-flow/ui-flow.md) · [wireframe.md](../wireframe-ui-flow/wireframe.md) ·
> [frontend/](../frontend/README.md) (ADR-003, ADR-004, state-machine, types.ts, mocks).
>
> Cập nhật: 2026-11-19. Thay bản 17/11 (trang chat, `Turn`, stepper, SSE). Khi file này mâu thuẫn với contract hoặc ADR thì **contract và ADR thắng**.

## Đọc theo thứ tự

| # | File | Trả lời câu hỏi |
|---|---|---|
| 1 | [01-stack-va-quy-uoc.md](01-stack-va-quy-uoc.md) | Dùng thư viện gì, biến môi trường, quy ước code? |
| 2 | [02-kien-truc-app.md](02-kien-truc-app.md) | Route nào ứng với màn nào, guard theo vai, BFF proxy thế nào, mock/thật đổi ở đâu? |
| 3 | [03-design-system.md](03-design-system.md) | Token màu, typography, layout 2 vai, ngôn ngữ hình ảnh cho trạng thái / Mẫu-Biến thể / cờ ROAS? |
| 4 | [04-components.md](04-components.md) | Màn M1 · A1 · A2 · M2 gồm component nào, props gì? |
| 5 | [05-state-va-du-lieu.md](05-state-va-du-lieu.md) | `TicketApi`, TanStack Query + mutation, selector, xử lý 401/403/404/409/422, mock engine |
| 6 | [06-ke-hoach-trien-khai.md](06-ke-hoach-trien-khai.md) | Theo mốc MVP1/2/3, refactor `web/` cũ, chia việc, checklist test, Definition of Done |

## Tóm tắt 1 phút

```mermaid
graph LR
    subgraph Browser
        UI["Màn M1 · A1 · A2 · M2<br/>(chỉ biết TicketView)"] --> Q["TanStack Query<br/>useTickets · usePlan · mutation"]
        Q --> Api{"lib/api.ts<br/>TicketApi"}
        Api -->|"NEXT_PUBLIC_USE_MOCK=1"| Mock["mockApi<br/>engine + JSON"]
    end
    Api -->|"=0: fetch /api/v1/*"| BFF["Route handler catch-all<br/>gắn X-Role + X-User từ cookie"]
    BFF -->|"REST đồng bộ"| FastAPI["FastAPI /api/v1/tickets*"]
```

- **4 màn theo 2 vai**, không phải trang chat. Manager: **M1** (ticket) → **M2** (kết quả). Analyst: hàng đợi bên trái + **A1** (Gate 1) / **A2** (Gate 2) bên phải.
- **State ở server.** Mỗi hành động là 1 request REST đồng bộ trả `TicketView`. Frontend không giữ reducer lượt hỏi; chỉ render theo `ticket.status` + `plan.status` ([state-machine](../frontend/state-machine.md)).
- **Component chỉ biết `TicketView`.** Mock/thật nằm trong `lib/api.ts`; đổi sang backend thật không phải sửa component.
- **Gate 1:** plan + SQL + `est_cost`, badge Mẫu / Biến thể, tick từng biến thể, Approve / Revise / Reject kèm `revision`.
- **Gate 2:** sửa lời được, số bị khóa; bảng 2 loại ROAS + cờ ⚑ + câu ngưỡng; Number check fail → Analyst tự viết.
- **RBAC:** `403` ở 3 endpoint → thay panel Gate bằng banner `denied_domains`, ticket ở lại hàng đợi.

## Quyết định thiết kế (ADR ngắn của frontend)

| # | Quyết định | Lý do |
|---|---|---|
| F1 | Next.js 15 App Router + React 19 + Tailwind v4 (giữ) | Đã có khung `web/`, trùng stack prototype Figma Make |
| F2 | Primitive tự viết nhẹ trong `components/ui/` (Button, Badge, Dialog, Collapsible, Tooltip); thêm shadcn/Radix chỉ khi cần Dialog / Tooltip accessibility | `web/` hiện chưa cài shadcn; số primitive ít |
| F3 | **Không reducer lượt hỏi.** Dữ liệu = TanStack Query; hành động = `useMutation` rồi `setQueryData` bằng `TicketView` trả về | State nằm ở server và có 2 người cùng xem 1 ticket; reducer client sẽ lệch |
| F4 | BFF = **1 route catch-all** `/api/v1/[...path]` | Không mở CORS; gắn `X-Role`/`X-User` ở 1 chỗ; sau thay auth thật cũng 1 chỗ |
| F5 | Mock chạy **trong browser** (`mockApi`) | Dựng UI không cần backend; reload là reset (giống `SessionStore` in-memory) |
| F6 | **REST đồng bộ + polling 10 s**, không SSE | Contract #1; đủ cho demo 2 vai trên 2 tab |
| F7 | Route theo vai: `/tickets/*` (Manager), `/queue/*` (Analyst); guard phía client theo user giả lập | Mỗi vai 1 không gian, URL chia sẻ được (`/queue/{id}`) |
| F8 | Desktop-first, tối thiểu 1280 px; Analyst 2 cột. Dưới 1024 px hàng đợi thành drawer | Analyst đọc SQL + bảng rộng trên laptop |
| F9 | Không i18n framework, chuỗi tiếng Việt gom ở `lib/copy.ts` | 1 ngôn ngữ |
