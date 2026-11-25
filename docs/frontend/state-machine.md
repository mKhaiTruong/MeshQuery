# State machine của Ticket (bản 19/11)

> Xương sống của frontend. Thay bản 17/11 (state machine của `Turn` trong trang chat).
> Nguồn chuẩn: [api_contract.md](../api_contract.md) mục 3 (`Ticket.status`, `QueryPlan.status`). Lệch thì sửa file này theo contract.
> Giao diện từng trạng thái: [wireframe.md](../wireframe-ui-flow/wireframe.md). Kiểu dữ liệu: [contract/types.ts](contract/types.ts).

**Khác bản 17/11 ở điểm cốt lõi:** state nằm **ở server**, không ở trình duyệt. Manager và Analyst là 2 người, 2 phiên khác nhau,
cùng nhìn 1 ticket. Vì vậy frontend **không giữ reducer lượt hỏi**: mỗi hành động là 1 request REST đồng bộ trả `TicketView` mới,
UI chỉ render theo `ticket.status` + `plan.status`.

## 1. `Ticket.status`

```mermaid
stateDiagram-v2
    [*] --> needs_clarification: POST /tickets (mơ hồ)
    [*] --> unsupported: POST /tickets (ngoài nhóm / write_not_allowed)
    [*] --> awaiting_plan_approval: POST /tickets (có plan)

    needs_clarification --> needs_clarification: POST /clarification (vẫn mơ hồ)
    needs_clarification --> awaiting_plan_approval: POST /clarification
    needs_clarification --> unsupported: POST /clarification

    awaiting_plan_approval --> awaiting_plan_approval: Gate 1 revise (revision + 1) · 403 không đổi
    awaiting_plan_approval --> awaiting_report_review: Gate 1 approve → chạy OK
    awaiting_plan_approval --> failed: Gate 1 approve → source_error / grain_error
    awaiting_plan_approval --> rejected: Gate 1 reject

    failed --> awaiting_plan_approval: Gate 1 revise
    failed --> rejected: Gate 1 reject

    awaiting_report_review --> awaiting_report_review: Gate 2 revise trình bày lại (draft revision + 1) · 422 / 409 không đổi
    awaiting_report_review --> awaiting_plan_approval: Gate 2 revise đòi đổi dữ liệu (requires_replan → plan revision + 1)
    awaiting_report_review --> published: Gate 2 approve
    awaiting_report_review --> rejected: Gate 2 reject

    published --> [*]
    rejected --> [*]
    unsupported --> [*]
```

| `status` | Manager (M1 / M2) | Analyst (hàng đợi → Gate) | Hành động hợp lệ |
|---|---|---|---|
| `needs_clarification` | Badge **Cần bạn trả lời** + chip | Chỉ đọc (badge "Chờ Manager trả lời") | Manager: `POST /clarification` |
| `unsupported` | Badge **Chưa hỗ trợ** + `error.message` | Chỉ đọc | — (kết thúc) |
| `awaiting_plan_approval` | Badge **Chờ duyệt kế hoạch** | **A1** | Analyst: `POST /plan/decision` approve / revise / reject (theo `plan.status`, mục 2) |
| `failed` | Badge **Lỗi khi chạy** | **A1** + banner `error.code`, plan chỉ đọc | Analyst: `revise` / `reject` (approve → `409`) |
| `awaiting_report_review` | Badge **Chờ duyệt kết quả** | **A2** | Analyst: `POST /report/decision` approve / revise / reject |
| `published` | Badge **Đã có kết quả** → **M2** | Chỉ đọc | — (kết thúc) |
| `rejected` | Badge **Bị từ chối** + `ticket.feedback` | Chỉ đọc | — (kết thúc) |

`unsupported`, `published`, `rejected` là **kết thúc**. Manager muốn hỏi lại thì gửi ticket mới.

## 2. `QueryPlan.status` (chỉ Analyst thấy, trong A1)

| `plan.status` | Khi nào | Nút Approve | Revise / Reject |
|---|---|---|---|
| `awaiting_approval` | Mọi query `kind = template` | **Bật** | Bật |
| `awaiting_variant_approval` | ≥ 1 query `kind = variant` (MVP3) | Bật khi đã tick **đủ** biến thể → gửi `confirmed_variants` | Bật |
| `too_broad` | `EXPLAIN` vượt ngưỡng | **Tắt** | Bật |
| `approved` | Đã qua Gate 1 (ticket đã sang A2 / `failed`) | — | (ticket `failed`: Revise / Reject vẫn bật) |
| `superseded` | Có revision mới hơn | Chỉ đọc | — |
| `rejected` | Analyst reject | Chỉ đọc | — |

`QueryPlan.status` **không có** `forbidden`: quyền phụ thuộc người mở, trả HTTP `403` (mục 4).

## 3. Chọn màn theo vai + trạng thái

```ts
// web/lib/ticket-selectors.ts
function screenFor(role: Role, v: TicketView): "M1" | "M2" | "A1" | "A2" | "readonly" {
  if (role === "manager") return v.ticket.status === "published" ? "M2" : "M1";
  return GATE_BY_STATUS[v.ticket.status] ?? "readonly";   // awaiting_plan_approval|failed → A1, awaiting_report_review → A2
}

const canApprovePlan = (v: TicketView, ticked: Set<string>) =>
  v.ticket.status === "awaiting_plan_approval" && !!v.plan &&
  (v.plan.status === "awaiting_approval" ||
   (v.plan.status === "awaiting_variant_approval" &&
    v.plan.queries.filter(q => q.kind === "variant").every(q => ticked.has(q.query_id))));

const canApproveReport = (v: TicketView, summary: string) =>
  v.ticket.status === "awaiting_report_review" && summary.trim().length > 0;
```

## 4. Lỗi HTTP và cách UI xử lý

Trạng thái nghiệp vụ (`too_broad`, `failed`, `needs_clarification`…) đến trong body với HTTP **200**. HTTP 4xx/5xx chỉ cho lỗi tầng API (contract mục 2).

| HTTP | Khi nào (contract) | UI | Ticket |
|---|---|---|---|
| `401` | Thiếu / sai `X-Role`, `X-User` | Xóa cookie, mở menu chọn user | — |
| `403` + `code: forbidden` | Analyst thiếu ≥ 1 domain ở `/plan`, `/plan/decision`, `/report/decision` | Thay panel Gate bằng banner `message` + chip `denied_domains`; thẻ hàng đợi thêm 🔒 | **Không đổi**, ở lại hàng đợi |
| `403` (khác) | Sai role cho endpoint | Toast "Bạn không có quyền thực hiện thao tác này", về màn mặc định của vai | — |
| `404` | `ticket_id` không tồn tại; manager mở ticket người khác | "Không tìm thấy ticket" + nút về danh sách | — |
| `409` | Sai trạng thái, hoặc `revision` lệch | Banner "Kế hoạch đã có bản mới…" + **Tải lại**; khóa nút tới khi tải lại | Không đổi |
| `422` | Body sai schema; `choice` ngoài `suggestions`; thiếu `confirmed_variants` | Thiếu biến thể → tô đỏ thẻ chưa tick; còn lại → toast `message` | Không đổi |
| `500` / lỗi mạng | Lỗi không lường trước | Toast lỗi + giữ nguyên form / Gate để bấm lại | Không đổi |

## 5. Quyết định mặc định của frontend (đề xuất, nhóm có thể đổi)

| # | Câu hỏi | Mặc định |
|---|---|---|
| D1 | Request đồng bộ lâu (Planner, chạy query) thì UI làm gì? | Spinner trên nút + khóa mọi nút của ticket đó. Không có stepper (SSE là target, contract #1) |
| D2 | Cập nhật danh sách khi người khác đổi ticket? | **Polling** `GET /tickets` mỗi 10 s khi tab đang mở (TanStack Query `refetchInterval`), cộng refetch ngay sau mỗi mutation. Không SSE / websocket |
| D3 | 2 Analyst cùng mở 1 ticket? | Không khóa (`assigned_analyst = null`). Người bấm sau gặp `409` → banner + Tải lại (ui-flow 6.2) |
| D4 | Ticket bị `403` có ẩn khỏi hàng đợi không? | **Không** ẩn. Hiện 🔒 sau lần đầu bị `403` (nhớ trong state client theo `X-User`), để biết ticket đó chờ người khác |
| D5 | Revise / Reject cần nhập gì? | Ô tự do, **bắt buộc**, tối đa 1000 ký tự. Chip `too_broad` chỉ **điền sẵn** vào ô Revise, không tự gửi |
| D5a | Revise bị `422` (feedback mơ hồ / ngoài phạm vi)? | **Giữ dialog mở** + chữ đã gõ, hiện `error.message` và chip `suggestions` trong dialog (chip chỉ điền sẵn). Plan / draft đang hiển thị giữ nguyên, vẫn duyệt được. Gate 2 `needs_clarification` luôn có 3 chip cố định (`REPORT_REVISE_SUGGESTIONS`) |
| D5b | Gate 2 revise `200` thì màn nào? | Theo `ticket.status` trả về: `awaiting_report_review` → ở lại A2 với bản nháp mới (header "Bản nháp N", lời đã sửa bị thay); `awaiting_plan_approval` → tự sang A1, approve bằng `plan.revision` mới |
| D5c | Gate 2 gửi `report_revision`? | **Luôn gửi** `= draft_report.revision` ở approve / revise / reject để không duyệt nhầm draft cũ. `409` sau revise mà ticket không đổi = draft không tạo lại được (`checks.number = fail` / grain ≠ pass) → banner cảnh báo, **không** phải StaleBanner |
| D6 | Tick biến thể có giữ khi rời màn? | Không. State tick reset khi đổi ticket hoặc đổi `revision` |
| D7 | Sửa lời ở A2 rồi rời màn? | Cảnh báo "Bỏ thay đổi?" khi đổi ticket nếu ô đã sửa. Không lưu nháp |
| D8 | Gửi `edited_summary` khi nào? | Chỉ khi khác `summary_text` gốc (sau `trim`). `summary_text = null` → bắt buộc gửi |
| D9 | Manager có thấy `error.message` khi `failed`? | Không hiện message kỹ thuật, chỉ "Analyst đang xử lý lỗi, bạn chưa cần làm gì" (contract mục 5: không lộ tên bảng) |
| D10 | Hiển thị số tiền | Bảng: triệu VND, 0–1 chữ số thập phân, tooltip số đầy đủ. ROAS: 1–2 chữ số thập phân kiểu VN (`6,5`). `null` → `—` |
| D11 | Sắp xếp hàng đợi | `priority = high` trước, rồi `created_at` cũ trước. **Cần A thêm `priority` vào `Ticket`** (contract mục 5 chưa có) |

## 6. Câu hỏi mở cho backend (chốt khi tích hợp)

1. `Ticket` chưa có field `priority` (contract mục 4 có ở `TicketCreate`, mục 5 thiếu ở `Ticket`) → không sắp hàng đợi được. Đề xuất thêm.
2. Analyst muốn biết trước ticket nào mình không mở được: `GET /tickets` có thể trả thêm `plan_domains` (không lộ SQL)? Nếu có thì D4 không cần chờ `403`.
3. `failed` có cần trả `error.message` khác nhau cho Manager và Analyst (contract mục 5 chỉ nói Manager nhận message chung chung)?
4. Field cờ "số tạm" (C10, MVP3) — chờ contract bổ sung tên.
5. `422` chưa có `code` riêng để phân biệt "thiếu `confirmed_variants`" với lỗi schema khác. Frontend tạm dùng `missing_variant_confirmation` ([nextjs-design/05 mục 3](../nextjs-design/05-state-va-du-lieu.md#3-xử-lý-lỗi-trong-mutation)); không có mã thì fallback: highlight mọi biến thể chưa tick.
6. Body `502` / timeout của BFF dùng `code: "bad_gateway"` (frontend tự đặt, không thuộc contract).
