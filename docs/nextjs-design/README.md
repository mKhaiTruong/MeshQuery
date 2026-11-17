# Thiết kế ứng dụng Next.js — MeshQuery AI

> Bản thiết kế kỹ thuật cho frontend `web/`, dựng từ các tài liệu đã chốt:
> [wireframe](../wireframe-ui-flow/wireframe.md), [ui-flow](../wireframe-ui-flow/ui-flow.md),
> [ADR-001](../frontend/adr/001-hitl-plan-review.md), [ADR-002 (2b)](../frontend/adr/002-rbac-precheck-before-plan-review.md),
> [state-machine](../frontend/state-machine.md), [api-contract](../frontend/api-contract.md) + [types.ts](../frontend/contract/types.ts),
> [mvp-wireframes](../frontend/mvp-wireframes.md), [mocks](../frontend/contract/mocks/).
>
> Cập nhật: 2026-11-17. Khi tài liệu này mâu thuẫn với `types.ts` hoặc ADR thì **hợp đồng và ADR thắng**.

## Đọc theo thứ tự

| # | File | Trả lời câu hỏi |
|---|---|---|
| 1 | [01-stack-va-quy-uoc.md](01-stack-va-quy-uoc.md) | Dùng thư viện gì, đặt tên và tổ chức code thế nào? |
| 2 | [02-kien-truc-app.md](02-kien-truc-app.md) | Có những route nào, server/client chia ra sao, BFF proxy thế nào, mock/thật đổi ở đâu? |
| 3 | [03-design-system.md](03-design-system.md) | Màu, font, khoảng cách, trạng thái lấy từ màn 01 Figma ra sao? |
| 4 | [04-components.md](04-components.md) | Mỗi màn 01–07 gồm component nào, props gì? |
| 5 | [05-state-va-du-lieu.md](05-state-va-du-lieu.md) | `useTurn` reducer, `ChatApi`, SSE, mock engine, xử lý lỗi HTTP |
| 6 | [06-ke-hoach-trien-khai.md](06-ke-hoach-trien-khai.md) | Chia việc cho 4 người, thứ tự làm, checklist test 10 kịch bản, Definition of Done |

## Tóm tắt 1 phút

```mermaid
graph LR
    subgraph Browser
        UI["Components<br/>(chỉ biết Turn)"] --> Hook["useTurn<br/>reducer"]
        Hook --> Api{"lib/api.ts<br/>ChatApi"}
        Api -->|"NEXT_PUBLIC_USE_MOCK=1"| Mock["mockApi<br/>engine + JSON"]
    end
    Api -->|"=0: fetch /api/*"| BFF["Next.js route handlers<br/>(BFF, gắn X-Demo-User)"]
    BFF -->|"JSON / SSE"| FastAPI["FastAPI<br/>/chat, /chat/resume, ..."]
```

- **Một trang hội thoại, không phải 4 trang.** Màn 02 / 02b / 03 / 04 là cách hiển thị một `Turn` theo `status`
  ([state-machine](../frontend/state-machine.md)). Component `TurnView` chọn view theo `turn.status`.
- **Component chỉ biết `Turn`.** Mọi khác biệt mock/thật, snapshot/SSE nằm trong `lib/api.ts`. Đổi sang backend thật thì
  không phải sửa component.
- **HITL (ADR-001):** `PlanReview` có 3 nút Approve / Sửa / Reject, gửi kèm `plan_id` + `plan_version`.
- **RBAC (ADR-002, 2b):** `SubQueryCard` có trạng thái ⛔ `blocked`. Nút Approve đổi nhãn "Chỉ chạy phần được phép (n/m)".
  Màn 03 có banner `skipped_domains`.
- **MVP:** App Shell, 01, trang hội thoại (02/02b/03/04), chọn user giả lập, "Gần đây" + badge Chờ duyệt.
  Màn 05 / 06 / 07 và ⌘K chỉ là placeholder "Sắp ra mắt".

## Quyết định thiết kế (ADR ngắn của frontend)

| # | Quyết định | Lý do |
|---|---|---|
| F1 | Next.js App Router + React 19 + Tailwind v4 | Trùng stack của prototype Figma Make → copy được markup và class của màn 01 |
| F2 | shadcn/ui (Radix) cho primitive | Dropdown, Tooltip, Tabs, Collapsible có sẵn accessibility, code nằm trong repo nên sửa style dễ |
| F3 | Không dùng Redux/Zustand. Lượt hỏi dùng `useReducer`, dữ liệu GET dùng TanStack Query | State phức tạp duy nhất là `Turn`, đã có state machine rõ. Phần còn lại là fetch + cache |
| F4 | BFF bằng route handler `/api/*` | Không phải mở CORS ở FastAPI, gắn `X-Demo-User` từ cookie ở server, sau này thay bằng auth thật ở một chỗ |
| F5 | Mock chạy **trong browser** (`mockApi`), không qua route handler | Dựng UI không cần chạy server nào khác, reload là reset (giống MemorySaver) |
| F6 | Snapshot trước, SSE sau, chung 1 reducer | Theo [api-contract mục 1](../frontend/api-contract.md#1-cách-truyền-dữ-liệu-snapshot-trước-stream-sau) |
| F7 | Desktop-first, tối thiểu 1280 px. Dưới 1024 px sidebar thu thành drawer | Persona chính là Business Manager dùng laptop. Mobile để sau MVP |
| F8 | Không i18n framework, chuỗi tiếng Việt viết thẳng, gom vào `lib/copy.ts` cho các nhãn dùng lại | Chỉ có 1 ngôn ngữ, deadline 21/11 |
