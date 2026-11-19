# API Contract — MeshQuery AI (demo 21/11)

> **Draft — contract-first.** Đổi hướng 19/11: domain **Marketing + Sales (ROAS)**, flow **Ticket → 2 cổng duyệt của Analyst**.
> Owner: A (FastAPI). Cập nhật: 2026-11-19.
> 2 TODO (hỏi lại ai, grain) **đã chốt 19/11** → mục 1 #13, #14.
> Chưa đồng bộ code: `src/models/schemas.py`, `src/api/routes.py` vẫn theo bản 17/11 (`/query`, `/decision`).
> Khi mâu thuẫn với code trong `src/`: code là source of truth, file này phải cập nhật theo.

---

## 0. Flow tổng quát

```
Manager ──POST /tickets──▶ Ticket
                            │  Planner chọn SQL mẫu đã duyệt trong ngân hàng SQL (+ điền params)
                            ▼
                         QueryPlan ──(1 PreparedQuery / domain; syntax + EXPLAIN chạy trước Gate 1)
                            │  vào hàng đợi Analyst
              ┌─────────────┴─────────────┐
              │ Gate 1 — Analyst duyệt    │  RBAC theo X-User khi mở plan / quyết định
              │                           │  xem Plan + SQL; biến thể (LLM chỉnh SQL mẫu) bắt buộc duyệt
              └─────────────┬─────────────┘
                            ▼ approve → chạy
                  DomainResult (1 / domain) ──▶ EvidenceBundle (join period × campaign_id + tính ROAS bằng code + check)
                            ▼
                       DraftReport
              ┌─────────────┴─────────────┐
              │ Gate 2 — Analyst duyệt    │  xem số liệu + lời diễn giải
              └─────────────┬─────────────┘
                            ▼ approve
                     PublishedReport ──▶ Manager đọc
```

---

## 1. Quyết định đã chốt

| # | Quyết định | Ghi chú |
|---|------------|---------|
| 1 | Demo dùng **REST đồng bộ** | SSE để **sau demo** (giữ từ 17/11) |
| 2 | Domain demo: **`marketing`** (chi phí quảng cáo) + **`sales`** (doanh thu), **cả 2 đều Postgres** | Thay `car_sales` / `ride_hailing`. Câu hỏi chính: **ROAS** = `revenue / ad_spend` |
| 3 | Đầu vào là **Ticket** do Manager gửi, không phải chat tự do | Thay `POST /query`. Manager không thấy plan / SQL, chỉ thấy trạng thái ticket + `PublishedReport` |
| 4 | Planner **chọn SQL mẫu đã duyệt** trong ngân hàng SQL (`template_id` + version), chỉ điền `params` | Không sinh SQL tự do. LLM chỉ được chỉnh từ mẫu → thành **biến thể** (#6) |
| 5 | **Analyst được xem SQL** ở Gate 1 | **Bỏ** quyết định 17/11 "duyệt plan bằng lời, không có `sql`". Lý do: Analyst là người dùng tool chính (bottleneck), cần thấy SQL để duyệt nhanh và chịu trách nhiệm |
| 6 | `QueryPlan.status` có trạng thái riêng cho **biến thể**: `awaiting_variant_approval` | Biến thể = LLM đổi **cấu trúc** SQL mẫu vì mẫu không có tham số cho yêu cầu đó (vd thêm ngưỡng `o.net_amount >= 500000`). **Không** phải biến thể (`kind = template`): chỉ điền tham số của mẫu (`grain`, `period_*`, `channels`), hoặc việc code làm được (vd `compare_period`: chạy mẫu cho từng kỳ rồi code so sánh). **Bắt buộc** Analyst duyệt từng biến thể, UI hiện `diff_from_template`; không được duyệt hàng loạt |
| 7 | **2 cổng duyệt**, đều do Analyst: Gate 1 (Plan + SQL, trước khi chạy) · Gate 2 (kết quả, trước khi publish) | Không qua Gate 2 thì Manager không thấy số liệu |
| 8 | Validator **syntax/AST → `EXPLAIN`** chạy **trước Gate 1** (lúc tạo ticket) | Analyst chỉ thấy SQL đã hợp lệ + `est_cost`. **RBAC không chạy ở bước này**: lúc tạo ticket chưa biết Analyst nào sẽ mở (#15) |
| 9 | **ROAS là chỉ số liên domain duy nhất được phép**, tính bằng **code** (DuckDB aggregator), không phải LLM | Thay quyết định 17/11 "không có field tổng liên domain". Điều kiện: 2 domain cùng `currency`, cùng grain `period × campaign_id` (#16); lệch → `grain_error` |
| 10 | `QueryPlan.revision` tăng mỗi lần Planner sửa plan; mọi decision phải gửi kèm `revision` | Lệch `revision` (Analyst duyệt bản cũ) → `409` |
| 11 | Auth demo = header `X-Role: manager \| analyst` + `X-User` | **MOCK login**. Thiếu / sai → `401` |
| 12 | Prefix: `/api/v1` cho mọi endpoint, **trừ** `GET /health` (ở root) | Khớp `src/main.py`: `include_router(..., prefix="/api/v1")` và `@app.get("/health")` |
| 13 | Ticket mơ hồ (`needs_clarification`) → **hỏi lại Manager**, kèm danh sách lựa chọn (`error.suggestions`) | Chốt 19/11. Chỉ người hỏi biết ý định; chọn chip cho nhanh, đỡ phải chờ Analyst. Manager trả lời qua `POST /tickets/{id}/clarification` |
| 14 | Grain là **tham số** `week \| month`, mặc định **`month`** | Chốt 19/11. Câu demo hỏi theo tháng. `period`: `month` → `YYYY-MM`, `week` → ISO week `YYYY-Www` (vd `2026-W43`). SQL mẫu trong ngân hàng nhận `grain` làm param, không tách 2 mẫu |
| 15 | **RBAC kiểm theo `X-User`** của Analyst ở `GET /plan`, `POST /plan/decision` **và `POST /report/decision`** | Không được cấp ≥ 1 domain trong `QueryPlan.domains` → HTTP **`403`** + `Error{code: forbidden, denied_domains}`, ghi audit log. **Ticket không đổi trạng thái** (vẫn `awaiting_plan_approval` / `awaiting_report_review`), ở lại hàng đợi cho Analyst khác. Gate 2 cũng check vì `DraftReport` chứa số liệu mọi domain trong plan |
| 16 | Ghép 2 domain theo **`period × campaign_id`** (chốt với B) | `channel`, `campaign_name` lấy từ bảng `marketing.campaigns` (không phải key join). Left join từ Marketing: dòng Sales có `campaign_id` không có spend trong kỳ (vd organic) không vào ROAS. Ngược lại, campaign **có spend nhưng không có đơn** → `revenue = 0`, `roas = 0` (`COALESCE(revenue, 0)` sau left join); chỉ `ad_spend = 0` mới ra `roas = null` |
| 17 | `revenue` (Sales) = `SUM((net_amount − refunds) × order_attribution.credit_weight)`, attribution **Linear** | `credit_weight` theo Linear: mỗi campaign chạm đơn được `1/n`, tổng weight của 1 đơn = 1. Refund cộng dồn theo `order_id` **trước** khi join (tránh nhân dòng), tính vào kỳ của `order_date` |

### User mock

| `X-Role` | `X-User` | Domain được cấp | Dùng để demo |
|----------|----------|-----------------|--------------|
| `manager` | `mgr_01` | — (không chạm DB) | Gửi ticket, đọc `PublishedReport` của ticket mình tạo |
| `analyst` | `ana_all` | `marketing`, `sales` | Duyệt Gate 1 + Gate 2 → `published` |
| `analyst` | `ana_mkt` | chỉ `marketing` | Mở plan ROAS → `403 forbidden` (thiếu `sales`); ticket vẫn trong hàng đợi, `ana_all` duyệt được |

---

## 2. Endpoints

| Method | Path | Role | Body | Response | Ghi chú |
|--------|------|------|------|----------|---------|
| `GET` | `/health` | — | — | `HealthResponse` | Không cần header, không prefix |
| `POST` | `/api/v1/tickets` | `manager` | `TicketCreate` | `TicketView` | Tạo ticket; Planner chạy đồng bộ → trả ticket kèm trạng thái plan |
| `GET` | `/api/v1/tickets` | `manager` · `analyst` | query `?status=` | `TicketView[]` | `manager`: chỉ ticket có `created_by = X-User` (danh sách ở M1) · `analyst`: hàng đợi việc (mọi ticket). Lọc theo `Ticket.status`; field theo mục 5 › Quyền xem |
| `GET` | `/api/v1/tickets/{ticket_id}` | `manager` (ticket của mình) · `analyst` | — | `TicketView` | Manager chỉ thấy field theo mục 5 › Quyền xem |
| `POST` | `/api/v1/tickets/{ticket_id}/clarification` | `manager` (ticket của mình) | `ClarificationAnswer` | `TicketView` | Trả lời câu hỏi lại khi `needs_clarification` → Planner chạy lại (đồng bộ) |
| `GET` | `/api/v1/tickets/{ticket_id}/plan` | `analyst` | — | `QueryPlan` | Plan hiện tại (revision mới nhất) + `PreparedQuery[]` có SQL. **Check RBAC** (mục 1 #15) |
| `POST` | `/api/v1/tickets/{ticket_id}/plan/decision` | `analyst` | `PlanDecision` | `TicketView` | **Gate 1.** **Check RBAC** lại (mục 1 #15). `approve` → chạy query → trả `DraftReport` (đồng bộ) |
| `POST` | `/api/v1/tickets/{ticket_id}/report/decision` | `analyst` | `ReportDecision` | `TicketView` | **Gate 2.** **Check RBAC** (mục 1 #15). `approve` → `PublishedReport` |

> **Đã bỏ** so với bản 17/11: `POST /query`, `POST /query/{session_id}/decision`, `GET /catalog`.
> `POST /chat`, `/chat/resume` (template) vẫn **deprecated**, xóa khi B thay graph.

### HTTP status code

> Trạng thái nghiệp vụ (kể cả `too_broad`, `grain_error`…) trả **`200`** + `status` trong body. HTTP 4xx/5xx chỉ cho lỗi tầng API.
> Ngoại lệ: RBAC domain là quyền **của người xem**, không phải trạng thái ticket → trả **`403`** (mục 1 #15).

| Code | Khi nào |
|------|---------|
| `200` | Request hợp lệ (cả `POST /tickets`) |
| `401` | Thiếu / sai `X-Role` hoặc `X-User` |
| `403` | Sai role cho endpoint (vd `manager` gọi `/plan`); hoặc Analyst không được cấp đủ domain của plan ở `/plan`, `/plan/decision`, `/report/decision` (body `Error{code: forbidden, denied_domains}`). Riêng `manager` xem ticket của người khác → trả **`404`** (không lộ ticket tồn tại) |
| `404` | `ticket_id` không tồn tại |
| `409` | Decision sai trạng thái (vd Gate 2 khi chưa có `DraftReport`; `/clarification` khi ticket không ở `needs_clarification`; `/plan/decision` với `action = approve` khi ticket `failed`); hoặc `revision` trong body ≠ revision hiện tại |
| `422` | Body sai schema (Pydantic); `ClarificationAnswer.choice` không thuộc `error.suggestions` |
| `500` | Lỗi không lường trước; SQL mẫu trong ngân hàng không parse được (bug của nhóm) |

---

## 3. Trạng thái

### `Ticket.status` (vòng đời ticket — Manager thấy field này)

| `status` | Sau endpoint | Ý nghĩa | Bước tiếp |
|----------|--------------|---------|-----------|
| `needs_clarification` | `POST /tickets` · `/clarification` (vẫn mơ hồ) | Câu hỏi mơ hồ (thiếu kỳ, thiếu kênh…). `error.suggestions` = danh sách lựa chọn cho Manager | Manager → `/clarification` |
| `unsupported` | `POST /tickets` | Không khớp mẫu nào trong ngân hàng SQL, hoặc guardrail chặn ghi/xóa | Kết thúc |
| `awaiting_plan_approval` | `POST /tickets` · `/clarification` | Có `QueryPlan` chờ Gate 1 (xem `QueryPlan.status`). Analyst bị RBAC chặn (`403`) **không** đổi trạng thái này | Analyst đủ quyền → `/plan/decision` |
| `awaiting_report_review` | `/plan/decision` (approve) | Đã chạy, có `DraftReport` chờ Gate 2. Analyst bị RBAC chặn (`403`) **không** đổi trạng thái này | Analyst đủ quyền → `/report/decision` |
| `published` | `/report/decision` (approve) | Có `PublishedReport` | Manager đọc |
| `rejected` | `/plan/decision` hoặc `/report/decision` (reject) | Analyst từ chối; lý do nằm ở **`ticket.feedback`** cho Manager | Kết thúc |
| `failed` | `/plan/decision` (approve) | Chạy lỗi: `source_error` / `grain_error` (xem `error.code`). `too_broad` là `QueryPlan.status` trước Gate 1, `forbidden` là HTTP `403` → không thuộc `failed` | Analyst gọi `/plan/decision` **chỉ với** `revise` (revision mới, quay lại Gate 1) hoặc `reject` (`ticket.feedback`); `approve` → `409` |

### `QueryPlan.status`

| `status` | Ý nghĩa | UI Gate 1 |
|----------|---------|-----------|
| `awaiting_approval` | Mọi `PreparedQuery` là **mẫu nguyên bản** (`kind = template`), chỉ khác `params` | Hiện SQL + params, nút Approve / Revise / Reject |
| `awaiting_variant_approval` | Có **≥ 1** `PreparedQuery` là **biến thể** (`kind = variant`): LLM đã chỉnh SQL từ mẫu | **Bắt buộc** xem từng biến thể: hiện `diff_from_template`, Analyst tick xác nhận từng query rồi mới Approve được |
| `too_broad` | `EXPLAIN` vượt ngưỡng | Revise (thu hẹp kỳ / kênh) hoặc Reject |
| `approved` | Đã qua Gate 1 | — (đã chạy) |
| `rejected` | Analyst reject | — |
| `superseded` | Đã có revision mới hơn (sau `revise`) | Chỉ đọc |

> `QueryPlan.status` **không có** `forbidden`: plan gắn với ticket, còn RBAC phụ thuộc người mở → trả HTTP `403` (mục 1 #15).

> **Thứ tự Validator (trước Gate 1, lúc tạo ticket):** syntax/AST → `EXPLAIN`. Fail bước nào dừng ở bước đó:
> - SQL **mẫu** không parse được → HTTP `500` (bug ngân hàng SQL). SQL **biến thể** không parse được → Planner retry ≤ k, hết thì rơi về mẫu gốc (`kind = template`)
> - AST không phải đúng 1 `SELECT` read-only → ticket `unsupported`, `error.code = write_not_allowed`
> - `EXPLAIN` vượt ngưỡng → plan `too_broad`
>
> **RBAC** chạy riêng, theo `X-User`, ở `GET /plan` và `POST /plan/decision` (2 lần: plan có thể đã đổi revision giữa lúc mở và lúc bấm), và ở `POST /report/decision` (Gate 2).

---

## 4. Request models

### `TicketCreate`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `question` | `string` (1–2000) | ✅ | D (Manager nhập) | Tiếng Việt, vd "ROAS tháng 10/2026 theo từng kênh?" |
| `grain` | `"week" \| "month"` | optional | D (dropdown) | Mặc định `month` (mục 1 #14). Planner vẫn có thể suy ra từ câu hỏi ("tuần trước") |
| `period_hint` | `string \| null` | optional | D | Gợi ý kỳ nếu form có chọn; format theo `grain`: `"2026-10"` hoặc `"2026-W43"` |
| `priority` | `"normal" \| "high"` | optional | D | Mặc định `normal`; chỉ để sắp hàng đợi Analyst |

### `ClarificationAnswer` (Manager trả lời câu hỏi lại)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `choice` | `string` | ✅ | Phải là 1 phần tử của `error.suggestions` lần trước, sai → `422` |

> Planner ghép `question` gốc + `choice` rồi chạy lại. Vẫn mơ hồ → trả `needs_clarification` với lựa chọn mới.

### `PlanDecision` (Gate 1)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → Planner tạo revision mới (cũ thành `superseded`), quay lại Gate 1. Ticket `failed`: chỉ nhận `revise` / `reject` (lý do vào `ticket.feedback`); `approve` → `409` (plan đã chạy lỗi, phải sửa plan trước) |
| `revision` | `int` | ✅ | Phải = `QueryPlan.revision` hiện tại, sai → `409` |
| `confirmed_variants` | `string[]` (`query_id`) | bắt buộc khi plan `awaiting_variant_approval` + `approve` | Phải chứa **đủ** mọi `query_id` có `kind = variant`, thiếu → `422` |
| `feedback` | `string` | bắt buộc khi `revise` / `reject` | `revise`: gửi cho Planner · `reject`: lưu vào `Ticket.feedback` cho Manager |

### `ReportDecision` (Gate 2)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → quay lại Planner (revision mới, qua Gate 1 lại) |
| `revision` | `int` | ✅ | Revision của plan đã sinh ra `DraftReport` |
| `feedback` | `string` | bắt buộc khi `revise` / `reject` | `reject`: lưu vào `Ticket.feedback` cho Manager |
| `edited_summary` | `string` | optional | Analyst sửa lời diễn giải trước khi publish; **không** sửa được số |

---

## 5. Response models — chuỗi dữ liệu

`Ticket → QueryPlan → PreparedQuery → DomainResult → EvidenceBundle → DraftReport → PublishedReport`

### `TicketView` (response chung của `/tickets*` và 2 decision)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `ticket` | `Ticket` | ✅ | |
| `plan` | `QueryPlan \| null` | optional | **Chỉ analyst** |
| `draft_report` | `DraftReport \| null` | optional | **Chỉ analyst**, khi `awaiting_report_review` |
| `published_report` | `PublishedReport \| null` | optional | Khi `published` |
| `error` | `Error \| null` | optional | |

> **Quyền xem:** `manager` chỉ nhận `ticket`, `published_report`, `error` (`error.message` chung chung, không lộ SQL / tên bảng; **có** `error.suggestions` khi `needs_clarification`). Field còn lại = `null`.
> Ở `GET /tickets`, `manager` chỉ nhận ticket có `created_by = X-User` (lọc ở server, không phải UI); ticket người khác không có trong danh sách.
> `analyst` không được cấp đủ domain của plan (mục 1 #15): `GET /tickets`, `GET /tickets/{id}` vẫn trả `ticket` (để thấy hàng đợi) nhưng `plan` = `draft_report` = `null` — không lộ SQL / số liệu qua đường này.

### `Ticket`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `ticket_id` | `string` (uuid) | ✅ | A | = LangGraph `thread_id` |
| `created_by` | `string` | ✅ | A (từ `X-User`) | |
| `question` | `string` | ✅ | D | |
| `status` | enum (mục 3) | ✅ | A (map từ state của B) | |
| `assigned_analyst` | `string \| null` | optional | A | Demo: `null` = ai trong hàng đợi cũng nhận được |
| `feedback` | `string \| null` | optional | A (từ `PlanDecision` / `ReportDecision`) | Lý do Analyst reject; **chỉ có khi `status = rejected`**, Manager thấy được |
| `created_at` / `updated_at` | `string` ISO-8601 | ✅ | A | |

### `QueryPlan`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `status` | enum (mục 3) | ✅ | B (planner + validator) | |
| `revision` | `int` ≥ 1 | ✅ | B | Tăng mỗi lần `revise` |
| `domains` | `("marketing" \| "sales")[]` | ✅ | B | ROAS cần cả 2 |
| `metrics` | `string[]` | ✅ | B | vd `["ad_spend", "revenue", "roas"]`; metric dẫn xuất (`roas`) ghi rõ trong `operations` |
| `operations` | `Operation[]` | ✅ | B | Các bước xử lý sau khi query, theo thứ tự, vd `aggregate` → `join` → `ratio` |
| `params` | `PlanParams` | ✅ | B | Tham số chung bind vào mọi `PreparedQuery` |
| `summary` | `string` | ✅ | B (template) | Tóm tắt plan bằng lời, hiện đầu màn Gate 1 |
| `queries` | `PreparedQuery[]` | ✅ | B | 1 phần tử / domain × kỳ (thường 1 kỳ; có `compare_period` → 2 kỳ) |

**`Operation`**: `{ "op": "aggregate" | "join" | "ratio" | "compare_period", "args": {…} }`
- vd `{"op": "join", "args": {"on": ["period", "campaign_id"], "how": "left"}}` (left từ Marketing, mục 1 #16) · `{"op": "ratio", "args": {"name": "roas", "num": "revenue", "den": "ad_spend"}}`
- `{"op": "compare_period", "args": {"base": "2026-09", "target": "2026-10", "metrics": ["roas"]}}` → **code xử lý**: Planner bind mẫu cho từng kỳ (mỗi kỳ 1 `PreparedQuery`, `kind = template`), executor chạy riêng, aggregator so sánh → `EvidenceBundle.comparisons`. **Không** tạo biến thể

**`PlanParams`**

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `grain` | `"week" \| "month"` | ✅ | Mặc định `month`. Quyết định format `period` (`YYYY-MM` / `YYYY-Www`) và biểu thức `GROUP BY` trong SQL mẫu |
| `period_start` / `period_end` | `string` `YYYY-MM-DD` | ✅ | Kỳ chính (target), nửa mở `[start, end)`. Tham số của mẫu |
| `compare_start` / `compare_end` | `string` `YYYY-MM-DD` | chỉ khi có `compare_period` | Kỳ so sánh (base), nửa mở. Bind vào **cùng mẫu** như kỳ chính (thay `period_start/end`) → thêm 1 `PreparedQuery` / domain, vẫn `kind = template` |
| `channels` | `string[] \| null` | optional | **Tham số của mẫu** (bind sẵn, đổi kênh không tạo biến thể). `null` = mọi kênh. Lọc qua `marketing.campaigns.channel` trong query Marketing; Sales tự rơi theo khi left join |
| `attribution` | `"linear"` | ✅ | Demo chỉ Linear (mục 1 #17) |
| `currency` | `string` | ✅ | vd `"VND"`; 2 domain phải trùng (mục 1 #9) |

### `PreparedQuery`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `query_id` | `string` | ✅ | B | vd `"q_mkt_1"` |
| `domain` | `"marketing" \| "sales"` | ✅ | B | |
| `period` | `string` (`YYYY-MM` / `YYYY-Www`) | ✅ | B | Kỳ query này lấy. Có `compare_period` → mỗi domain 2 query (kỳ chính + kỳ so sánh) |
| `source` | `"postgres"` | ✅ | B (từ catalog) | Cả 2 domain đều Postgres (mục 1 #2); giữ field để sau thêm nguồn khác |
| `template_id` / `template_version` | `string` / `int` | ✅ | B (ngân hàng SQL) | Mẫu gốc đã duyệt |
| `kind` | `"template" \| "variant"` | ✅ | B | `variant` = LLM đã chỉnh SQL mẫu |
| `sql` | `string` | ✅ | B | SQL cuối cùng sẽ chạy (đã bind `params`), **Analyst xem được** |
| `diff_from_template` | `string \| null` | bắt buộc khi `variant` | B (code, unified diff) | `null` khi `template` |
| `variant_reason` | `string \| null` | bắt buộc khi `variant` | B (LLM) | Vì sao phải chỉnh mẫu, vd "Ticket chỉ tính đơn từ 500k; mẫu không có tham số ngưỡng" |
| `est_cost` | `{rows_scanned: int}` | ✅ | B (validator, `EXPLAIN`) | |

### `DomainResult` (nội bộ + Analyst xem trong `EvidenceBundle`)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `query_id` / `domain` | `string` | ✅ | B (executor) | |
| `status` | `"ok" \| "source_error"` | ✅ | B | |
| `columns` | `string[]` | ✅ | B | |
| `rows` | `any[][]` | ✅ | B | `rows[i][j]` ứng với `columns[j]` |
| `elapsed_ms` | `int` | ✅ | B | |

### `EvidenceBundle`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `plan_revision` | `int` | ✅ | B | Truy ngược plan đã chạy |
| `domain_results` | `DomainResult[]` | ✅ | B | Bảng thô từng domain, không join |
| `rows` | `EvidenceRow[]` | ✅ | B (DuckDB aggregator, **code**) | Sau `join` + `ratio`; `[]` khi `grain_error`. Có `compare_period` → gồm dòng của **cả 2 kỳ** |
| `comparisons` | `Comparison[]` | optional | B (**code**, không phải LLM) | Chỉ khi plan có `compare_period` |
| `checks` | `{grain: "pass" \| "fail", number: "pass" \| "fail" \| "skipped"}` | ✅ | B | `number` = số trong lời diễn giải khớp `rows` |

**`EvidenceRow`**: `{ "period": "2026-10", "campaign_id": "fb_1024", "campaign_name": "FB Q4 Retarget", "channel": "facebook", "ad_spend": 300000000, "revenue": 1350000000, "roas": 4.5, "currency": "VND" }`
- 1 dòng = 1 `period` × 1 `campaign_id` (key join); `campaign_name`, `channel` từ `marketing.campaigns`
- `period` theo `params.grain`: `"2026-10"` (month) hoặc `"2026-W43"` (week)
- `revenue` theo định nghĩa mục 1 #17
- `roas = revenue / ad_spend` làm tròn 2 chữ số
- Campaign có spend nhưng **không có đơn** (left join không khớp) → `revenue = 0` (`COALESCE`), `roas = 0`
- **Chỉ** `ad_spend = 0` mới ra `roas = null` (không chia cho 0)

**`Comparison`**: `{ "campaign_id": "fb_1024", "metric": "roas", "base_period": "2026-09", "target_period": "2026-10", "base_value": 4.0, "target_value": 4.5, "diff": 0.5 }`
- `diff = target_value − base_value`, tính bằng **code**; `summary_text` chỉ diễn giải lại, số phải khớp (Number check)
- Campaign không có dòng ở 1 kỳ (vd mới chạy tháng 10) → value kỳ đó = `null`, `diff = null`

### `DraftReport` (chờ Gate 2)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `report_id` | `string` | ✅ | B | |
| `summary_text` | `string \| null` | ✅ (nullable) | B (writer LLM) | `null` khi `checks.number = fail` → Analyst tự viết qua `edited_summary` |
| `evidence` | `EvidenceBundle` | ✅ | B | |

### `PublishedReport` (Manager đọc)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `report_id` | `string` | ✅ | B | = `DraftReport.report_id` |
| `summary_text` | `string` | ✅ | B / Analyst | Bản cuối (đã áp `edited_summary` nếu có) |
| `rows` | `EvidenceRow[]` | ✅ | B | Copy từ evidence, **đóng băng** |
| `comparisons` | `Comparison[]` | optional | B | Copy từ evidence khi có `compare_period` |
| `sources` | `{domain, tables: string[], metric_definition, template_id}[]` | ✅ | B (catalog) | `tables` là mảng vì 1 query đọc nhiều bảng (vd Sales: `orders`, `refunds`, `order_attribution`). **Không có `sql`** (Manager không cần) |
| `approved_by` / `published_at` | `string` | ✅ | A | Audit |

### `Error` / `HealthResponse`

| Model | Field | Type | Bắt buộc | Ghi chú |
|-------|-------|------|----------|---------|
| `Error` | `code` | `string` | ✅ | `needs_clarification`, `unsupported`, `write_not_allowed`, `forbidden`, `too_broad`, `source_error`, `grain_error` |
| | `message` | `string` | ✅ | Tiếng Việt, hiện thẳng lên UI |
| | `suggestions` | `string[]` | optional | Chip lựa chọn (`needs_clarification`, `too_broad`) |
| | `denied_domains` | `string[]` | optional | Chỉ cho `forbidden` (body của HTTP `403`) |
| `HealthResponse` | `status` | `"ok"` | ✅ | Giữ như `src/main.py` hiện tại |

---

## 6. Ví dụ JSON — ROAS tháng 10/2026 theo campaign, chỉ đơn từ 500k

> Số liệu là **placeholder — chờ C chốt seed + ngân hàng SQL**. Bảng minh họa (Postgres):
> `marketing.ad_spend(spend_date, campaign_id, spend)` · `marketing.campaigns(campaign_id, campaign_name, channel)` ·
> `sales.orders(order_id, order_date, order_status, net_amount)` · `sales.refunds(order_id, refund_amount)` ·
> `sales.order_attribution(order_id, campaign_id, credit_weight)`.

**① Manager tạo ticket**

```http
POST /api/v1/tickets
X-Role: manager
X-User: mgr_01
```
```json
{ "question": "ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên" }
```

**② Response cho Manager** (không thấy plan):

```json
{
  "ticket": { "ticket_id": "7a2b...0001", "created_by": "mgr_01", "status": "awaiting_plan_approval", "...": "..." },
  "plan": null, "draft_report": null, "published_report": null, "error": null
}
```

**③ Analyst mở plan** — `GET /api/v1/tickets/7a2b...0001/plan` với `X-User: ana_all` (RBAC pass).
Mẫu Sales **không có tham số ngưỡng** giá trị đơn → LLM thêm `AND o.net_amount >= 500000` → `q_sales_1` là **biến thể**.
Mẫu Marketing chỉ cần điền tham số → `kind = template`:

```json
{
  "status": "awaiting_variant_approval",
  "revision": 1,
  "domains": ["marketing", "sales"],
  "metrics": ["ad_spend", "revenue", "roas"],
  "operations": [
    { "op": "aggregate", "args": { "by": ["period", "campaign_id"] } },
    { "op": "join",      "args": { "on": ["period", "campaign_id"], "how": "left" } },
    { "op": "ratio",     "args": { "name": "roas", "num": "revenue", "den": "ad_spend" } }
  ],
  "params": { "grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01",
              "channels": null, "attribution": "linear", "currency": "VND" },
  "summary": "Lấy chi phí quảng cáo theo campaign (Marketing) và doanh thu đã trừ hoàn tiền, phân bổ Linear theo campaign (Sales), chỉ tính đơn có net_amount từ 500.000 VND, tháng 10/2026; ghép theo tháng × campaign rồi tính ROAS.",
  "queries": [
    {
      "query_id": "q_mkt_1", "domain": "marketing", "period": "2026-10", "source": "postgres",
      "template_id": "mkt_spend_by_campaign", "template_version": 3, "kind": "template",
      "sql": "SELECT to_char(s.spend_date, 'YYYY-MM') AS period, s.campaign_id, c.campaign_name, c.channel, SUM(s.spend) AS ad_spend FROM ad_spend s JOIN campaigns c ON c.campaign_id = s.campaign_id WHERE s.spend_date >= '2026-10-01' AND s.spend_date < '2026-11-01' GROUP BY 1, 2, 3, 4",
      "diff_from_template": null, "variant_reason": null,
      "est_cost": { "rows_scanned": 12400 }
    },
    {
      "query_id": "q_sales_1", "domain": "sales", "period": "2026-10", "source": "postgres",
      "template_id": "sales_revenue_by_campaign_linear", "template_version": 2, "kind": "variant",
      "sql": "SELECT to_char(o.order_date, 'YYYY-MM') AS period, a.campaign_id, SUM((o.net_amount - COALESCE(r.refund_amount, 0)) * a.credit_weight) AS revenue FROM orders o JOIN order_attribution a ON a.order_id = o.order_id LEFT JOIN (SELECT order_id, SUM(refund_amount) AS refund_amount FROM refunds GROUP BY order_id) r ON r.order_id = o.order_id WHERE o.order_status = 'paid' AND o.net_amount >= 500000 AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01' GROUP BY 1, 2",
      "diff_from_template": "  WHERE o.order_status = 'paid'\n+   AND o.net_amount >= 500000\n    AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01'",
      "variant_reason": "Ticket chỉ tính đơn từ 500k trở lên; mẫu gốc không có tham số ngưỡng giá trị đơn.",
      "est_cost": { "rows_scanned": 58210 }
    }
  ]
}
```

> Ngưỡng chỉ lọc **doanh thu**, `ad_spend` giữ nguyên toàn bộ → ROAS thấp hơn bình thường. Đây là lý do biến thể phải qua Analyst duyệt.

> **So sánh kỳ không phải biến thể** — vd "ROAS tháng 10 so với tháng 9 theo campaign": Planner bind **cùng 2 mẫu** cho từng kỳ →
> `queries` có 4 phần tử, đều `kind = template` (`q_mkt_1` / `q_sales_1` có `period = "2026-10"`, `q_mkt_2` / `q_sales_2` có `"2026-09"`),
> thêm op `compare_period`; code tính `EvidenceBundle.comparisons` (model `Comparison`, mục 5). Plan ở `awaiting_approval`.

**④ Gate 1 — Analyst approve** (phải xác nhận biến thể `q_sales_1`):

```http
POST /api/v1/tickets/7a2b...0001/plan/decision
X-Role: analyst
X-User: ana_all
```
```json
{ "action": "approve", "revision": 1, "confirmed_variants": ["q_sales_1"] }
```

→ `ticket.status = "awaiting_report_review"`, có `draft_report`:

```json
{
  "report_id": "rp_0001",
  "summary_text": "Tháng 10/2026, chỉ tính đơn từ 500k: FB Q4 Retarget đạt ROAS 3,5 (chi 300 triệu, thu 1,05 tỷ VND); Google Search Brand đạt 2,3 (chi 400 triệu, thu 920 triệu); FB Prospecting chi 200 triệu nhưng chưa có đơn nào đạt ngưỡng (ROAS 0).",
  "evidence": {
    "plan_revision": 1,
    "domain_results": [ { "query_id": "q_mkt_1", "...": "bảng thô" }, { "query_id": "q_sales_1", "...": "bảng thô" } ],
    "rows": [
      { "period": "2026-10", "campaign_id": "fb_1024", "campaign_name": "FB Q4 Retarget",      "channel": "facebook", "ad_spend": 300000000, "revenue": 1050000000, "roas": 3.5, "currency": "VND" },
      { "period": "2026-10", "campaign_id": "gg_2031", "campaign_name": "Google Search Brand", "channel": "google",   "ad_spend": 400000000, "revenue": 920000000,  "roas": 2.3, "currency": "VND" },
      { "period": "2026-10", "campaign_id": "fb_1031", "campaign_name": "FB Prospecting",      "channel": "facebook", "ad_spend": 200000000, "revenue": 0,          "roas": 0,   "currency": "VND" }
    ],
    "checks": { "grain": "pass", "number": "pass" }
  }
}
```

**⑤ Gate 2 — Analyst approve** → `POST /api/v1/tickets/7a2b...0001/report/decision`:

```json
{ "action": "approve", "revision": 1 }
```

→ `ticket.status = "published"`, Manager `GET /tickets/7a2b...0001` thấy:

```json
{
  "report_id": "rp_0001",
  "summary_text": "Tháng 10/2026, chỉ tính đơn từ 500k: FB Q4 Retarget đạt ROAS 3,5 ...",
  "rows": [ "...như evidence.rows..." ],
  "sources": [
    { "domain": "marketing", "tables": ["marketing.ad_spend", "marketing.campaigns"],
      "metric_definition": "Tổng spend theo ngày chi, theo campaign", "template_id": "mkt_spend_by_campaign" },
    { "domain": "sales", "tables": ["sales.orders", "sales.refunds", "sales.order_attribution"],
      "metric_definition": "Tổng (net_amount − refund) × credit_weight (Linear) của đơn đã thanh toán, chỉ đơn net_amount ≥ 500.000 (biến thể)", "template_id": "sales_revenue_by_campaign_linear" }
  ],
  "approved_by": "ana_all",
  "published_at": "2026-11-21T09:30:00+07:00"
}
```

---

## 7. Ví dụ lỗi ngắn

**RBAC chặn** — `ana_mkt` mở plan ROAS (`GET /tickets/{id}/plan`) → HTTP **`403`**:

```json
{ "code": "forbidden", "message": "Bạn chưa được cấp quyền domain Sales. Ticket vẫn trong hàng đợi cho Analyst khác.",
  "denied_domains": ["sales"] }
```

→ Ticket vẫn `awaiting_plan_approval`; `ana_all` mở lại bình thường (mục 6 bước ③).

**`rejected`** — Analyst reject ở Gate 1 với `{ "action": "reject", "revision": 1, "feedback": "Campaign Google chưa gắn UTM đủ, số chưa đáng tin." }`. Manager thấy:

```json
{ "ticket": { "status": "rejected", "feedback": "Campaign Google chưa gắn UTM đủ, số chưa đáng tin.", "...": "..." },
  "plan": null, "draft_report": null, "published_report": null, "error": null }
```

**Ticket `needs_clarification`** — Manager hỏi "ROAS dạo này thế nào?":

```json
{ "ticket": { "status": "needs_clarification", "...": "..." },
  "error": { "code": "needs_clarification", "message": "Bạn muốn xem kỳ nào?",
             "suggestions": ["Tháng 10/2026", "Quý 3/2026"] } }
```

→ Manager chọn chip — `POST /api/v1/tickets/{id}/clarification` (`X-Role: manager`):

```json
{ "choice": "Tháng 10/2026" }
```

→ Planner chạy lại, response `ticket.status = "awaiting_plan_approval"` (như mục 6 bước ②).

---

## 8. Mapping từ bản 17/11

| Bản 17/11 | Bản 19/11 |
|-----------|-----------|
| `POST /query` | `POST /tickets` |
| `POST /query/{session_id}/decision` | `POST /tickets/{id}/plan/decision` (Gate 1) + `/report/decision` (Gate 2) |
| `session_id` | `ticket_id` (vẫn = `thread_id`) |
| `Plan` + `SubQuery` (bằng lời, không SQL) | `QueryPlan` + `PreparedQuery` (có `sql`, `kind`, `diff_from_template`) |
| `Result` | `DraftReport` (trước Gate 2) / `PublishedReport` (sau Gate 2) |
| `Result.raw_by_domain` | `EvidenceBundle.domain_results` |
| Validator sau Approve; `too_broad` ở `/decision` | syntax + `EXPLAIN` trước Gate 1; `too_broad` là `QueryPlan.status` |
| RBAC ở Planner (`POST /query`) → status `forbidden` | RBAC theo `X-User` ở `GET /plan`, `/plan/decision`, `/report/decision` → HTTP `403`, ticket ở lại hàng đợi |
| Join `month × region_code` | Join `period × campaign_id` |
| `X-Role: user \| domain_owner` | `X-Role: manager \| analyst` |

---

## 9. Câu hỏi mở / TODO

| # | Câu hỏi | Hỏi ai | Trạng thái |
|---|---------|--------|------------|
| TODO-1 | Ticket mơ hồ hỏi lại ai? | Cả nhóm | ✅ **Chốt 19/11:** hỏi lại **Manager** kèm lựa chọn → `POST /tickets/{id}/clarification` (mục 1 #13) |
| TODO-2 | Grain tuần hay tháng? | B + C | ✅ **Chốt 19/11:** tham số `week \| month`, mặc định `month` (mục 1 #14) |
| 3 | Danh sách metric chính thức (`ad_spend`, `revenue`, `roas`), bảng, cột, ngưỡng `EXPLAIN` | B + C | Tên trong file này là tạm |
