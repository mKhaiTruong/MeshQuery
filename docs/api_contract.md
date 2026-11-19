# API Contract — MeshQuery AI (demo 21/11)

> **Draft — contract-first.** Đổi hướng 19/11: domain **Marketing + Sales (ROAS)**, flow **Ticket → 2 cổng duyệt của Analyst**.
> Owner: A (FastAPI). Cập nhật: 2026-11-19.
> 2 TODO (hỏi lại ai, grain) **đã chốt 19/11** → mục 1 #13, #14.
> Chưa đồng bộ code: `src/api/schemas.py`, `src/api/routes.py` vẫn theo bản 17/11 (`/query`, `/decision`).
> Khi mâu thuẫn với code trong `src/`: code là source of truth, file này phải cập nhật theo.

---

## 0. Flow tổng quát

```
Manager ──POST /tickets──▶ Ticket
                            │  Planner chọn SQL mẫu đã duyệt trong ngân hàng SQL (+ điền params)
                            ▼
                         QueryPlan ──(1 PreparedQuery / domain, Validator chạy trước Gate 1)
                            │
              ┌─────────────┴─────────────┐
              │ Gate 1 — Analyst duyệt    │  xem Plan + SQL; biến thể (LLM chỉnh SQL mẫu) bắt buộc duyệt
              └─────────────┬─────────────┘
                            ▼ approve → chạy
                  DomainResult (1 / domain) ──▶ EvidenceBundle (join + tính ROAS bằng code + check)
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
| 2 | Domain demo: **`marketing`** (chi phí quảng cáo) + **`sales`** (doanh thu) | Thay `car_sales` / `ride_hailing`. Câu hỏi chính: **ROAS** = `revenue / ad_spend` |
| 3 | Đầu vào là **Ticket** do Manager gửi, không phải chat tự do | Thay `POST /query`. Manager không thấy plan / SQL, chỉ thấy trạng thái ticket + `PublishedReport` |
| 4 | Planner **chọn SQL mẫu đã duyệt** trong ngân hàng SQL (`template_id` + version), chỉ điền `params` | Không sinh SQL tự do. LLM chỉ được chỉnh từ mẫu → thành **biến thể** (#6) |
| 5 | **Analyst được xem SQL** ở Gate 1 | **Bỏ** quyết định 17/11 "duyệt plan bằng lời, không có `sql`". Lý do: Analyst là người dùng tool chính (bottleneck), cần thấy SQL để duyệt nhanh và chịu trách nhiệm |
| 6 | `QueryPlan.status` có trạng thái riêng cho **biến thể**: `awaiting_variant_approval` | Biến thể = SQL do LLM chỉnh từ mẫu. **Bắt buộc** Analyst duyệt từng biến thể, UI hiện `diff_from_template`; không được duyệt hàng loạt |
| 7 | **2 cổng duyệt**, đều do Analyst: Gate 1 (Plan + SQL, trước khi chạy) · Gate 2 (kết quả, trước khi publish) | Không qua Gate 2 thì Manager không thấy số liệu |
| 8 | Validator (syntax/AST → RBAC → `EXPLAIN`) chạy **trước Gate 1** | Analyst chỉ thấy SQL đã hợp lệ + `est_cost`. Vì giờ SQL có sẵn trước khi duyệt (#4, #5), không cần đợi Approve mới validate như bản 17/11 |
| 9 | **ROAS là chỉ số liên domain duy nhất được phép**, tính bằng **code** (DuckDB aggregator), không phải LLM | Thay quyết định 17/11 "không có field tổng liên domain". Điều kiện: 2 domain cùng `currency`, cùng grain; lệch → `grain_error` |
| 10 | `QueryPlan.revision` tăng mỗi lần Planner sửa plan; mọi decision phải gửi kèm `revision` | Lệch `revision` (Analyst duyệt bản cũ) → `409` |
| 11 | Auth demo = header `X-Role: manager \| analyst` + `X-User` | **MOCK login**. Thiếu / sai → `401` |
| 12 | Prefix: `/api/v1` cho mọi endpoint, **trừ** `GET /health` (ở root) | Khớp `src/main.py`: `include_router(..., prefix="/api/v1")` và `@app.get("/health")` |
| 13 | Ticket mơ hồ (`needs_clarification`) → **hỏi lại Manager**, kèm danh sách lựa chọn (`error.suggestions`) | Chốt 19/11. Chỉ người hỏi biết ý định; chọn chip cho nhanh, đỡ phải chờ Analyst. Manager trả lời qua `POST /tickets/{id}/clarification` |
| 14 | Grain là **tham số** `week \| month`, mặc định **`month`** | Chốt 19/11. Câu demo hỏi theo tháng. `period`: `month` → `YYYY-MM`, `week` → ISO week `YYYY-Www` (vd `2026-W43`). SQL mẫu trong ngân hàng nhận `grain` làm param, không tách 2 mẫu |

### User mock

| `X-Role` | `X-User` | Domain được cấp | Dùng để demo |
|----------|----------|-----------------|--------------|
| `manager` | `mgr_01` | — (không chạm DB) | Gửi ticket, đọc `PublishedReport` của ticket mình tạo |
| `analyst` | `ana_all` | `marketing`, `sales` | Duyệt Gate 1 + Gate 2 → `published` |
| `analyst` | `ana_mkt` | chỉ `marketing` | Duyệt ticket ROAS → Validator RBAC chặn `sales` → plan `forbidden` |

---

## 2. Endpoints

| Method | Path | Role | Body | Response | Ghi chú |
|--------|------|------|------|----------|---------|
| `GET` | `/health` | — | — | `HealthResponse` | Không cần header, không prefix |
| `POST` | `/api/v1/tickets` | `manager` | `TicketCreate` | `TicketView` | Tạo ticket; Planner chạy đồng bộ → trả ticket kèm trạng thái plan |
| `GET` | `/api/v1/tickets` | `analyst` | query `?status=` | `TicketView[]` | Hàng đợi việc của Analyst (lọc theo `Ticket.status`) |
| `GET` | `/api/v1/tickets/{ticket_id}` | `manager` (ticket của mình) · `analyst` | — | `TicketView` | Manager chỉ thấy field theo mục 5 › Quyền xem |
| `POST` | `/api/v1/tickets/{ticket_id}/clarification` | `manager` (ticket của mình) | `ClarificationAnswer` | `TicketView` | Trả lời câu hỏi lại khi `needs_clarification` → Planner chạy lại (đồng bộ) |
| `GET` | `/api/v1/tickets/{ticket_id}/plan` | `analyst` | — | `QueryPlan` | Plan hiện tại (revision mới nhất) + `PreparedQuery[]` có SQL |
| `POST` | `/api/v1/tickets/{ticket_id}/plan/decision` | `analyst` | `PlanDecision` | `TicketView` | **Gate 1.** `approve` → chạy query → trả `DraftReport` (đồng bộ) |
| `POST` | `/api/v1/tickets/{ticket_id}/report/decision` | `analyst` | `ReportDecision` | `TicketView` | **Gate 2.** `approve` → `PublishedReport` |

> **Đã bỏ** so với bản 17/11: `POST /query`, `POST /query/{session_id}/decision`, `GET /catalog`.
> `POST /chat`, `/chat/resume` (template) vẫn **deprecated**, xóa khi B thay graph.

### HTTP status code

> Trạng thái nghiệp vụ (kể cả `forbidden`, `grain_error`…) trả **`200`** + `status` trong body. HTTP 4xx/5xx chỉ cho lỗi tầng API.

| Code | Khi nào |
|------|---------|
| `200` | Request hợp lệ (cả `POST /tickets`) |
| `401` | Thiếu / sai `X-Role` hoặc `X-User` |
| `403` | Sai role cho endpoint (vd `manager` gọi `/plan`); `manager` xem ticket của người khác → trả **`404`** (không lộ ticket tồn tại) |
| `404` | `ticket_id` không tồn tại |
| `409` | Decision sai trạng thái (vd Gate 2 khi chưa có `DraftReport`; `/clarification` khi ticket không ở `needs_clarification`); hoặc `revision` trong body ≠ revision hiện tại |
| `422` | Body sai schema (Pydantic); `ClarificationAnswer.choice` không thuộc `error.suggestions` |
| `500` | Lỗi không lường trước; SQL mẫu trong ngân hàng không parse được (bug của nhóm) |

---

## 3. Trạng thái

### `Ticket.status` (vòng đời ticket — Manager thấy field này)

| `status` | Sau endpoint | Ý nghĩa | Bước tiếp |
|----------|--------------|---------|-----------|
| `needs_clarification` | `POST /tickets` · `/clarification` (vẫn mơ hồ) | Câu hỏi mơ hồ (thiếu kỳ, thiếu kênh…). `error.suggestions` = danh sách lựa chọn cho Manager | Manager → `/clarification` |
| `unsupported` | `POST /tickets` | Không khớp mẫu nào trong ngân hàng SQL, hoặc guardrail chặn ghi/xóa | Kết thúc |
| `awaiting_plan_approval` | `POST /tickets` · `/clarification` | Có `QueryPlan` chờ Gate 1 (xem `QueryPlan.status`) | Analyst → `/plan/decision` |
| `awaiting_report_review` | `/plan/decision` (approve) | Đã chạy, có `DraftReport` chờ Gate 2 | Analyst → `/report/decision` |
| `published` | `/report/decision` (approve) | Có `PublishedReport` | Manager đọc |
| `rejected` | `/plan/decision` hoặc `/report/decision` (reject) | Analyst từ chối, có `feedback` cho Manager | Kết thúc |
| `failed` | `/plan/decision` (approve) | Chạy lỗi: `source_error` / `grain_error` / `forbidden` / `too_broad` (xem `error.code`) | Analyst `revise` plan hoặc `reject` |

### `QueryPlan.status`

| `status` | Ý nghĩa | UI Gate 1 |
|----------|---------|-----------|
| `awaiting_approval` | Mọi `PreparedQuery` là **mẫu nguyên bản** (`kind = template`), chỉ khác `params` | Hiện SQL + params, nút Approve / Revise / Reject |
| `awaiting_variant_approval` | Có **≥ 1** `PreparedQuery` là **biến thể** (`kind = variant`): LLM đã chỉnh SQL từ mẫu | **Bắt buộc** xem từng biến thể: hiện `diff_from_template`, Analyst tick xác nhận từng query rồi mới Approve được |
| `forbidden` | Validator RBAC chặn ≥ 1 domain (vd `ana_mkt` không được `sales`) | Chỉ Reject / chuyển Analyst khác |
| `too_broad` | `EXPLAIN` vượt ngưỡng | Revise (thu hẹp kỳ / kênh) hoặc Reject |
| `approved` | Đã qua Gate 1 | — (đã chạy) |
| `rejected` | Analyst reject | — |
| `superseded` | Đã có revision mới hơn (sau `revise`) | Chỉ đọc |

> **Thứ tự Validator (trước Gate 1):** syntax/AST → RBAC → `EXPLAIN`. Fail bước nào dừng ở bước đó:
> - SQL **mẫu** không parse được → HTTP `500` (bug ngân hàng SQL). SQL **biến thể** không parse được → Planner retry ≤ k, hết thì rơi về mẫu gốc (`kind = template`)
> - AST không phải đúng 1 `SELECT` read-only → ticket `unsupported`, `error.code = write_not_allowed`
> - RBAC → plan `forbidden` · `EXPLAIN` vượt ngưỡng → plan `too_broad`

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
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → Planner tạo revision mới (cũ thành `superseded`), quay lại Gate 1 |
| `revision` | `int` | ✅ | Phải = `QueryPlan.revision` hiện tại, sai → `409` |
| `confirmed_variants` | `string[]` (`query_id`) | bắt buộc khi plan `awaiting_variant_approval` + `approve` | Phải chứa **đủ** mọi `query_id` có `kind = variant`, thiếu → `422` |
| `feedback` | `string` | bắt buộc khi `revise` / `reject` | `revise`: gửi cho Planner · `reject`: gửi cho Manager |

### `ReportDecision` (Gate 2)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → quay lại Planner (revision mới, qua Gate 1 lại) |
| `revision` | `int` | ✅ | Revision của plan đã sinh ra `DraftReport` |
| `feedback` | `string` | bắt buộc khi `revise` / `reject` | |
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

### `Ticket`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `ticket_id` | `string` (uuid) | ✅ | A | = LangGraph `thread_id` |
| `created_by` | `string` | ✅ | A (từ `X-User`) | |
| `question` | `string` | ✅ | D | |
| `status` | enum (mục 3) | ✅ | A (map từ state của B) | |
| `assigned_analyst` | `string \| null` | optional | A | Demo: `null` = ai trong hàng đợi cũng nhận được |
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
| `queries` | `PreparedQuery[]` | ✅ | B | 1 phần tử / domain |

**`Operation`**: `{ "op": "aggregate" | "join" | "ratio" | "compare_period", "args": {…} }`
- vd `{"op": "join", "args": {"on": ["period", "channel"]}}` · `{"op": "ratio", "args": {"name": "roas", "num": "revenue", "den": "ad_spend"}}`

**`PlanParams`**

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `grain` | `"week" \| "month"` | ✅ | Mặc định `month`. Quyết định format `period` (`YYYY-MM` / `YYYY-Www`) và biểu thức `GROUP BY` trong SQL mẫu |
| `period_start` / `period_end` | `string` `YYYY-MM-DD` | ✅ | Nửa mở `[start, end)` |
| `channels` | `string[] \| null` | optional | `null` = mọi kênh |
| `currency` | `string` | ✅ | vd `"VND"`; 2 domain phải trùng (mục 1 #9) |

### `PreparedQuery`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `query_id` | `string` | ✅ | B | vd `"q_mkt_1"` |
| `domain` | `"marketing" \| "sales"` | ✅ | B | |
| `source` | `string` | ✅ | B (từ catalog) | DB nguồn, **chờ C chốt** (vd `mysql` / `postgres`) |
| `template_id` / `template_version` | `string` / `int` | ✅ | B (ngân hàng SQL) | Mẫu gốc đã duyệt |
| `kind` | `"template" \| "variant"` | ✅ | B | `variant` = LLM đã chỉnh SQL mẫu |
| `sql` | `string` | ✅ | B | SQL cuối cùng sẽ chạy (đã bind `params`), **Analyst xem được** |
| `diff_from_template` | `string \| null` | bắt buộc khi `variant` | B (code, unified diff) | `null` khi `template` |
| `variant_reason` | `string \| null` | bắt buộc khi `variant` | B (LLM) | Vì sao phải chỉnh mẫu, vd "Ticket hỏi thêm lọc theo kênh Facebook" |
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
| `rows` | `EvidenceRow[]` | ✅ | B (DuckDB aggregator, **code**) | Sau `join` + `ratio`; `[]` khi `grain_error` |
| `checks` | `{grain: "pass" \| "fail", number: "pass" \| "fail" \| "skipped"}` | ✅ | B | `number` = số trong lời diễn giải khớp `rows` |

**`EvidenceRow`**: `{ "period": "2026-10", "channel": "facebook", "ad_spend": 500000000, "revenue": 2100000000, "roas": 4.2, "currency": "VND" }`
- `period` theo `params.grain`: `"2026-10"` (month) hoặc `"2026-W43"` (week)
- `roas = revenue / ad_spend` làm tròn 2 chữ số; `ad_spend = 0` → `roas = null`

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
| `sources` | `{domain, table, metric_definition, template_id}[]` | ✅ | B (catalog) | **Không có `sql`** (Manager không cần) |
| `approved_by` / `published_at` | `string` | ✅ | A | Audit |

### `Error` / `HealthResponse`

| Model | Field | Type | Bắt buộc | Ghi chú |
|-------|-------|------|----------|---------|
| `Error` | `code` | `string` | ✅ | `needs_clarification`, `unsupported`, `write_not_allowed`, `forbidden`, `too_broad`, `source_error`, `grain_error` |
| | `message` | `string` | ✅ | Tiếng Việt, hiện thẳng lên UI |
| | `suggestions` | `string[]` | optional | Chip lựa chọn (`needs_clarification`, `too_broad`) |
| | `denied_domains` | `string[]` | optional | Chỉ cho `forbidden` |
| `HealthResponse` | `status` | `"ok"` | ✅ | Giữ như `src/main.py` hiện tại |

---

## 6. Ví dụ JSON — ROAS tháng 10/2026 theo kênh

> Tên bảng, cột, số liệu là **placeholder — chờ C chốt seed + ngân hàng SQL**.

**① Manager tạo ticket**

```http
POST /api/v1/tickets
X-Role: manager
X-User: mgr_01
```
```json
{ "question": "ROAS tháng 10/2026 theo từng kênh, chỉ Facebook và Google?" }
```

**② Response cho Manager** (không thấy plan):

```json
{
  "ticket": { "ticket_id": "7a2b...0001", "created_by": "mgr_01", "status": "awaiting_plan_approval", "...": "..." },
  "plan": null, "draft_report": null, "published_report": null, "error": null
}
```

**③ Analyst mở plan** — `GET /api/v1/tickets/7a2b...0001/plan` (có 1 biến thể vì ticket lọc kênh):

```json
{
  "status": "awaiting_variant_approval",
  "revision": 1,
  "domains": ["marketing", "sales"],
  "metrics": ["ad_spend", "revenue", "roas"],
  "operations": [
    { "op": "aggregate", "args": { "by": ["period", "channel"] } },
    { "op": "join",      "args": { "on": ["period", "channel"] } },
    { "op": "ratio",     "args": { "name": "roas", "num": "revenue", "den": "ad_spend" } }
  ],
  "params": { "grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01",
              "channels": ["facebook", "google"], "currency": "VND" },
  "summary": "Lấy chi phí quảng cáo (Marketing) và doanh thu (Sales) tháng 10/2026 cho kênh Facebook, Google, ghép theo tháng × kênh rồi tính ROAS.",
  "queries": [
    {
      "query_id": "q_mkt_1", "domain": "marketing", "source": "postgres",
      "template_id": "mkt_spend_by_channel", "template_version": 3, "kind": "template",
      "sql": "SELECT to_char(spend_date,'YYYY-MM') AS period, channel, SUM(spend) AS ad_spend FROM ad_spend WHERE spend_date >= '2026-10-01' AND spend_date < '2026-11-01' AND channel IN ('facebook','google') GROUP BY 1, 2",
      "diff_from_template": null, "variant_reason": null,
      "est_cost": { "rows_scanned": 12400 }
    },
    {
      "query_id": "q_sales_1", "domain": "sales", "source": "mysql",
      "template_id": "sales_revenue_by_month", "template_version": 2, "kind": "variant",
      "sql": "SELECT DATE_FORMAT(order_date,'%Y-%m') AS period, utm_channel AS channel, SUM(net_amount) AS revenue FROM orders WHERE order_status = 'paid' AND order_date >= '2026-10-01' AND order_date < '2026-11-01' AND utm_channel IN ('facebook','google') GROUP BY 1, 2",
      "diff_from_template": "- GROUP BY 1\n+ , utm_channel AS channel ... AND utm_channel IN ('facebook','google') GROUP BY 1, 2",
      "variant_reason": "Mẫu gốc chỉ group theo tháng; ticket cần tách theo kênh để ghép với Marketing.",
      "est_cost": { "rows_scanned": 58210 }
    }
  ]
}
```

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
  "summary_text": "Tháng 10/2026: Facebook đạt ROAS 4,2 (chi 500 triệu, thu 2,1 tỷ VND); Google đạt ROAS 3,1 (chi 400 triệu, thu 1,24 tỷ VND).",
  "evidence": {
    "plan_revision": 1,
    "domain_results": [ { "query_id": "q_mkt_1", "...": "bảng thô" }, { "query_id": "q_sales_1", "...": "bảng thô" } ],
    "rows": [
      { "period": "2026-10", "channel": "facebook", "ad_spend": 500000000, "revenue": 2100000000, "roas": 4.2,  "currency": "VND" },
      { "period": "2026-10", "channel": "google",   "ad_spend": 400000000, "revenue": 1240000000, "roas": 3.1,  "currency": "VND" }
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
  "summary_text": "Tháng 10/2026: Facebook đạt ROAS 4,2 ...",
  "rows": [ "...như evidence.rows..." ],
  "sources": [
    { "domain": "marketing", "table": "marketing.ad_spend", "metric_definition": "Tổng spend theo ngày chi", "template_id": "mkt_spend_by_channel" },
    { "domain": "sales", "table": "sales.orders", "metric_definition": "Tổng net_amount đơn đã thanh toán", "template_id": "sales_revenue_by_month" }
  ],
  "approved_by": "ana_all",
  "published_at": "2026-11-21T09:30:00+07:00"
}
```

---

## 7. Ví dụ lỗi ngắn

**Plan `forbidden`** — `ana_mkt` mở plan ROAS:

```json
{ "status": "forbidden", "revision": 1, "...": "...",
  "error": { "code": "forbidden", "message": "Bạn chưa được cấp quyền domain Sales.", "denied_domains": ["sales"] } }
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
| Validator sau Approve; `too_broad` ở `/decision` | Validator trước Gate 1; `too_broad` là `QueryPlan.status` |
| `X-Role: user \| domain_owner` | `X-Role: manager \| analyst` |

---

## 9. Câu hỏi mở / TODO

| # | Câu hỏi | Hỏi ai | Trạng thái |
|---|---------|--------|------------|
| TODO-1 | Ticket mơ hồ hỏi lại ai? | Cả nhóm | ✅ **Chốt 19/11:** hỏi lại **Manager** kèm lựa chọn → `POST /tickets/{id}/clarification` (mục 1 #13) |
| TODO-2 | Grain tuần hay tháng? | B + C | ✅ **Chốt 19/11:** tham số `week \| month`, mặc định `month` (mục 1 #14) |
| 3 | Danh sách metric chính thức (`ad_spend`, `revenue`, `roas`), bảng, cột, ngưỡng `EXPLAIN` | B + C | Tên trong file này là tạm |
