# Hợp đồng API Frontend ↔ Backend (v0.1)

> Kiểu dữ liệu chi tiết: [contract/types.ts](contract/types.ts). Mock: [contract/mocks/](contract/mocks/).
> Trạng thái: frontend dùng mock (16/11), backend triển khai theo hợp đồng này (17/11).

## 1. Cách truyền dữ liệu: snapshot trước, stream sau

Hai endpoint chat trả về **cùng một shape `Turn`**, theo 2 chế độ:

| Chế độ | Header request | Response | Khi nào dùng |
|---|---|---|---|
| **Snapshot** | `Accept: application/json` | 1 object `Turn` khi graph dừng (ở `awaiting_approval` hoặc trạng thái kết thúc) | **Làm trước**: dễ cho backend, đủ để demo HITL |
| **Stream (SSE)** | `Accept: text/event-stream` | Chuỗi `event: step` (cập nhật từng bước) rồi đúng 1 `event: turn` (snapshot cuối), sau đó đóng | Làm sau, để stepper chạy theo thời gian thực |

```
event: step
data: {"type":"step","turn_id":"t_01","step":{"id":"catalog","status":"running"}}

event: turn
data: {"type":"turn","turn":{ ...Turn... }}
```

Nhờ shape chung, frontend chỉ cần 1 reducer: `step` thì cập nhật `turn.steps[i]`, `turn` thì thay toàn bộ.
Ở chế độ snapshot, UI chỉ hiện các bước đã xong khi response về, không animate giả.

## 2. Endpoint

### MVP (cần cho HITL, ưu tiên 17/11)

| Method | Path | Body | Response | Ghi chú |
|---|---|---|---|---|
| `POST` | `/chat` | `ChatRequest` | `Turn` / SSE | Tạo Turn mới. Bỏ trống `session_id` thì tạo session |
| `POST` | `/chat/resume` | `ResumeRequest` | `Turn` / SSE | `approve` → `running`… · `edit` → plan version+1 · `reject` → `cancelled` |
| `GET` | `/me` | — | `User` | MVP: chọn user giả lập bằng header `X-Demo-User: minh \| lan \| hung` |
| `GET` | `/conversations` | — | `ConversationSummary[]` | Sidebar "Gần đây", mới nhất trước |
| `GET` | `/conversations/{session_id}` | — | `Conversation` | Mở lại hội thoại, kể cả đang chờ duyệt |
| `GET` | `/domains/status` | — | `DomainStatus[]` | Chấm trạng thái ở sidebar |

### Sau MVP (màn 03 nâng cao, 05, 06, 07)

| Method | Path | Dùng ở |
|---|---|---|
| `POST` | `/turns/{turn_id}/feedback` | 👍/👎 ở 03 |
| `GET` | `/catalog`, `/catalog/tables/{table}` | 05 |
| `GET` | `/admin/{domain}/audit?status=&user=&from=&to=` | 07 Audit log |
| `GET` | `/admin/{domain}/policy`, `/admin/{domain}/catalog` | 07 |
| `GET` | `/search?q=` | ⌘K |

Xuất CSV làm **phía client** từ `ResultTable`, không cần endpoint.

### Lỗi HTTP

Lỗi **nghiệp vụ** của agent (không quyền, quá rộng, grain check…) vẫn trả **HTTP 200** với `Turn.status = "error"` và `Turn.error`.
Mã HTTP lỗi chỉ dành cho lỗi giao thức, body là `ApiError`:

| HTTP | `code` | Khi nào | UI |
|---|---|---|---|
| 409 | `plan_stale` | `plan_id` / `plan_version` không khớp, hoặc checkpointer mất state | "Kế hoạch không còn hiệu lực" + **Hỏi lại** |
| 409 | `turn_not_awaiting` | Resume khi turn không chờ duyệt (bấm 2 lần) | Tải lại conversation |
| 422 | `edit_limit_reached` | Sửa lần thứ 4 | Disable nút Sửa |
| 422 | `validation` | Body sai | Toast lỗi |
| 500 | `internal` | Exception | Toast + nút Thử lại |

## 3. Khoảng cách với backend hiện tại

| Hạng mục | Hiện có ([src/api/routes.py](../../src/api/routes.py), [src/models/schemas.py](../../src/models/schemas.py)) | Cần đổi |
|---|---|---|
| `ChatRequest` | `message`, `session_id` | Thêm `domains` |
| `ChatResponse` | `response: str`, `analysis: str`, `session_id` | Trả `Turn` có cấu trúc |
| Interrupt | Trả chuỗi `"[CẦN PHÊ DUYỆT] ..."` | Trả `Turn` với `status="awaiting_approval"` + `plan` |
| Resume | `resume: "approve" \| "reject"` | Thêm `edit` + `feedback`, `turn_id`, `plan_id`, `plan_version` |
| `human_review_node` | Duyệt **tool rủi ro** (`pending_action`) | Duyệt **QueryPlan**. `interrupt()` payload = `QueryPlan`, resume value = `{action, feedback}` |
| RBAC pre-check ([ADR-002](adr/002-rbac-precheck-before-plan-review.md), 2b) | Không có | Node `rbac_precheck` gắn `sub_query.blocked` (không gửi `sql`, `tables = []`, `filters = []`), ghi audit. Approve chỉ chạy câu con không bị chặn; còn 1 domain thì bỏ join, trả `answer.skipped_domains` |
| Lưu hội thoại / turn | Không có (chỉ MemorySaver) | Lưu `Turn` (in-memory dict cho MVP) để phục vụ `/conversations` |
| CORS / proxy | — | Frontend gọi qua Next.js route `/api/*` (BFF), backend không cần mở CORS |

## 4. Gợi ý ánh xạ phía LangGraph (cho bạn làm backend)

```python
# planner → budget → rbac_precheck → plan_review (interrupt) → execute → merge → write
decision = interrupt(plan.model_dump())          # plan: QueryPlan (Pydantic)
# decision = {"action": "approve" | "edit" | "reject", "feedback": "..."}
if decision["action"] == "edit":
    return Command(goto="planner", update={"plan_feedback": decision["feedback"]})
```

Route `/chat/resume` kiểm tra `plan_id` / `plan_version` khớp với `state["plan"]` **trước khi** gọi `Command(resume=...)`,
lệch thì trả 409 `plan_stale`.
