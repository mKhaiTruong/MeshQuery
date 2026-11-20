# Frontend ↔ Backend: cách frontend dùng API (bản 19/11)

> **Không phải contract.** Contract chuẩn là [docs/api_contract.md](../api_contract.md) (owner A). File này chỉ ghi
> những gì **riêng của frontend**: proxy qua BFF, gắn header, endpoint nào dùng ở màn nào, khoảng cách với backend hiện tại.
> Kiểu dữ liệu TypeScript: [contract/types.ts](contract/types.ts). Thay bản v0.1 (17/11: `/chat`, `/chat/resume`, SSE).

## 1. Cách truyền dữ liệu

- **REST đồng bộ** (contract #1). Mỗi request trả **1 `TicketView`** (hoặc mảng). Không SSE, không stream.
- `POST /tickets`, `POST /clarification`, `POST /plan/decision` (approve) có thể chạy lâu (Planner, query DB) → frontend đặt timeout **60 s**, hiện spinner.
- Danh sách cập nhật bằng **polling 10 s** + refetch sau mỗi mutation ([state-machine](state-machine.md) D2).

## 2. BFF (Next.js route handler)

```
Browser ──fetch /api/v1/...──▶ Next.js /app/api/v1/[...path]/route.ts ──▶ FastAPI {BACKEND_URL}/api/v1/...
         (cookie demo_user)        gắn X-Role + X-User từ cookie            (không cần CORS)
```

- 1 route catch-all proxy mọi path dưới `/api/v1/*`, giữ nguyên method, body, query string, **mã HTTP** và body lỗi.
- Header: đọc cookie `demo_user` → tra `users.json` → gắn `X-Role`, `X-User`. Không có cookie → không gắn → backend trả `401`.
- `GET /health` (root, không prefix) proxy riêng qua `/api/health`, dùng cho chấm trạng thái ở top bar (tùy chọn).
- Backend không trả lời (network error / timeout) → BFF trả `502` với `ApiError{code: "bad_gateway", message: "Không kết nối được backend"}`.

## 3. Endpoint theo màn

| Endpoint (contract mục 2) | Role | Màn | Hook / mutation phía frontend |
|---|---|---|---|
| `POST /api/v1/tickets` | manager | M1 form | `useCreateTicket()` |
| `GET /api/v1/tickets?status=` | manager · analyst | M1 danh sách · hàng đợi A1/A2 | `useTickets(filter)` (polling 10 s) |
| `GET /api/v1/tickets/{id}` | manager (của mình) · analyst | M2 · A2 (đọc `draft_report`) | `useTicket(id)` |
| `POST /api/v1/tickets/{id}/clarification` | manager | M1 chip | `useClarify(id)` |
| `GET /api/v1/tickets/{id}/plan` | analyst | A1 | `usePlan(id)` (RBAC → có thể `403`) |
| `POST /api/v1/tickets/{id}/plan/decision` | analyst | A1 nút | `usePlanDecision(id)` |
| `POST /api/v1/tickets/{id}/report/decision` | analyst | A2 nút | `useReportDecision(id)` |
| `GET /health` | — | top bar | `useHealth()` (tùy chọn) |

Endpoint của bản 17/11 **đã bỏ**: `/chat`, `/chat/resume`, `/me`, `/conversations*`, `/domains/status`, `/catalog`. User giả lập lấy từ `users.json` phía frontend, không có `/me`.

## 4. Xử lý mã lỗi

Chi tiết UI theo mã ở [state-machine.md mục 4](state-machine.md#4-lỗi-http-và-cách-ui-xử-lý). Tóm tắt cho tầng `lib/http-api.ts`:

```ts
if (!res.ok) {
  const body = (await res.json().catch(() => null)) as ApiError | null;
  throw new ApiRequestError(res.status, body ?? { code: "internal", message: "Đã có lỗi hệ thống" });
}
```

`ApiRequestError` giữ nguyên `status` + `ApiError` (có `denied_domains` khi `403`). Hook mutation đọc `status` để quyết định banner / toast.

## 5. Khoảng cách với backend hiện tại

Backend `src/` còn theo bản 17/11 (contract đầu file ghi chú). Frontend chạy mock tới khi các mục dưới xong:

| Hạng mục | Hiện có ([src/api/routes.py](../../src/api/routes.py), [src/models/schemas.py](../../src/models/schemas.py)) | Cần có (contract 19/11) |
|---|---|---|
| Endpoint | `/chat`, `/chat/resume` (template), `/query`, `/decision` | 7 endpoint `/tickets*` (mục 3) |
| Auth | — | Đọc `X-Role` / `X-User`, `401` khi thiếu |
| Schema | `ChatRequest`, `ChatResponse` | `TicketCreate`, `ClarificationAnswer`, `PlanDecision`, `ReportDecision`, `TicketView` và chuỗi model mục 5 |
| Ticket store | Không có (chỉ MemorySaver) | `SessionStore` in-memory, `ticket_id = thread_id` |
| RBAC | Không có | Check theo `X-User` ở 3 endpoint, `403` + `denied_domains`, ticket không đổi |
| Quyền xem | — | Manager chỉ nhận `ticket`, `published_report`, `error`; analyst thiếu quyền nhận `plan = draft_report = null` |
| `priority` trong `Ticket` | — | **Chưa có trong contract**, frontend cần để sắp hàng đợi ([state-machine](state-machine.md) mục 6) |

## 6. Kiểm tra tích hợp nhanh (curl)

```bash
# Manager tạo ticket
curl -s -X POST localhost:8000/api/v1/tickets -H "X-Role: manager" -H "X-User: mgr_01" \
  -H "content-type: application/json" -d '{"question":"Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"}'
# Analyst thiếu quyền → 403
curl -s -i localhost:8000/api/v1/tickets/<id>/plan -H "X-Role: analyst" -H "X-User: ana_mkt"
# Analyst đủ quyền approve Gate 1
curl -s -X POST localhost:8000/api/v1/tickets/<id>/plan/decision -H "X-Role: analyst" -H "X-User: ana_all" \
  -H "content-type: application/json" -d '{"action":"approve","revision":1}'
```
