# API Contract — MeshQuery AI (demo 21/11)

> **Draft — contract-first.** Đổi hướng 19/11: domain **Marketing + Sales (ROAS)**, flow **Ticket → 2 cổng duyệt của Analyst**.
> Owner: A (FastAPI). Cập nhật: 2026-11-21 (đồng bộ code 2MVP), theo **plan v2.2 của B** (câu demo chính **UC03**: Reported ROAS vs Reconciled ROAS).
> 2 TODO (hỏi lại ai, grain) **đã chốt 19/11** → mục 1 #13, #14.
> Đồng bộ code (2MVP, branch `feat/ticket-gates`, 21/11): `src/models/schemas.py` có đủ model mục 4–5 (`ClarificationAnswer`, `PlanDecision`, `ReportDecision`, `QueryPlan` → `DomainResult` → `EvidenceBundle` → `DraftReport` → `PublishedReport`); `src/api/routes.py` có đủ 8 endpoint mục 2 + auth mock `X-Role` / `X-User` + chặn role từng endpoint; chuyển trạng thái nằm ở `src/services/ticket_service.py`; `POST /tickets` chạy Planner thật; Gate 1 approve chạy query thật qua `src/services/executor.py`; RBAC theo domain ở `/plan` + 2 decision; Gate 1 `revise` gọi `revise_query_plan` (`src/agents/plan_revision.py`), Gate 2 `revise` gọi `regenerate_report` (`src/services/report_regeneration.py`). Phần còn tạm (`rows: []`, store RAM…): **mục 10 › Giới hạn hiện tại**. Bản 17/11 (`/query`, `/decision`, `/catalog`) đã xóa khỏi code.
> Khi mâu thuẫn với code trong `src/`: code là source of truth, file này phải cập nhật theo.
> Phân công điều chỉnh C (26/11): C triển khai engine/evidence và bước kiểm số bằng code; B phụ trách writer và review điểm tích hợp Number Check.
> UC03 mặc định dùng `ReportBuilderAdapter` để chuyển evidence từ Reconciliation Engine sang writer template;
> các mô tả `rows: []` của bản 2MVP phía trên là lịch sử. API schema giữ nguyên; giới hạn mới xem mục 10.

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
                  DomainResult (1 / domain) ──▶ EvidenceBundle (join period × campaign_id + tính reported / reconciled ROAS
                                                                + đánh cờ bằng code + check)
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
| 2 | Domain demo: **`marketing`** (chi phí quảng cáo) + **`sales`** (doanh thu), **cả 2 đều Postgres** | Thay `car_sales` / `ride_hailing`. Câu demo chính (**UC03**, plan v2.2): *"Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"* (#18) |
| 3 | Đầu vào là **Ticket** do Manager gửi, không phải chat tự do | Thay `POST /query`. Manager không thấy plan / SQL, chỉ thấy trạng thái ticket + `PublishedReport` |
| 4 | Planner **chọn SQL mẫu đã duyệt** trong ngân hàng SQL (`template_id` + version), chỉ điền `params` | Không sinh SQL tự do. LLM chỉ được chỉnh từ mẫu → thành **biến thể** (#6) |
| 5 | **Analyst được xem SQL** ở Gate 1 | **Bỏ** quyết định 17/11 "duyệt plan bằng lời, không có `sql`". Lý do: Analyst là người dùng tool chính (bottleneck), cần thấy SQL để duyệt nhanh và chịu trách nhiệm |
| 6 | `QueryPlan.status` có trạng thái riêng cho **biến thể**: `awaiting_variant_approval` | Biến thể = LLM đổi **cấu trúc** SQL mẫu vì mẫu không có tham số cho yêu cầu đó (vd thêm ngưỡng giá trị đơn `>= 500000`, mục 6.2). **Biến thể là scope MVP3** (plan v2.2): contract giữ sẵn `kind`, status, `confirmed_variants` để không đổi schema về sau. **Không** phải biến thể (`kind = template`): chỉ điền tham số của mẫu (`grain`, `period_*`, `channels`), hoặc việc code làm được (vd `compare_period`: chạy mẫu cho từng kỳ rồi code so sánh). **Bắt buộc** Analyst duyệt từng biến thể, UI hiện `diff_from_template`; không được duyệt hàng loạt |
| 7 | **2 cổng duyệt**, đều do Analyst: Gate 1 (Plan + SQL, trước khi chạy) · Gate 2 (kết quả, trước khi publish) | Không qua Gate 2 thì Manager không thấy số liệu |
| 8 | Validator **syntax/AST → `EXPLAIN`** chạy **trước Gate 1** (lúc tạo ticket) | Analyst chỉ thấy SQL đã hợp lệ + `est_cost`. **RBAC không chạy ở bước này**: lúc tạo ticket chưa biết Analyst nào sẽ mở (#15) |
| 9 | **`reconciled_roas` là chỉ số liên domain duy nhất được phép**, tính bằng **code** (DuckDB aggregator), không phải LLM | Thay quyết định 17/11 "không có field tổng liên domain". `reported_roas` chỉ dùng số của Marketing nên không phải liên domain. Điều kiện: 2 domain cùng `currency`, cùng grain `period × campaign_id` (#16); lệch → `grain_error` |
| 10 | `QueryPlan.revision` tăng mỗi lần Planner sửa plan; mọi decision phải gửi kèm `revision` | Lệch `revision` (Analyst duyệt bản cũ) → `409` |
| 11 | Auth = `Authorization: Bearer <JWT>` lấy từ `POST /api/v1/auth/login` (`{username, password}` → `{access_token, expires_in, user_id, role}`; sai → `401 invalid_credentials`, sai 5 lần / 5 phút → `429 login_locked`). Vai + domain lấy từ file user, không tin header (2026-12-16) | Cờ `auth_mode` (`catalog/flags.yaml`): `jwt` = shipping; `mock` = nhận thêm header `X-Role` + `X-User` (test / eval / demo local), **cấm ở production**. Thiếu / sai / hết hạn token → `401` + `WWW-Authenticate: Bearer`. `GET /api/v1/auth/me` = user của token. Các chỗ ghi "theo `X-User`" bên dưới = user của token |
| 12 | Prefix: `/api/v1` cho mọi endpoint, **trừ** `GET /health` (ở root) | Khớp `src/main.py`: `include_router(..., prefix="/api/v1")` và `@app.get("/health")` |
| 13 | Ticket mơ hồ (`needs_clarification`) → **hỏi lại Manager**, kèm danh sách lựa chọn (`error.suggestions`) | Chốt 19/11. Chỉ người hỏi biết ý định; chọn chip cho nhanh, đỡ phải chờ Analyst. Manager trả lời qua `POST /tickets/{id}/clarification` |
| 14 | Grain là **tham số** `week \| month`, mặc định **`month`** | Chốt 19/11. Câu demo hỏi theo tháng. `period`: `month` → `YYYY-MM`, `week` → ISO week `YYYY-Www` (vd `2026-W43`). SQL mẫu trong ngân hàng nhận `grain` làm param, không tách 2 mẫu |
| 15 | **RBAC kiểm theo `X-User`** của Analyst ở `GET /plan`, `POST /plan/decision` **và `POST /report/decision`** | Không được cấp ≥ 1 domain trong `QueryPlan.domains` → HTTP **`403`** + `Error{code: forbidden, denied_domains}`, ghi audit log. **Ticket không đổi trạng thái** (vẫn `awaiting_plan_approval` / `awaiting_report_review`), ở lại hàng đợi cho Analyst khác. Gate 2 cũng check vì `DraftReport` chứa số liệu mọi domain trong plan |
| 16 | Ghép 2 domain theo **`period × campaign_id`** (chốt với B) | `channel`, `campaign_name` lấy từ bảng `marketing.campaigns` (không phải key join). Left join từ Marketing: dòng Sales có `campaign_id` không có spend trong kỳ (vd organic) không vào ROAS. Ngược lại, campaign **có spend nhưng không có đơn** → `reconciled_revenue = 0`, `reconciled_roas = 0` (`COALESCE(reconciled_revenue, 0)` sau left join); chỉ `ad_spend = 0` mới ra `reported_roas = reconciled_roas = null` |
| 17 | `reconciled_revenue` (Sales) = `SUM(net_sales × order_attribution.credit_weight)`, attribution **Linear**. **Net Sales theo plan v2.2:** chỉ đơn **`completed`**, `net_sales = gross − discount − refund trong 30 ngày` kể từ `order_date` | Tên cột đã chốt theo `catalog/sales_contract.md`: `orders.gross_amount`, `orders.discount_amount`, `refunds.refunded_at`, `refunds.refund_amount`. Refund tính trong `[order_date, order_date + 30 ngày)` và ghi nhận không muộn hơn `as_of_date` (tham số bind của mẫu Sales, mục 5 › `PlanParams`). `credit_weight` theo Linear: mỗi campaign chạm đơn được `1/n`, tổng weight của 1 đơn = 1. Refund trong cửa sổ 30 ngày cộng dồn theo `order_id` **trước** khi join (tránh nhân dòng), tính vào kỳ của `order_date`. Seed cố định `as_of_date = 2026-12-05` → tháng 10 đủ cửa sổ 30 ngày; kỳ chưa đủ vẫn trả số + cảnh báo "số tạm" (MVP3, mục 9 #4) |
| 18 | **UC03 — 2 loại ROAS + đánh cờ bằng code** (plan v2.2, B đồng ý) | Query Marketing trả thêm `attributed_revenue` (doanh thu nền tảng ads **tự báo**). `reported_roas = attributed_revenue / ad_spend` · `reconciled_roas = reconciled_revenue / ad_spend` (`reconciled_revenue` theo #17; chính là `roas` của bản trước). **"Cao"** = `reported_roas ≥` trung vị `reported_roas` của các campaign có `ad_spend > 0` (tính riêng từng `period`). **"Thấp"** = `reconciled_roas < low_ratio × reported_roas`, `low_ratio` là param (mặc định `0.7`). Cờ `flagged` = cao **và** thấp. Ngưỡng + trung vị trả kèm trong `EvidenceBundle.thresholds` để Analyst kiểm |
| 19 | **Đề xuất + xác nhận** (`Error.proposal`, `ClarificationAnswer.confirm`) — issue #120 | LLM điền **đủ slot** (`metric`, `period`, `channels`, `exclude_channels`) nhưng guard của code không kiểm được cách hiểu → không hỏi lại từ đầu mà **đề xuất 1 cách hiểu**: ticket vẫn `needs_clarification`, `error.proposal` = slot + câu diễn giải **do code sinh theo template** (không phải lời LLM), `error.message = proposal.interpretation`. Manager bấm **[Đúng]** → `confirm: true`, dựng plan từ proposal đã lưu, **không gọi LLM**. **Chặn cứng giữ nguyên, không bao giờ ra proposal**: RBAC, kênh / metric ngoài catalog, LLM điền kênh không có trong câu (`unmentioned_channel`), kỳ có tháng ngoài coverage dữ liệu (ứng viên bị bỏ, hỏi lại; mục 3 › `needs_clarification`). **Không có field evidence** trong prompt / schema: "kiểm bằng chứng" dùng check có sẵn bằng code (`unmentioned_channel`, `unavailable_channels`, verifier metric, code đọc lại kỳ từ câu); **chiều kênh mâu thuẫn** (kênh bị phủ định trong câu, vd "đừng lấy email" → `channels: ["email"]`; hoặc `tru` không dấu trước kênh mà ứng viên lấy kênh, vd "tru gg ra" → `channels: ["google"]`) → **không proposal, chỉ chip** (proposal ngược chiều nguy hiểm hơn hỏi lại); ứng viên đúng chiều (`exclude_channels`) vẫn ra proposal. **Phạm vi**: câu không đọc được mệnh đề kênh nhưng fallback kiểm bằng chứng cho qua (tập kênh LLM điền khớp đúng tập kênh câu nhắc, kênh không bị phủ định) → **READY như develop, không proposal**. **Proposal chỉ khi guard kênh chặn VÀ ứng viên là `query_metric` 1 metric** (đã qua verifier + builder); intent khác guard chặn thì hỏi lại chip như cũ (hiểu ngược chiều mà fallback không bắt được là giới hạn, mục 10 #13). **Không bao giờ có proposal** khi: verifier của ứng viên hết `LLM_DAILY_CAP` (bỏ proposal, vẫn hỏi lại, không `429` vì proposal); lượt làm rõ cuối cùng (lượt thứ `MAX_CLARIFICATIONS`, vì `[Đúng]` sẽ luôn `409`); `422` của Gate 1 `revise` |

### User demo (`catalog/users.yaml`, mật khẩu `demo123`; file demo bị cấm ở production)

| Vai | user (`username` / `X-User`) | Domain được cấp | Dùng để demo |
|----------|----------|-----------------|--------------|
| `manager` | `mgr_01` | — (không chạm DB) | Gửi ticket, đọc `PublishedReport` của ticket mình tạo |
| `analyst` | `ana_all` | `marketing`, `sales` | Duyệt Gate 1 + Gate 2 → `published` |
| `analyst` | `ana_mkt` | chỉ `marketing` | Mở plan ROAS → `403 forbidden` (thiếu `sales`); ticket vẫn trong hàng đợi, `ana_all` duyệt được |

---

## 2. Endpoints

| Method | Path | Role | Body | Response | Ghi chú |
|--------|------|------|------|----------|---------|
| `GET` | `/health` | — | — | `HealthResponse` | Không cần header, không prefix |
| `POST` | `/api/v1/tickets` | `manager` | `TicketCreate` | `TicketView` | Tạo ticket; Planner chạy đồng bộ → trả ticket kèm trạng thái plan. Header tuỳ chọn `Idempotency-Key` (mục 4 › `TicketCreate`) |
| `GET` | `/api/v1/tickets` | `manager` · `analyst` | query `?status=` | `TicketView[]` | `manager`: chỉ ticket có `created_by = X-User` (danh sách ở M1) · `analyst`: hàng đợi việc (mọi ticket). Lọc theo `Ticket.status`; field theo mục 5 › Quyền xem. Trả kèm `ETag`; gửi lại nó ở `If-None-Match` mà danh sách không đổi → `304` rỗng, giữ danh sách đang có |
| `GET` | `/api/v1/tickets/{ticket_id}` | `manager` (ticket của mình) · `analyst` | — | `TicketView` | Manager chỉ thấy field theo mục 5 › Quyền xem |
| `DELETE` | `/api/v1/tickets/{ticket_id}` | `manager` (ticket của mình) | — | `204` rỗng | Xoá hẳn ticket ở mọi trạng thái, mất cả khỏi hàng đợi Analyst, không khôi phục được. Đang chạy Planner / Gate → chờ xong rồi xoá. Không có / đã xoá / của Manager khác → `404` |
| `POST` | `/api/v1/tickets/{ticket_id}/clarification` | `manager` (ticket của mình) | `ClarificationAnswer` | `TicketView` | Trả lời câu hỏi lại khi `needs_clarification` → Planner chạy lại (đồng bộ). Câu gõ tay nói đúng 1 nút vừa đưa ("đối soát đi", "t10") = bấm nút đó, `clarifications` ghi chữ của nút; "ừ" cho 1 `proposal` = `confirm: true`. `confirm: true` → dựng plan từ `error.proposal` đã lưu, không gọi LLM (mục 1 #19) |
| `GET` | `/api/v1/tickets/{ticket_id}/plan` | `analyst` | — | `QueryPlan` | Plan hiện tại (revision mới nhất) + `PreparedQuery[]` có SQL. **Check RBAC** (mục 1 #15) |
| `POST` | `/api/v1/tickets/{ticket_id}/plan/decision` | `analyst` | `PlanDecision` | `TicketView` | **Gate 1.** **Check RBAC** lại (mục 1 #15). `approve` → chạy query → trả `DraftReport` (đồng bộ). `revise` → Planner sửa plan theo `feedback` (đồng bộ): `200` plan `revision + 1`, hoặc `422` body `Error` (plan cũ giữ nguyên) |
| `POST` | `/api/v1/tickets/{ticket_id}/report/decision` | `analyst` | `ReportDecision` | `TicketView` | **Gate 2.** **Check RBAC** (mục 1 #15). `approve` → `PublishedReport`. `revise` → trình bày lại draft (`200`, `DraftReport.revision + 1`, vẫn Gate 2), hoặc feedback đòi đổi dữ liệu → revise plan như Gate 1 (`200`, về `awaiting_plan_approval`); không dùng được → `422`. Có `insight_review` → duyệt Business Insight (mục 5 › Business Insights) |
| `GET` | `/api/v1/tickets/{ticket_id}/report/insights/evidence` | `analyst` | — | `InsightEvidence` | **#146.** Claim đã kiểm chứng để DA đối chiếu từng insight. **Check RBAC**. Ticket không ở `awaiting_report_review` hoặc draft không có `business_insights` (kể cả khi cờ tắt) → `409` |

> **Đã bỏ** so với bản 17/11: `POST /query`, `POST /query/{session_id}/decision`, `GET /catalog`.
> `POST /chat`, `/chat/resume` (template) vẫn **deprecated**, xóa khi B thay graph.

### HTTP status code

> Trạng thái nghiệp vụ (kể cả `too_broad`, `grain_error`…) trả **`200`** + `status` trong body. HTTP 4xx/5xx chỉ cho lỗi tầng API.
> Ngoại lệ: RBAC domain là quyền **của người xem**, không phải trạng thái ticket → trả **`403`** (mục 1 #15).

| Code | Khi nào |
|------|---------|
| `200` | Request hợp lệ (cả `POST /tickets`) |
| `401` | Thiếu / sai / hết hạn Bearer token (mode `mock`: sai `X-Role` / `X-User`) |
| `403` | Sai role cho endpoint (vd `manager` gọi `/plan`, body `{code: wrong_role}`); hoặc Analyst không được cấp đủ domain của plan ở `/plan`, `/plan/decision`, `/report/decision` (body `Error{code: forbidden, denied_domains}`). Riêng `manager` xem ticket của người khác → trả **`404`** (không lộ ticket tồn tại) |
| `404` | `ticket_id` không tồn tại |
| `409` | Decision sai trạng thái (vd Gate 2 khi chưa có `DraftReport`; `/clarification` khi ticket không ở `needs_clarification`, hoặc đã làm rõ đủ 3 lượt (`MAX_CLARIFICATIONS`, lượt 4 không gọi LLM, ticket không đổi), hoặc `confirm: true` khi ticket không có `error.proposal`; `/plan/decision` với `action = approve` khi ticket `failed` hoặc plan `too_broad`); `/plan` khi ticket chưa có plan; hoặc `revision` trong body ≠ revision hiện tại; Gate 2: `report_revision` (nếu gửi) ≠ `DraftReport.revision`; `GET /report/insights/evidence` khi draft không có `business_insights` (#146); hoặc `revise` draft không tạo lại được (vd `checks.number = fail`): plan `query_metric` · `rank_metric` · `filter_metric` · `trend_analysis` (lời tóm tắt cố định theo số liệu, `edited_summary` phải đúng bản render) → message chỉ gợi ý từ chối báo cáo; UC03 / plan khác → message gợi ý sửa lời qua `edited_summary` hoặc từ chối |
| `422` | Body sai schema (Pydantic); `confirmed_variants` sai; Gate 2 approve thiếu `edited_summary` khi `summary_text = null`; Gate 2 decision trên draft có `business_insights` mà thiếu `report_revision`; `insight_review` sai (`verify` sai `content_hash` / `evidence_refs`, insight `unsupported`, `insight_id` không thuộc draft, `claim_refs` ngoài catalog, cờ tắt / draft không có insight) (#146); Gate 1 `revise` mà Planner không dựng được plan mới từ `feedback` (body `Error{code: needs_clarification \| unsupported, suggestions}` kèm mẫu feedback, ticket + plan cũ không đổi); Gate 2 `revise` mà feedback mơ hồ, hoặc đòi đổi dữ liệu nhưng Planner không hiểu (body `Error`, ticket + draft cũ không đổi) |
| `429` | Hết trần số lần gọi LLM trong ngày (`LLM_DAILY_CAP`) ở `POST /tickets`, `/clarification`, `revise` 2 cổng: **không gọi LLM**, ticket / plan / draft không đổi (mục 10 #9). Ngoại lệ: hết trần đúng ở bước verifier của ứng viên đề xuất (#120) → **không** `429`, bỏ proposal và trả hỏi lại như thường |
| `500` | Lỗi không lường trước; SQL mẫu trong ngân hàng không parse được (bug của nhóm) |
| `502` | LLM của Planner lỗi kết nối / HTTP / cấu hình ở `POST /tickets`, `/clarification`, `revise` 2 cổng (`POST /tickets`, `/clarification` còn gồm output JSON sai sau retry); LLM tạo lại báo cáo lỗi ở Gate 2 `revise` (ticket không được lưu / không đổi). Output Planner sai sau retry khi `revise` (giá trị không bám `feedback`, field lạ...) **không** ra `502` mà ra `422 needs_clarification` (dòng `422` ở trên). `POST /tickets`, `/clarification` mà output sai **chỉ vì giá trị số** vượt ràng buộc cả 2 lượt (vd `low_ratio = 1.5` > 1) → `200` ticket `needs_clarification`, `error.suggestions` = gợi ý diễn đạt lại (AR12); field lạ (vd `sql`) vẫn `502` |

### Body lỗi tầng API

> Các `code` dưới đây **không** thuộc enum `Error.code` (mục 5): chúng là mã lỗi tầng API, giữ nguyên tên trong code (`src/api/routes.py`).
> Trừ `forbidden` + `422` của revise (dùng `Error`) và 2 dòng `{detail}` mặc định của FastAPI, body có dạng `{"code": "...", "message": "..."}`, `message` tiếng Việt hiện thẳng lên UI.

| HTTP | `code` | Khi nào |
|------|--------|---------|
| `401` | — (body `{detail}`) | Thiếu / sai / hết hạn Bearer token (mode `mock`: sai `X-Role`, `X-User`) |
| `403` | `wrong_role` | Sai role cho endpoint (`/clarification` chỉ `manager`; `/plan` + 2 decision chỉ `analyst`; `POST /tickets` chỉ `manager`) |
| `403` | `forbidden` | RBAC domain, body `Error{code, message, denied_domains}` |
| `404` | `not_found` | Ticket không tồn tại / Manager xem ticket người khác |
| `409` | `conflict` | Sai trạng thái hoặc lệch `revision` / `report_revision`; `/clarification` lượt thứ 4 (tối đa 3 lượt mỗi ticket): message "Đã làm rõ 3 lần, hãy tạo ticket mới với câu hỏi đầy đủ", **không gọi LLM**; `/clarification` với `confirm: true` mà ticket không có `error.proposal` (ticket không đổi, không tính lượt) |
| `422` | `invalid_request` | Body đúng schema nhưng sai so với state ticket (câu làm rõ ghép vượt 2000 ký tự — kể cả `confirm: true` khi câu gốc + `clarifications` + dòng `"Xác nhận: …"` vượt 2000, `confirmed_variants`, `edited_summary` ở bảng trên) |
| `422` | `needs_clarification` · `unsupported` | `revise` 2 cổng: `feedback` mơ hồ / ngoài phạm vi. Body `Error{code, message, suggestions?}` — **không bao giờ mang `proposal`** (Analyst không có `[Đúng]`; plan đề xuất không được lưu) (có `suggestions` → UI hiện chip, bấm chip = điền nguyên văn vào ô góp ý). Không tạo revision, ticket không ghi `error`. Gate 1 (cả `needs_clarification` lẫn `unsupported`): `suggestions` = chip của Planner (nếu có, giữ trước) + câu mẫu tính từ chính plan đang xem (`revise_examples.py`), câu nào cũng làm plan khác đi, vd plan tháng 9/2026 mọi kênh: `Đổi kỳ sang tháng 8/2026` · `Đổi kỳ sang tháng 10/2026` · `Chỉ lấy TikTok` · `Loại thêm Facebook`, plan UC03 thêm `Ngưỡng 80%`; bỏ trùng. Gate 2 `requires_replan` mà Planner không hiểu: chỉ chip của Planner, không thêm mẫu. Gate 2 feedback mơ hồ về cách trình bày: luôn `needs_clarification` + 3 chip cố định (`Viết ngắn gọn hơn` · `Dùng ngôn ngữ dễ hiểu, ít thuật ngữ` · `Trình bày dạng bảng`) |
| `422` | — (body `{detail: [...]}`) | Body sai schema (Pydantic), vd `reject` thiếu `feedback`, field lạ, `question` / `feedback` / `choice` dài quá 2000 ký tự hoặc `edited_summary` quá 8000 (chặn token đầu vào / body vô hạn — LLM10; không gọi LLM); `question` / `feedback` / `choice` chứa ký tự ẩn / điều khiển (Unicode `Cf` / `Cc` trừ tab, xuống dòng — vd zero-width `U+200B`, bidi `U+202E`), message nêu mã `U+XXXX` (chống giấu chỉ thị — LLM01; không gọi LLM); `/clarification` gửi `confirm: true` kèm `choice` có giá trị (không gọi LLM, không tính lượt) |
| `429` | `rate_limited` | Hết `LLM_DAILY_CAP` lượt gọi LLM thật của **toàn app** trong ngày (giờ VN, reset 00:00 UTC+7); mỗi lần gọi kể cả retry tính 1 lượt. Message: "Hệ thống đã dùng hết lượt gọi AI của hôm nay, vui lòng thử lại vào ngày mai." Ưu tiên hơn `502` |
| `500` | `plan_build_error` | Không dựng được plan từ ngân hàng SQL |
| `502` | `planner_error` | LLM của Planner lỗi kết nối / HTTP / cấu hình (`provider_*`): message "Planner tạm thời lỗi, vui lòng thử lại." (chạy local với `--llm-cache replay` mà câu chưa ghi: message nói rõ đang ở chế độ phát lại). `POST /tickets`, `/clarification` thêm output JSON sai sau retry (`invalid_planner_output`, vd LLM thêm field lạ `sql` cả 2 lần): message "Hệ thống chưa xử lý được câu này. Bạn thử diễn đạt lại, ghi rõ chỉ số và kỳ, ví dụ 'Chi phí quảng cáo tháng 10/2026'." Cả 2 trường hợp ticket không được lưu. Lời nhắn retry gửi LLM nêu field sai lấy từ `loc` (field thừa → "bỏ field X", thiếu → "thêm field X"); log warning `planner_invalid_output` kèm danh sách field sai. `revise` 2 cổng: output sai sau retry → `422 needs_clarification` + chip (dòng `422` ở trên), lý do (`validation_errors`) chỉ ghi log. Lý do kỹ thuật chỉ ghi log |
| `502` | `report_regeneration_error` | Gate 2 `revise`: LLM phân loại feedback lỗi / trả JSON sai; draft không đổi |
| `503` | `provider_busy` | OpenRouter từ chối vì đường mạng (403 "not available in your region") sau khi app đã tự gửi lại `LLM_REGION_RETRIES` lần: message "Đường tới AI đang kẹt xe, vui lòng thử lại sau 2 phút.", header `Retry-After`. Mọi endpoint gọi LLM; ticket / plan / draft không đổi. Lần bị từ chối không tính vào `LLM_DAILY_CAP` |
| `503` | `provider_unpaid` | Nhà cung cấp AI từ chối vì hết tiền hoặc chạm trần chi (402, hoặc 403 / 429 nói về credit, quota, budget). Không tự gửi lại, không có `Retry-After`: chỉ người quản trị gỡ được. Mọi endpoint gọi LLM; ticket / plan / draft không đổi. Cảnh báo `provider_unpaid` kêu ngay lần đầu |

> **Thứ tự kiểm** ở `/plan` + 2 decision: `404` → `409` (chưa có plan) → `403` RBAC → `409` (sai trạng thái / `revision`) → `422`.
> RBAC đứng trước check `revision` để Analyst thiếu quyền không dò được gì về plan. Sai role (`403 wrong_role`) và `401` chặn trước tất cả.

---

## 3. Trạng thái

### `Ticket.status` (vòng đời ticket — Manager thấy field này)

| `status` | Sau endpoint | Ý nghĩa | Bước tiếp |
|----------|--------------|---------|-----------|
| `needs_clarification` | `POST /tickets` · `/clarification` (vẫn mơ hồ) | Câu hỏi mơ hồ (thiếu kỳ, thiếu kênh…). `error.suggestions` = danh sách lựa chọn cho Manager; hoặc đủ slot nhưng guard không kiểm được → `error.proposal` = cách hiểu đề xuất (mục 1 #19). **Kỳ ngoài coverage dữ liệu**: kỳ đã chốt (kỳ chính lẫn kỳ đối chiếu, mọi intent kể cả `compare_period` / `trend_analysis`) có bất kỳ tháng nào ngoài `coverage` của domain liên quan trong `catalog/data_products.yaml` (nhiều domain → lấy phần giao) → hỏi lại `"Dữ liệu hiện có từ MM/YYYY đến MM/YYYY — chọn kỳ nằm trong khoảng này."`, **không proposal**, không dựng plan; lệch một phần (vd `Q3/2026` khi dữ liệu từ `08/2026`) cũng hỏi lại. Log warning `period_outside_coverage` chỉ kèm kỳ + domain (không kèm câu hỏi). Gate 1 `revise` đổi sang kỳ ngoài coverage → `422 needs_clarification` cùng câu đó, plan cũ giữ nguyên. Lúc khởi động app chạy nền (không chặn startup) SQL coverage read-only của từng domain, so với yaml → log `data_coverage_ok` / `data_coverage_mismatch` (kèm `declared` / `observed`) / `data_coverage_check_failed` (DB lỗi / timeout, app vẫn chạy); chưa cấu hình DB reader → bỏ qua | Manager → `/clarification` (`choice`, hoặc `confirm: true` khi có `proposal`) |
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
| `question` | `string` (1–2000) | ✅ | D (Manager nhập) | Tiếng Việt, vd "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" |
| `grain` | `"week" \| "month"` | optional | D (dropdown) | Mặc định `month` (mục 1 #14). Planner vẫn có thể suy ra từ câu hỏi ("tuần trước") |
| `period_hint` | `string \| null` | optional | D | Gợi ý kỳ nếu form có chọn; format theo `grain`: `"2026-10"` hoặc `"2026-W43"` |
| `priority` | `"normal" \| "high"` | optional | D | Mặc định `normal`; chỉ để sắp hàng đợi Analyst |

**Header `Idempotency-Key`** (tuỳ chọn, `src/services/idempotency.py`): FE sinh 1 uuid cho mỗi câu đang soạn, gửi lại đúng câu đó (bấm đúp, retry sau lỗi mạng) thì dùng lại key, gửi thành công thì bỏ key.
- Cùng user + cùng key + cùng body (trong 24h) → `200` ticket đã tạo (trạng thái hiện tại), header `Idempotent-Replayed: true`, **không chạy Planner / LLM**.
- Cùng key, khác body → `422 invalid_request`. Key sai dạng (cần 8–128 ký tự `A-Z a-z 0-9 . _ : -`) → `422 invalid_request`.
- 2 request cùng key gửi đồng thời → request sau chờ request đầu, nhận cùng ticket. Planner lỗi (ticket không lưu) → key không được nhớ, retry chạy lại.
- Không gửi header → hành vi như cũ. Giới hạn: nhớ trong RAM 1 process (restart là quên).

### `ClarificationAnswer` (Manager trả lời câu hỏi lại)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `choice` | `string` (1–2000) | ✅ khi `confirm = false` | Chip trong `error.suggestions` hoặc câu Manager tự gõ; không bắt buộc thuộc danh sách gợi ý. Bỏ trống khi `confirm = true` |
| `confirm` | `bool` | optional (mặc định `false`) | `true` = Manager bấm **[Đúng]** cho `error.proposal` (mục 1 #19). `confirm = true` mà `choice` có giá trị → `422` |

> Planner ghép `question` gốc + các `choice` trước đó + `choice` mới rồi chạy lại. Vẫn mơ hồ → trả `needs_clarification` với lựa chọn mới.
>
> **Câu đã được duyệt rồi** (cờ `reuse_approved`, `src/services/ticket_reuse.py`): `POST /tickets` và `/clarification` so câu hỏi + mọi câu trả lời với các ticket `published` của chính Manager đó, trên bản đã chuẩn hoá mà Planner đọc ("t11/26" = "T11.2026" = "tháng 11/2026"). Trùng → chạy lại SQL đã duyệt, không gọi LLM:
> - số không đổi → `published` ngay, giữ `approved_by` + `published_at` gốc, `report_context.rechecked_at` = lúc chạy lại;
> - số đã đổi → thẳng `awaiting_report_review`, `previous_report` (chỉ Analyst thấy) = bản đã duyệt lần trước;
> - chạy lỗi, hoặc câu nói mốc thời gian trôi ("tháng này", "tuần rồi") → đi đường thường.
>
> **Câu còn đang ở Analyst** (cùng cờ, `awaiting_plan_approval` / `awaiting_report_review`): trùng câu hỏi + câu trả lời + `grain` + `period_hint` + `priority` với ticket của chính Manager đó → trả **ticket đang chờ**, không tạo ticket mới, không gọi LLM. "Tháng này" chỉ tính là trùng trong cùng ngày (giờ Việt Nam). Với `/clarification`, `ticket.ticket_id` trả về **khác** id trên URL và ticket đang trả lời bị xoá (Analyst chưa từng thấy nó): client phải chuyển sang id mới.
>
> `TicketView.report_context` = `{channels, exclude_channels, asked_channels, asked_exclude_channels, asked_range, changed_by_analyst, rechecked_at}`: phạm vi thật của báo cáo, phạm vi app đọc ra từ câu hỏi (kế hoạch đầu tiên) và phần Analyst đã đổi (`channels`, `period`, `metric`, `grain`, `threshold` = ngưỡng cờ ROAS hoặc mức lọc, `ranking` = lấy mấy cái / từ đầu nào). Manager thấy thông báo này trước con số. Không chứa nội dung góp ý của Analyst.
> `asked_range` (cũng có ở `QueryPlan`, vắng khi lấy đủ) = `{start, end, grain, periods, kept}`: xu hướng dài hơn trần 12 kỳ thì plan lấy 12 kỳ trọn gần nhất và nói rõ phần bị cắt, thay vì hỏi lại.
> Tối đa **3 lượt** mỗi ticket; lượt thứ 4 → `409` (mục 2), không gọi LLM. Các `choice` đã gửi nằm ở `TicketView.clarifications`.
>
> **`confirm: true`** (chỉ hợp lệ khi ticket đang có `error.proposal`):
> - Dựng plan **từ proposal đã lưu ở server** (không lấy slot từ body), **không gọi LLM** → không tính `LLM_DAILY_CAP`, không ra `429` / `502`. Plan dựng xong vẫn qua Validator như thường → ticket `awaiting_plan_approval` (vẫn qua Gate 1)
> - Vẫn tính **1 lượt** trong `MAX_CLARIFICATIONS`; đã đủ 3 lượt → `409` như trên (kiểm trước). Lượt này ghi vào `TicketView.clarifications` dạng `"Xác nhận: <proposal.interpretation>"` (vd `"Xác nhận: Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?"`)
> - Ticket không có `proposal` (vd đang hiện chip `suggestions`) → `409`, ticket không đổi
> - Gửi kèm `choice` có giá trị → `422` (body sai schema, mục 2), ticket không đổi, không tính lượt
> - Câu ghép (câu gốc + `clarifications` + dòng `"Xác nhận: …"`) vượt **2000** ký tự → `422 invalid_request` (như nhánh `choice`), ticket không đổi, không tính lượt — để Gate 1 `revise` ghép lại câu này không vượt `PlannerTicket.question`
> - Lượt làm rõ **cuối cùng** (lượt thứ `MAX_CLARIFICATIONS`) **không bao giờ** trả `proposal` / plan chờ xác nhận: `[Đúng]` lúc đó luôn `409`, nên chỉ hiện câu hỏi lại chung
>
> **"Chat thêm"** = gửi `choice` như cũ (`confirm` bỏ trống / `false`): Planner chạy lại với LLM, proposal cũ bị bỏ.
>
> **UI (D)** khi ticket `needs_clarification`:
> - `error.proposal != null` → hiện `error.message` (= `proposal.interpretation`) + **2 nút** `[Đúng]` (gửi `{confirm: true}`) / `[Chat thêm]` (mở ô nhập, gửi `{choice}`)
> - `error.proposal == null` → chip `error.suggestions` như cũ. Ca **thiếu slot** cũng đi đường này (cùng format `Error`, không có `proposal`)

### `PlanDecision` (Gate 1)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → Planner sửa plan theo `feedback`: ra `ready` / `too_broad` thì tạo revision `+ 1` (cũ thành `superseded`), ticket về `awaiting_plan_approval` (xóa `error` / kết quả chạy cũ; `too_broad` mang `error` mới) → **lần approve sau phải gửi `plan.revision` mới**, gửi revision cũ → `409`. Ra `needs_clarification` / `unsupported` → `422` (mục 2), plan cũ giữ nguyên. Ticket `failed`: chỉ nhận `revise` / `reject` (lý do vào `ticket.feedback`); `approve` → `409` (plan đã chạy lỗi, phải sửa plan trước) |
| `revision` | `int` | ✅ | Phải = `QueryPlan.revision` hiện tại, sai → `409` |
| `confirmed_variants` | `string[]` (`query_id`) | bắt buộc khi plan `awaiting_variant_approval` + `approve` | Phải **đúng bằng** tập `query_id` có `kind = variant`: thiếu, thừa, hoặc gửi cho plan không có biến thể → `422` |
| `feedback` | `string` (≤ 2000) | bắt buộc khi `revise` / `reject` | `revise`: gửi cho Planner · `reject`: lưu vào `Ticket.feedback` cho Manager |

### `ReportDecision` (Gate 2)

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `action` | `"approve" \| "revise" \| "reject"` | ✅ | `revise` → `regenerate_report` (B) phân loại `feedback`: **trình bày lại** (cùng `evidence`, `DraftReport.revision + 1`, `report_id` mới, vẫn `awaiting_report_review`); **đòi đổi dữ liệu** (`requires_replan`) → server tự revise plan với cùng `feedback` như Gate 1 (plan `revision + 1`, plan cũ `superseded`, bỏ draft, về `awaiting_plan_approval`); **mơ hồ** → `422` (mục 2). Lỗi `422` thì draft cũ giữ nguyên |
| `revision` | `int` | ✅ | Revision của **plan** đã sinh ra `DraftReport` (= `evidence.plan_revision`), lệch → `409`. Không đổi khi revise chỉ trình bày lại draft |
| `report_revision` | `int \| null` | optional; **bắt buộc** khi có `insight_review`, hoặc khi draft có `business_insights` — mọi `action` (thiếu → `422`) | Revision của **draft** (= `DraftReport.revision`). Có gửi mà lệch → `409` (draft đã được trình bày lại); không gửi thì bỏ qua check. FE nên gửi để không approve nhầm draft cũ |
| `feedback` | `string` (≤ 2000) | bắt buộc khi `revise` / `reject` | `reject`: lưu vào `Ticket.feedback` cho Manager |
| `edited_summary` | `string` (1–8000) | optional; **bắt buộc** khi `approve` mà `DraftReport.summary_text = null` (thiếu → `422`) | Analyst sửa lời diễn giải trước khi publish; **không** sửa được số |
| `insight_review` | `InsightReview \| null` | optional (#146) | Duyệt 1 Business Insight. Chỉ đi với `action = "revise"` + `report_revision`, **không** kèm `edited_summary` (sai → `422` schema). Khi có field này, `feedback` **không** qua `regenerate_report` (summary giữ nguyên). Xem mục 5 › Business Insights |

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
| `clarifications` | `string[]` | ✅ (mặc định `[]`) | Các `choice` Manager đã gửi ở `/clarification`, theo thứ tự. **Mọi role** đều nhận (kể cả Analyst thiếu domain): Analyst ở Gate 1 thấy vì sao plan lệch câu gốc |

> **Quyền xem:** `manager` chỉ nhận `ticket`, `published_report`, `error`, `clarifications` (`error.message` chung chung, không lộ SQL / tên bảng; **có** `error.suggestions` / `error.proposal` khi `needs_clarification`). Field còn lại = `null`.
> Ở `GET /tickets`, `manager` chỉ nhận ticket có `created_by = X-User` (lọc ở server, không phải UI); ticket người khác không có trong danh sách.
> `analyst` không được cấp đủ domain của plan (mục 1 #15): `GET /tickets`, `GET /tickets/{id}` vẫn trả `ticket` (để thấy hàng đợi) nhưng `plan` = `draft_report` = `null` — không lộ SQL / số liệu qua đường này.

### `Ticket`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `ticket_id` | `string` (uuid) | ✅ | A | = LangGraph `thread_id` |
| `created_by` | `string` | ✅ | A (từ `X-User`) | |
| `question` | `string` | ✅ | D | |
| `status` | enum (mục 3) | ✅ | A (map từ state của B) | |
| `priority` | `"normal" \| "high"` | ✅ (mặc định `normal`) | A (copy từ `TicketCreate`) | Để sắp hàng đợi Analyst |
| `grain` | `"week" \| "month"` | ✅ (mặc định `month`) | A (copy từ `TicketCreate`) | Giữ lại để Planner chạy lại ở `/clarification` mà client không phải gửi lại |
| `period_hint` | `string \| null` | optional | A (copy từ `TicketCreate`) | Format theo `grain` như `TicketCreate` |
| `assigned_analyst` | `string \| null` | optional | A | Demo: `null` = ai trong hàng đợi cũng nhận được |
| `feedback` | `string \| null` | optional | A (từ `PlanDecision` / `ReportDecision`) | Lý do Analyst reject; **chỉ có khi `status = rejected`**, Manager thấy được |
| `created_at` / `updated_at` | `string` ISO-8601 | ✅ | A | |

### `QueryPlan`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `status` | enum (mục 3) | ✅ | B (planner + validator) | |
| `revision` | `int` ≥ 1 | ✅ | B | Tăng mỗi lần `revise` |
| `domains` | `("marketing" \| "sales")[]` | ✅ | B | `reconciled_roas` cần cả 2 |
| `metrics` | `string[]` | ✅ | B | vd `["ad_spend", "attributed_revenue", "reconciled_revenue", "reported_roas", "reconciled_roas"]`; metric dẫn xuất ghi rõ trong `operations` |
| `operations` | `Operation[]` | ✅ | B | Các bước xử lý sau khi query, theo thứ tự, vd `aggregate` → `join` → `ratio` |
| `params` | `PlanParams` | ✅ | B | Tham số chung bind vào mọi `PreparedQuery` |
| `summary` | `string` | ✅ | B (template) | Tóm tắt plan bằng lời, hiện đầu màn Gate 1 |
| `queries` | `PreparedQuery[]` | ✅ | B | 1 phần tử / domain × kỳ (thường 1 kỳ; có `compare_period` → 2 kỳ) |

**`Operation`**: `{ "op": "aggregate" | "join" | "ratio" | "flag_roas_gap" | "compare_period" | "query_metric" | "rank_metric" | "filter_metric" | "trend_analysis", "args": {…} }`
- vd `{"op": "join", "args": {"on": ["period", "campaign_id"], "how": "left"}}` (left từ Marketing, mục 1 #16) · `{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}`
- `{"op": "flag_roas_gap", "args": {}}` → **code** đánh cờ theo quy tắc cố định ở mục 1 #18, chỉ đọc `params.low_ratio`; sinh `reported_high`, `reconciled_low`, `flagged` trên từng `EvidenceRow` + `EvidenceBundle.thresholds`
- `{"op": "compare_period", "args": {"base": "2026-09", "target": "2026-10", "metrics": ["reconciled_roas"]}}` → **code xử lý**: Planner bind mẫu cho từng kỳ (mỗi kỳ 1 `PreparedQuery`, `kind = template`), executor chạy riêng, aggregator so sánh → `EvidenceBundle.comparisons`. **Không** tạo biến thể
- `{"op": "query_metric", "args": {"metric": "ad_spend", "scope": "total" | "campaign", "adjustment"?: ManagerAmount}}` → **code** tính tổng (`build_metric_evidence`) + bảng theo campaign (`EvidenceBundle.metric_table`); `summary_text` render tất định, Gate 2 chỉ nhận `edited_summary` đúng bản render
- `{"op": "rank_metric", "args": {"metric": "ad_spend", "limit": 1–100, "direction": "desc" | "asc"}}` → **code** (`build_rank_table`): lấy `metric_table`, bỏ dòng `value = null`, sắp theo `value` theo `direction` (bằng nhau thì `campaign_id` tăng dần), cắt `limit` dòng → `EvidenceBundle.metric_table` theo **thứ tự hạng**; `summary_text` render tất định (`src/services/rank_report.py`), Gate 2 chỉ nhận `edited_summary` đúng bản render
- `{"op": "filter_metric", "args": {"metric": "ad_spend", "operator": "gt" | "gte" | "lt" | "lte" | "eq", "value": "20000000", "unit": "VND" | "ratio"}}` → **code** (`build_filter_table`): lấy `metric_table`, bỏ dòng `value = null`, giữ dòng có `value <operator> value` (ROAS so trên giá trị **đã làm tròn** 2 chữ số, đúng số hiện trong bảng và lời tóm tắt), sắp `value` giảm dần (bằng nhau thì `campaign_id` tăng dần) → `EvidenceBundle.metric_table`; `summary_text` render tất định (`src/services/filter_report.py`), Gate 2 chỉ nhận `edited_summary` đúng bản render. `value` là **chuỗi Decimal** (không mũ) để không mất chữ số; `unit` phải khớp metric (`ratio` cho ROAS, `VND` cho metric tiền)
- `{"op": "trend_analysis", "args": {"metric": "ad_spend", "periods": ["2026-08", "2026-09", "2026-10"]}}` → **code** (`build_trend_table`): plan có 1 query / domain / kỳ (3–12 kỳ liên tiếp, `periods` tăng dần, khớp `query.period`); **mỗi kỳ tính riêng bằng đúng luật của `metric_table`** (join `period × campaign_id`, Marketing thiếu dòng Sales → doanh thu đối soát 0, ROAS làm tròn theo campaign) → `EvidenceBundle.trend_table`; `summary_text` render tất định (`src/services/trend_report.py`) chỉ liệt kê số theo thứ tự kỳ, **không** nhận xét tăng / giảm; Gate 2 chỉ nhận `edited_summary` đúng bản render
- **Format số trong `summary_text` của 4 intent INT-02** (✅ B chốt 02/12): tiền VND dùng `.` ngăn nghìn, `,` thập phân, bỏ số 0 thừa, vd `400.000.000 VND`, `1.234,5 VND` (áp cho cả ngưỡng của `filter_metric`); ROAS / tỷ lệ (`lần`) giữ nguyên, vd `2.50 lần`. Chỉ đổi lời tóm tắt: `value` / `values` / `totals` trong JSON `MetricTable` / `TrendTable` vẫn là **chuỗi Decimal**, không đổi. Gate 2 vẫn chỉ nhận `edited_summary` đúng bản render (`src/services/metric_report.py` → `format_value`)

**`PlanParams`**

| Field | Type | Bắt buộc | Ghi chú |
|-------|------|----------|---------|
| `grain` | `"week" \| "month"` | ✅ | Mặc định `month`. Quyết định format `period` (`YYYY-MM` / `YYYY-Www`) và biểu thức `GROUP BY` trong SQL mẫu |
| `period_start` / `period_end` | `string` `YYYY-MM-DD` | ✅ | Kỳ chính (target), nửa mở `[start, end)`. Tham số của mẫu |
| `compare_start` / `compare_end` | `string` `YYYY-MM-DD` | chỉ khi có `compare_period` | Kỳ so sánh (base), nửa mở. Bind vào **cùng mẫu** như kỳ chính (thay `period_start/end`) → thêm 1 `PreparedQuery` / domain, vẫn `kind = template` |
| `channels` | `string[] \| null` | optional | **Tham số của mẫu** (bind sẵn, đổi kênh không tạo biến thể). `null` = mọi kênh. Lọc qua `marketing.campaigns.channel` trong query Marketing; Sales tự rơi theo khi left join |
| `exclude_channels` | `string[] \| null` | optional | **Tham số của mẫu**, dùng cùng `channels`: tập kênh lấy = kênh được chọn (`channels`, `null` = mọi kênh) **trừ** `exclude_channels`. `null` = không loại kênh nào. Ví dụ “bỏ qua Facebook” → `channels: null, exclude_channels: ["facebook"]`. Planner chuẩn hóa mã kênh theo seed Marketing MVP2, gộp tên trùng, trả `needs_clarification` nếu một kênh thuộc cả hai danh sách và `unsupported` nếu mã loại chưa được hỗ trợ. Cùng bộ lọc áp dụng cho cả hai kỳ so sánh. |
| `attribution` | `"linear"` | ✅ | Demo chỉ Linear (mục 1 #17) |
| `low_ratio` | `number` trong `(0, 1]` | chỉ khi có `flag_roas_gap` | Mặc định `0.7` (mục 1 #18). Param của **code** (aggregator), không bind vào SQL → đổi giá trị **không** tạo biến thể |
| `currency` | `string` | ✅ | vd `"VND"`; 2 domain phải trùng (mục 1 #9) |

> **`as_of_date`** (mốc ghi nhận refund của Net Sales, mục 1 #17) **không** nằm trong `PlanParams` / API: là tham số bind của mẫu Sales,
> lấy từ `catalog/template_manifest.yaml` (mặc định `2026-12-05`), nằm trong bindings server giữ theo `query_id` (xem `PreparedQuery.sql`).
> Tham số SQL của từng mẫu: Marketing `grain, period_start, period_end, channels, exclude_channels` · Sales `grain, period_start, period_end, as_of_date`.

### `PreparedQuery`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `query_id` | `string` | ✅ | B | vd `"q_mkt_1"` |
| `domain` | `"marketing" \| "sales"` | ✅ | B | |
| `period` | `string` (`YYYY-MM` / `YYYY-Www`) | ✅ | B | Kỳ query này lấy. Có `compare_period` → mỗi domain 2 query (kỳ chính + kỳ so sánh) |
| `source` | `"postgres"` | ✅ | B (từ catalog) | Cả 2 domain đều Postgres (mục 1 #2); giữ field để sau thêm nguồn khác |
| `template_id` / `template_version` | `string` / `int` | ✅ | B (ngân hàng SQL) | Mẫu gốc đã duyệt |
| `kind` | `"template" \| "variant"` | ✅ | B | `variant` = LLM đã chỉnh SQL mẫu |
| `sql` | `string` | ✅ | B | SQL mẫu sẽ chạy, **giữ placeholder `:param`** (vd `:period_start`, `:as_of_date`), **Analyst xem được**. Giá trị bind server giữ riêng theo `query_id`, chỉ gắn lúc Executor chạy, không ra API |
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
| `thresholds` | `{<period>: {reported_roas_median: number, low_ratio: number, campaigns_with_spend: int}}` | optional | B (**code**) | Chỉ khi plan có `flag_roas_gap`; để Analyst kiểm vì sao campaign bị / không bị đánh cờ |
| `metric_table` | `MetricTable \| null` | optional | A (**code**, `build_metric_table` / `build_rank_table`) | Khi plan `query_metric` (mọi campaign, theo `campaign_id`) hoặc `rank_metric` (top `limit`, theo hạng) hoặc `filter_metric` (dòng thỏa ngưỡng, `value` giảm dần); `null` / thiếu key với plan khác và ticket cũ |
| `trend_table` | `TrendTable \| null` | optional | A (**code**, `build_trend_table`) | Chỉ khi plan `trend_analysis`; `null` / thiếu key với plan khác và ticket cũ |
| `checks` | `{grain: "pass" \| "fail", number: "pass" \| "fail" \| "skipped"}` | ✅ | C + B | `number` = số trong lời diễn giải khớp `rows` |

**`EvidenceRow`**: `{ "period": "2026-10", "campaign_id": "tt_3007", "campaign_name": "TikTok Awareness", "channel": "tiktok", "ad_spend": 100000000, "attributed_revenue": 650000000, "reconciled_revenue": 260000000, "reported_roas": 6.5, "reconciled_roas": 2.6, "reported_high": true, "reconciled_low": true, "flagged": true, "currency": "VND" }`
- 1 dòng = 1 `period` × 1 `campaign_id` (key join); `campaign_name`, `channel` từ `marketing.campaigns`
- `period` theo `params.grain`: `"2026-10"` (month) hoặc `"2026-W43"` (week)
- `attributed_revenue`: Marketing, doanh thu nền tảng ads tự báo · `reconciled_revenue`: Sales, Net Sales × `credit_weight` (mục 1 #17)
- `reported_roas = attributed_revenue / ad_spend` · `reconciled_roas = reconciled_revenue / ad_spend`, làm tròn 2 chữ số
- Campaign có spend nhưng **không có đơn** (left join không khớp) → `reconciled_revenue = 0` (`COALESCE`), `reconciled_roas = 0`
- **Chỉ** `ad_spend = 0` mới ra `reported_roas = reconciled_roas = null` (không chia cho 0); dòng này **không** vào trung vị và **không** bị đánh cờ (`reported_high = reconciled_low = flagged = false`)
- `reported_high`, `reconciled_low`, `flagged` chỉ có khi plan có `flag_roas_gap` (quy tắc mục 1 #18), so với `thresholds[period]`

**`Comparison`**: `{ "campaign_id": "fb_1024", "metric": "reconciled_roas", "base_period": "2026-09", "target_period": "2026-10", "base_value": 4.0, "target_value": 4.5, "diff": 0.5 }`
- `diff = target_value − base_value`, tính bằng **code**; `summary_text` chỉ diễn giải lại, số phải khớp (Number check)
- Campaign không có dòng ở 1 kỳ (vd mới chạy tháng 10) → value kỳ đó = `null`, `diff = null`

**`ManagerAmount`** = `{ "op": "add" | "subtract", "amount": "20000000", "note"?: "ngân sách dự phòng" }`: số tiền Manager tự đưa vào ("chi phí tháng 10 trừ đi 20 triệu dự phòng"), **không có trong dữ liệu**. Code đọc từ câu hỏi (`src/agents/manager_amount.py`), LLM không thấy. Chỉ cho 1 số tiền, cộng / trừ vào 1 con số VND (`scope = "total"`) của 1 kỳ; dạng khác (%, ROAS, từng chiến dịch, 1 trong 2 kỳ) → `unsupported`. Có nó thì `MetricTable.adjustment` = `ManagerAmount` + `"result"` (= `total` ± `amount`, là câu trả lời) và `summary_text` nói rõ số nào "do Manager đưa vào"; `rows` + `total` vẫn là số từ dữ liệu.

**`MetricTable`** (`total` = số chung của cả bảng, chỉ khi `scope = "total"`; ROAS chung = Σ doanh thu / Σ chi phí): `{ "metric": "reconciled_roas", "period": "2026-10", "unit": "ratio", "total": "3.11", "rows": [{ "campaign_id": "fb_1024", "campaign_name": "FB Q4 Retarget", "channel": "facebook", "value": "4.00" }, { "campaign_id": "gg_2031", "campaign_name": "GG Search", "channel": "google", "value": "0.00" }] }`
- Bảng 1 metric × 1 kỳ, **1 dòng / campaign**, sắp theo `campaign_id`; có cả khi `scope = total` (lời tóm tắt nêu tổng, bảng nêu từng campaign)
- Cùng luật với phần tính tổng (`build_metric_evidence`): campaign lấy từ Marketing khi metric dùng Marketing (left join), ngược lại từ Sales; campaign chỉ có ở Sales bị bỏ với `reconciled_roas`
- Metric thô: giá trị của chính campaign · ROAS: doanh thu / `ad_spend` của campaign, làm tròn 2 chữ số (half-up); Marketing không có dòng Sales → doanh thu đối soát = 0; `ad_spend = 0` → `value = null`
- `unit`: `"VND"` cho metric tiền, `"ratio"` cho ROAS (lần)
- `campaign_name`, `channel`: từ kết quả Marketing; metric chỉ Sales (vd `reconciled_revenue`) → `null`
- `value` là **chuỗi số thập phân** trong JSON (`Decimal`, không qua float để khớp đúng số trong lời tóm tắt), `null` khi không chia được
- Không dùng `EvidenceRow`: model đó bắt đủ cột của cả 2 domain → phải điền 0 giả cho domain không được query

**`TrendTable`**: `{ "metric": "ad_spend", "unit": "VND", "periods": ["2026-08", "2026-09", "2026-10"], "rows": [{ "campaign_id": "fb_1", "campaign_name": "FB A", "channel": "facebook", "values": ["100", "120", null] }, { "campaign_id": "gg_1", "campaign_name": "GG B", "channel": "google", "values": [null, "80", "90"] }], "totals": ["100", "200", "90"] }`
- `values[i]` / `totals[i]` ứng với `periods[i]`; mọi dòng và `totals` có đúng `len(periods)` phần tử
- `rows`: mọi campaign xuất hiện ở **ít nhất 1 kỳ**, sắp theo `campaign_id`; kỳ campaign không có dòng (ở nguồn nền: Marketing khi metric dùng Marketing, ngược lại Sales) → `null`; ROAS có `ad_spend = 0` → `null`
- `totals[i]`: metric trên các campaign của kỳ đó (metric thô = tổng; ROAS = Σ doanh thu / Σ `ad_spend`, làm tròn 2 chữ số); kỳ không có campaign hoặc ROAS có Σ spend = 0 → `null`
- `campaign_name`, `channel`: từ kết quả Marketing, lấy kỳ mới nhất có tên; metric chỉ Sales → `null`
- Số là **chuỗi Decimal** trong JSON như `MetricTable.value`; `summary_text` hiện `null` thành chữ: ROAS → `không chi tiền`, chi phí / doanh thu quy gán → `không chạy`, doanh thu đối soát → `không có số liệu`; đơn vị đứng sau số cuối, vd `"100 → 120 VND → không chạy"`; tên campaign không kèm mã, trừ khi trùng tên; tiền ≥ 1000 trong `summary_text` có dấu ngăn nghìn theo rule format số ở mục `Operation` (✅ B chốt 02/12), vd `"1.200.000 → 980.500 VND → không chạy"`

### `DraftReport` (chờ Gate 2)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `report_id` | `string` | ✅ | B | Đổi mỗi lần Gate 2 `revise` trình bày lại |
| `revision` | `int` ≥ 1 | ✅ (mặc định `1`) | A | Revision của draft, tách khỏi `plan_revision`: draft mới sau Gate 1 approve = `1`, mỗi lần Gate 2 `revise` trình bày lại `+ 1` |
| `summary_text` | `string \| null` | ✅ (nullable) | B (writer template cho UC03) | `null` khi `checks.number = fail` → Analyst tự viết qua `edited_summary` |
| `evidence` | `EvidenceBundle` | ✅ | B | |
| `chart_choice` | `ChartChoice \| null` | optional | C | #144/#148: lựa chọn đã kiểm theo allowlist của draft; cờ tắt hoặc không có dữ liệu → `null`; ticket cũ được phép thiếu field |
| `business_insights` | `BusinessInsights` | optional (#146) | B | **Vắng hẳn key** khi cờ `BUSINESS_INSIGHTS_ENABLED` tắt, LLM lỗi / timeout / hết `LLM_DAILY_CAP` / trả rỗng → FE phải xử lý cả trường hợp không có key. Xem mục 5 › Business Insights |

### `PublishedReport` (Manager đọc)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `report_id` | `string` | ✅ | B | = `DraftReport.report_id` |
| `summary_text` | `string` | ✅ | B / Analyst | Bản cuối (đã áp `edited_summary` nếu có) |
| `rows` | `EvidenceRow[]` | ✅ | B | Copy từ evidence, **đóng băng** |
| `comparisons` | `Comparison[]` | optional | B | Copy từ evidence khi có `compare_period` |
| `thresholds` | như `EvidenceBundle.thresholds` | optional | B | Copy từ evidence khi có `flag_roas_gap`, để Manager biết "cao" / "thấp" nghĩa là gì |
| `metric_table` | `MetricTable \| null` | optional | A | Copy từ evidence khi plan `query_metric` / `rank_metric` / `filter_metric`, **đóng băng**; report publish trước khi có field này đọc ra `null` |
| `trend_table` | `TrendTable \| null` | optional | A | Copy từ evidence khi plan `trend_analysis`, **đóng băng**; report publish trước khi có field này đọc ra `null` |
| `chart_choice` | `ChartChoice \| null` | optional | C | Copy nguyên từ draft đã duyệt ở Gate 2, **đóng băng**; không gọi LLM khi publish hoặc Manager đọc |
| `sources` | `{domain, tables: string[], metric_definition, template_id}[]` | ✅ | B (catalog) | `tables` là mảng vì 1 query đọc nhiều bảng (vd Sales: `orders`, `refunds`, `order_attribution`). **Không có `sql`** (Manager không cần) |
| `approved_by` / `published_at` | `string` | ✅ | A | Audit |
| `business_insights` | `PublishedInsight[]` | optional (#146) | B / Analyst | Chỉ insight DA đã `verified` đúng `report_revision` + `content_hash` (bản đã sửa nếu DA edit), **đóng băng**. Vắng hẳn key khi không có insight nào được verify. Manager thấy y hệt Analyst |

### Business Insights — #146

Bổ sung **tùy chọn** cho draft sau Gate 1, sinh bằng **1 lượt** `get_llm("generate")` từ claim đã kiểm chứng
(`verified_claim_catalog.py`), không tăng lượt LLM của Planner. Bật bằng env `BUSINESS_INSIGHTS_ENABLED=1`
(mặc định **tắt** → mọi response y hệt trước #146), timeout `BUSINESS_INSIGHTS_TIMEOUT_SECONDS` (mặc định 15s).
Lỗi LLM **không bao giờ chặn** Gate 1 / Gate 2: draft vẫn tạo, chỉ thiếu `business_insights`.

**`BusinessInsights`** (trong `DraftReport`)

| Field | Type | Ghi chú |
|-------|------|---------|
| `evidence_id` | `string` | Định danh bộ bằng chứng (claim catalog) mà insight bám vào |
| `insights` | `BusinessInsight[]` | Có thể rỗng (DA đã `remove` hết) |

**`BusinessInsight`**

| Field | Type | Ghi chú |
|-------|------|---------|
| `insight_id` | `string` | Ổn định qua `edit`; đổi khi `regenerate` |
| `text` | `string` (1–8000) | Lời insight |
| `next_analysis` | `string \| null` | Gợi ý phân tích tiếp |
| `claim_refs` | `string[]` (1–32, không trùng) | Khóa trong `verified_claims` của endpoint evidence |
| `operands` | `{claim_ref, subject, metric, periods: string[]}[]` | Đối tượng / metric / kỳ của từng claim → FE **focus biểu đồ** khi đọc insight |
| `verdict` | `"supported" \| "uncertain" \| "unsupported"` | Code tự chấm theo số liệu; `unsupported` **không verify được** (phải `edit` / `remove`) |
| `review_status` | `"pending" \| "verified"` | |
| `report_revision` | `int` | = `DraftReport.revision` lúc gắn insight |
| `content_hash` | `string` (sha256 hex) | Hash nội dung (`text`, `next_analysis`, `claim_refs`); gửi lại khi `verify` |
| `verification` | `{verified_by, verified_at, reason, evidence_id, evidence_refs, report_revision, content_hash} \| null` | Biên nhận khi DA verify |

**`PublishedInsight`** (trong `PublishedReport`): `{insight_id, text, next_analysis, claim_refs, operands}`.

**`InsightReview`** (`ReportDecision.insight_review`, phân biệt theo `action`)

| `action` | Field | Kết quả |
|----------|-------|---------|
| `verify` | `insight_id`, `content_hash`, `evidence_refs` (= `claim_refs` của insight), `reason?` | Insight → `verified`, **giữ** `DraftReport.revision`. Sai `content_hash` / `evidence_refs`, hoặc insight `unsupported` → `422 invalid_request` |
| `edit` | `insight_id`, `text`, `claim_refs`, `next_analysis?` | Thay nội dung (giữ `insight_id`, code chấm lại `verdict`); `claim_refs` ngoài catalog → `422` |
| `remove` | `insight_id?` (`null` = bỏ hết) | Bỏ insight |
| `regenerate` | — (bắt buộc `feedback` ở `ReportDecision`) | Gọi lại LLM insight với `feedback`; LLM không sinh được → `502 report_regeneration_error`, hết cap → `429`, draft cũ giữ nguyên |

`edit` / `remove` / `regenerate` tạo `DraftReport.revision + 1` và đưa **mọi** insight về `pending` (phải verify lại).
`revise` bằng `feedback` thường (không `insight_review`) mà cùng evidence → giữ insight nhưng về `pending`.

**Publish**: draft có `business_insights` thì mọi decision Gate 2 (kể cả `approve` / `reject`) bắt buộc `report_revision`. Còn insight chưa verify / `unsupported` /
lệch revision → `approve` bị **`422 invalid_request`** ("Còn N/M Business Insight chưa xác minh…"), ticket không đổi: DA phải
`verify` hoặc `remove` hết (từ 2026-12-16; trước đó bị lọc bỏ im lặng). Không chặn khi draft không có `business_insights`
(cờ tắt / LLM insight lỗi) hoặc đã bỏ hết (`insights: []`). Grounding `edited_summary` được kiểm trước.

**`TicketView.insight_gate`** (chỉ Analyst đủ quyền, khi draft có `business_insights`, còn lại `null`):
`{total, publishable, blocking}`: cùng điều kiện với publish; UI khoá nút Duyệt khi `blocking > 0`.

**`InsightEvidence`** (`GET /report/insights/evidence`): `{report_revision, evidence_id, verified_claims: {<claim_ref>: {…claim, operands: [...]}}}`.

Ví dụ body verify:

```json
{
  "action": "revise", "revision": 1, "report_revision": 1,
  "insight_review": {
    "action": "verify", "insight_id": "3f2a…", "content_hash": "9b1c…(64 hex)", "evidence_refs": ["claim_01"]
  }
}
```

### `ChartChoice` — #144/#148

Backend triển khai đề xuất `chart_choice` của PR #148 (`docs/chart-rules.md` tại `8c223011`),
thay cho bản phác thảo nhiều panel `dashboard_spec` trong #144. Không có hai field song song.

| Field | Type | Ghi chú |
|---|---|---|
| `id` | `string` | ID ổn định, nằm trong `allowed_charts` của đúng report |
| `kind` | `kpi`, `hbar`, `hbar_grouped`, `column`, `column_grouped`, `diverging_bar`, `line`, `donut`, `histogram`, `table` | Khớp hậu tố ID; không có scatter khi FE chưa hỗ trợ |
| `intent` | `single_value`, `ranking`, `comparison`, `change_over_time`, `part_to_whole`, `distribution`, `correlation`, `deviation`, `lookup` | Ý câu hỏi; lỗi output không có intent hợp lệ thì dùng intent của biểu đồ dự phòng |
| `source` | `"llm" \| "fallback"` | `fallback` khi hết quota, lỗi/timeout provider, JSON sai hoặc ID ngoài allowlist |

- `DASHBOARD_LLM=false` mặc định: không gọi LLM chọn biểu đồ, `chart_choice=null`; mock Planner cũng không gọi bước này.
- Khi bật: sau query và build draft thành công, gọi `model_classify` tối đa một lần, temperature 0, không SDK retry;
  timeout 10 giây, tính vào `LLM_DAILY_CAP` hiện có. Hết cap thì dùng rule, không biến báo cáo đã chạy thành lỗi 429.
- Prompt chỉ chứa câu hỏi gốc và danh sách `{id, kind, intents, title}` do code sinh; không gửi SQL, giá trị query,
  tên campaign, toàn bộ evidence hoặc lời diễn giải. LLM chỉ trả `{chart_id, intent}`; không nhận thêm field.
- ROAS không có donut/tổng theo kênh; line cần ≥ 3 kỳ; line campaign tối đa 6 đường;
  donut cần 2–5 phần dương; bảng ở cuối allowlist; report rỗng không gọi LLM.
- Fallback ưu tiên theo intent hợp lệ, sau đó biểu đồ đầu không phải KPI/table, sau đó phần tử đầu của allowlist.
- Gate 2 revise chỉ trình bày lại giữ lựa chọn khi evidence không đổi; chọn lại biểu đồ theo feedback để Future Work.
  Replan bỏ draft cũ như trước. Gate 1/Gate 2, RBAC và kiểm số giữ nguyên.
- Gate 2 và màn Manager truyền `chart_choice?.id` vào `buildDashboard()`. KPI/table dùng dashboard mặc định.
  Gate 2 ghi “AI gợi ý” khi biểu đồ chính đang hiển thị đến từ lựa chọn của LLM, và “Theo rule” khi dùng rule.

### `Error` / `HealthResponse`

| Model | Field | Type | Bắt buộc | Ghi chú |
|-------|-------|------|----------|---------|
| `Error` | `code` | `string` | ✅ | `needs_clarification`, `unsupported`, `write_not_allowed`, `forbidden`, `too_broad`, `source_error`, `grain_error` |
| | `message` | `string` | ✅ | Tiếng Việt, hiện thẳng lên UI |
| | `suggestions` | `string[]` | optional | Chip lựa chọn (`needs_clarification`, `too_broad`) |
| | `proposal` | `Proposal \| null` | optional | Chỉ với `needs_clarification` khi LLM điền **đủ slot** nhưng guard không kiểm được (mục 1 #19); khi có thì `message = proposal.interpretation`. Thiếu slot / chặn cứng → `null` |
| | `denied_domains` | `string[]` | optional | Chỉ cho `forbidden` (body của HTTP `403`) |
| `HealthResponse` | `status` | `"ok"` | ✅ | Giữ như `src/main.py` hiện tại |

**`Proposal`**: `{ "interpretation": string, "slots": { "metric": string, "period": string, "channels": string[] | null, "exclude_channels": string[] | null } }`
- `interpretation`: câu tiếng Việt **code sinh từ `slots` theo template** (không lấy lời LLM) → câu hiện cho Manager luôn khớp đúng plan sẽ dựng
- Template (#120): `"Ý bạn là: <nhãn metric tiếng Việt từ catalog> <kỳ>, <phạm vi kênh>?"` — kỳ dạng `tháng 10/2026` (grain tháng), dải tháng `tháng 8–9/2026` / `tháng 11/2026–1/2027` (bỏ số 0 đầu) hoặc `Q3/2026`; phạm vi kênh `không tính X và Y` (`exclude_channels`) hoặc `chỉ kênh X` (`channels`), có cả hai → `chỉ kênh X, không tính Y`, mọi kênh không loại thì bỏ cả cụm `, <phạm vi kênh>`. Vd `"Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?"`
- Kỳ theo tuần giữ nguyên nhãn dạng `2026-W43`. Tên kênh hiển thị lấy từ bảng cố định trong code (`facebook` → `Facebook`, `google` → `Google`, `tiktok` → `TikTok`, `email` → `Email`)
- Có `proposal` vẫn **kèm `suggestions`** (luật `Error`: `needs_clarification` bắt buộc `suggestions`); UI **ưu tiên 2 nút** `[Đúng]` / `[Chat thêm]` khi `proposal != null`
- `slots`: cùng nghĩa với field cùng tên ở `QueryPlan` / `PlanParams` (`period` theo `grain`, `channels: null` = mọi kênh, `exclude_channels: null` = không loại kênh nào). Server lưu proposal theo ticket; `confirm: true` dựng plan từ bản đã lưu này

---

## 6. Ví dụ JSON

> Số liệu minh họa; số thật xem `golden/uc03_cases.yaml`. Bảng minh họa (Postgres, tên cột theo `catalog/marketing_contract.md`, `catalog/sales_contract.md`):
> `marketing.ad_spend(spend_date, campaign_id, spend, attributed_revenue)` · `marketing.campaigns(campaign_id, campaign_name, channel)` ·
> `sales.orders(order_id, order_date, order_status, gross_amount, discount_amount)` · `sales.refunds(order_id, refunded_at, refund_amount)` ·
> `sales.order_attribution(order_id, campaign_id, credit_weight)`.

### 6.1 Ví dụ chính — UC03: Reported ROAS cao nhưng Reconciled ROAS thấp

**① Manager tạo ticket**

```http
POST /api/v1/tickets
X-Role: manager
X-User: mgr_01
```
```json
{ "question": "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" }
```

**② Response cho Manager** (không thấy plan):

```json
{
  "ticket": { "ticket_id": "7a2b...0001", "created_by": "mgr_01", "status": "awaiting_plan_approval", "...": "..." },
  "plan": null, "draft_report": null, "published_report": null, "error": null
}
```

**③ Analyst mở plan** — `GET /api/v1/tickets/7a2b...0001/plan` với `X-User: ana_all` (RBAC pass).
**Vừa khít**: cả 2 mẫu chỉ cần điền tham số → `kind = template`, plan `awaiting_approval`. Đánh cờ là việc của code (`flag_roas_gap`), không đụng SQL.
> `sql` dưới đây viết sẵn giá trị cho dễ đọc; API thật trả SQL còn `:param` (mục 5 › `PreparedQuery`).

```json
{
  "status": "awaiting_approval",
  "revision": 1,
  "domains": ["marketing", "sales"],
  "metrics": ["ad_spend", "attributed_revenue", "reconciled_revenue", "reported_roas", "reconciled_roas"],
  "operations": [
    { "op": "aggregate",     "args": { "by": ["period", "campaign_id"] } },
    { "op": "join",          "args": { "on": ["period", "campaign_id"], "how": "left" } },
    { "op": "ratio",         "args": { "name": "reported_roas",   "num": "attributed_revenue", "den": "ad_spend" } },
    { "op": "ratio",         "args": { "name": "reconciled_roas", "num": "reconciled_revenue",            "den": "ad_spend" } },
    { "op": "flag_roas_gap", "args": {} }
  ],
  "params": { "grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01",
              "channels": null, "attribution": "linear", "low_ratio": 0.7, "currency": "VND" },
  "summary": "Lấy chi phí và doanh thu nền tảng ads tự báo theo campaign (Marketing), Net Sales phân bổ Linear theo campaign (Sales), tháng 10/2026; ghép theo tháng × campaign, tính Reported ROAS và Reconciled ROAS, rồi đánh cờ campaign có Reported ROAS ≥ trung vị nhưng Reconciled ROAS < 0,7 × Reported ROAS.",
  "queries": [
    {
      "query_id": "q_mkt_1", "domain": "marketing", "period": "2026-10", "source": "postgres",
      "template_id": "mkt_spend_by_campaign", "template_version": 4, "kind": "template",
      "sql": "SELECT to_char(s.spend_date, 'YYYY-MM') AS period, s.campaign_id, c.campaign_name, c.channel, SUM(s.spend) AS ad_spend, SUM(s.attributed_revenue) AS attributed_revenue FROM ad_spend s JOIN campaigns c ON c.campaign_id = s.campaign_id WHERE s.spend_date >= '2026-10-01' AND s.spend_date < '2026-11-01' GROUP BY 1, 2, 3, 4",
      "diff_from_template": null, "variant_reason": null,
      "est_cost": { "rows_scanned": 12400 }
    },
    {
      "query_id": "q_sales_1", "domain": "sales", "period": "2026-10", "source": "postgres",
      "template_id": "sales_net_sales_by_campaign_linear", "template_version": 3, "kind": "template",
      "sql": "SELECT to_char(o.order_date, 'YYYY-MM') AS period, a.campaign_id, SUM((o.gross_amount - o.discount_amount - COALESCE(r.refund_30d, 0)) * a.credit_weight) AS reconciled_revenue FROM orders o JOIN order_attribution a ON a.order_id = o.order_id LEFT JOIN (SELECT rf.order_id, SUM(rf.refund_amount) AS refund_30d FROM refunds rf JOIN orders o2 ON o2.order_id = rf.order_id WHERE rf.refunded_at < o2.order_date + INTERVAL '30 days' GROUP BY rf.order_id) r ON r.order_id = o.order_id WHERE o.order_status = 'completed' AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01' GROUP BY 1, 2",
      "diff_from_template": null, "variant_reason": null,
      "est_cost": { "rows_scanned": 58210 }
    }
  ]
}
```

**④ Gate 1 — Analyst approve** (không có biến thể nên không cần `confirmed_variants`):

```http
POST /api/v1/tickets/7a2b...0001/plan/decision
X-Role: analyst
X-User: ana_all
```
```json
{ "action": "approve", "revision": 1 }
```

→ `ticket.status = "awaiting_report_review"`, có `draft_report`.
4 campaign có spend → trung vị `reported_roas` của `[3.5, 5.0, 6.0, 6.5]` = **5.5**; "thấp" khi `reconciled_roas < 0.7 × reported_roas`:

```json
{
  "report_id": "rp_0001",
  "revision": 1,
  "summary_text": "Tháng 10/2026 có 1 campaign Reported ROAS cao nhưng Reconciled ROAS thấp: TikTok Awareness — nền tảng báo ROAS 6,5 nhưng đối soát với Net Sales chỉ còn 2,6 (dưới 0,7 × 6,5 = 4,55). \"Cao\" là từ trung vị 5,5 của 4 campaign có chi tiêu trở lên. FB Prospecting có Reconciled ROAS 0 (chưa có đơn) nhưng Reported ROAS 5,0 dưới trung vị nên không bị đánh cờ.",
  "evidence": {
    "plan_revision": 1,
    "domain_results": [ { "query_id": "q_mkt_1", "...": "bảng thô" }, { "query_id": "q_sales_1", "...": "bảng thô" } ],
    "rows": [
      { "period": "2026-10", "campaign_id": "fb_1024", "campaign_name": "FB Q4 Retarget",      "channel": "facebook", "ad_spend": 300000000, "attributed_revenue": 1800000000, "reconciled_revenue": 1350000000, "reported_roas": 6.0, "reconciled_roas": 4.5, "reported_high": true,  "reconciled_low": false, "flagged": false, "currency": "VND" },
      { "period": "2026-10", "campaign_id": "gg_2031", "campaign_name": "Google Search Brand", "channel": "google",   "ad_spend": 400000000, "attributed_revenue": 1400000000, "reconciled_revenue": 1240000000, "reported_roas": 3.5, "reconciled_roas": 3.1, "reported_high": false, "reconciled_low": false, "flagged": false, "currency": "VND" },
      { "period": "2026-10", "campaign_id": "fb_1031", "campaign_name": "FB Prospecting",      "channel": "facebook", "ad_spend": 200000000, "attributed_revenue": 1000000000, "reconciled_revenue": 0,          "reported_roas": 5.0, "reconciled_roas": 0,   "reported_high": false, "reconciled_low": true,  "flagged": false, "currency": "VND" },
      { "period": "2026-10", "campaign_id": "tt_3007", "campaign_name": "TikTok Awareness",    "channel": "tiktok",   "ad_spend": 100000000, "attributed_revenue": 650000000,  "reconciled_revenue": 260000000,  "reported_roas": 6.5, "reconciled_roas": 2.6, "reported_high": true,  "reconciled_low": true,  "flagged": true,  "currency": "VND" }
    ],
    "thresholds": { "2026-10": { "reported_roas_median": 5.5, "low_ratio": 0.7, "campaigns_with_spend": 4 } },
    "checks": { "grain": "pass", "number": "pass" }
  }
}
```

> Đối chiếu từng dòng: FB Q4 Retarget cao (6,0 ≥ 5,5) nhưng 4,5 ≥ 0,7 × 6,0 = 4,2 → không thấp · Google Search Brand không cao (3,5) ·
> FB Prospecting thấp (0 < 3,5) nhưng không cao (5,0) · TikTok Awareness cao (6,5) **và** thấp (2,6 < 4,55) → `flagged`.

**⑤ Gate 2 — Analyst approve** → `POST /api/v1/tickets/7a2b...0001/report/decision`:

```json
{ "action": "approve", "revision": 1 }
```

→ `ticket.status = "published"`, Manager `GET /tickets/7a2b...0001` thấy:

```json
{
  "report_id": "rp_0001",
  "summary_text": "Tháng 10/2026 có 1 campaign Reported ROAS cao nhưng Reconciled ROAS thấp: TikTok Awareness ...",
  "rows": [ "...như evidence.rows..." ],
  "thresholds": { "2026-10": { "reported_roas_median": 5.5, "low_ratio": 0.7, "campaigns_with_spend": 4 } },
  "sources": [
    { "domain": "marketing", "tables": ["marketing.ad_spend", "marketing.campaigns"],
      "metric_definition": "spend và attributed_revenue (doanh thu nền tảng ads tự báo) theo ngày chi, theo campaign", "template_id": "mkt_spend_by_campaign" },
    { "domain": "sales", "tables": ["sales.orders", "sales.refunds", "sales.order_attribution"],
      "metric_definition": "Net Sales (đơn completed: gross − discount − refund trong 30 ngày) × credit_weight (Linear)", "template_id": "sales_net_sales_by_campaign_linear" }
  ],
  "approved_by": "ana_all",
  "published_at": "2026-11-21T09:30:00+07:00"
}
```

### 6.2 Ví dụ phụ — biến thể (scope MVP3)

> Ticket *"ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên"*. Mẫu Sales **không có tham số ngưỡng** giá trị đơn →
> LLM thêm điều kiện → `q_sales_1` là **biến thể**, plan `awaiting_variant_approval`; `q_mkt_1` vẫn như 6.1 (`template`).
> Ngưỡng tạm áp lên `gross_amount − discount_amount` (trước refund) vì Net Sales v2.2 tính từ gross − discount − refund; cột nào dùng cho ngưỡng chờ chốt cùng tên cột (mục 9 #3).

```json
{
  "query_id": "q_sales_1", "domain": "sales", "period": "2026-10", "source": "postgres",
  "template_id": "sales_net_sales_by_campaign_linear", "template_version": 3, "kind": "variant",
  "sql": "... WHERE o.order_status = 'completed' AND (o.gross_amount - o.discount_amount) >= 500000 AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01' GROUP BY 1, 2",
  "diff_from_template": "  WHERE o.order_status = 'completed'\n+   AND (o.gross_amount - o.discount_amount) >= 500000\n    AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01'",
  "variant_reason": "Ticket chỉ tính đơn từ 500k trở lên; mẫu gốc không có tham số ngưỡng giá trị đơn.",
  "est_cost": { "rows_scanned": 58210 }
}
```

Gate 1 phải xác nhận biến thể: `{ "action": "approve", "revision": 1, "confirmed_variants": ["q_sales_1"] }`.

> Ngưỡng chỉ lọc **doanh thu**, `ad_spend` giữ nguyên toàn bộ → `reconciled_roas` thấp hơn bình thường. Đây là lý do biến thể phải qua Analyst duyệt.

> **So sánh kỳ không phải biến thể** — vd "ROAS tháng 10 so với tháng 9 theo campaign": Planner bind **cùng 2 mẫu** cho từng kỳ →
> `queries` có 4 phần tử, đều `kind = template` (`q_mkt_1` / `q_sales_1` có `period = "2026-10"`, `q_mkt_2` / `q_sales_2` có `"2026-09"`),
> thêm op `compare_period`; code tính `EvidenceBundle.comparisons` (model `Comparison`, mục 5). Plan ở `awaiting_approval`.

---

## 7. Ví dụ lỗi ngắn

**RBAC chặn** — `ana_mkt` mở plan ROAS (`GET /tickets/{id}/plan`) → HTTP **`403`**:

```json
{ "code": "forbidden", "message": "Bạn chưa được cấp quyền domain Sales. Ticket vẫn trong hàng đợi cho Analyst khác.",
  "denied_domains": ["sales"] }
```

→ Ticket vẫn `awaiting_plan_approval`; `ana_all` mở lại bình thường (mục 6.1 bước ③).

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

→ Planner chạy lại, response `ticket.status = "awaiting_plan_approval"` (như mục 6.1 bước ②).

**Ticket `needs_clarification` — phạm vi kênh** — Manager hỏi "ROAS tháng 10/2026 bỏ Google ra hay giữ?" (không rõ có tính Google không):

```json
{ "ticket": { "status": "needs_clarification", "...": "..." },
  "error": { "code": "needs_clarification", "message": "Bạn muốn tính những kênh nào?",
             "suggestions": ["Không tính Google", "Chỉ lấy Google", "Tất cả kênh"] } }
```

→ Chip kênh luôn có dạng `"Chỉ lấy …"` / `"Không tính …"` / `"Tất cả kênh"`, mang sẵn giá trị (kênh nào lấy / bỏ). Manager gửi lại **nguyên văn** chip qua `/clarification` như 1 dòng làm rõ, vd `{ "choice": "Không tính Google" }`; backend đọc chip kênh **mới nhất** làm phạm vi kênh đã chốt (→ `channels` / `exclude_channels`). Không đổi schema: vẫn là `Error.suggestions: string[]` và `ClarificationAnswer.choice: string`.

**Ticket `needs_clarification` có `proposal`** (mục 1 #19) — Manager hỏi "Tháng 10 ROAS thật của kênh ngoài Facebook ra sao?": LLM điền đủ slot nhưng guard không kiểm được "ROAS thật" = `reconciled_roas`:

```json
{ "ticket": { "status": "needs_clarification", "...": "..." },
  "error": { "code": "needs_clarification",
             "message": "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?",
             "suggestions": ["Không tính Facebook", "Chỉ lấy Facebook", "Tất cả kênh"],
             "proposal": {
               "interpretation": "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?",
               "slots": { "metric": "reconciled_roas", "period": "2026-10",
                          "channels": null, "exclude_channels": ["facebook"] } } } }
```

→ UI hiện 2 nút. Manager bấm **[Đúng]** — `POST /api/v1/tickets/{id}/clarification`:

```json
{ "confirm": true }
```

→ Plan dựng từ proposal đã lưu, không gọi LLM, response `ticket.status = "awaiting_plan_approval"`. Bấm **[Chat thêm]** → gửi `{ "choice": "..." }` như ví dụ trên.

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
| 3 | Danh sách metric chính thức (`ad_spend`, `attributed_revenue`, `reconciled_revenue`, `reported_roas`, `reconciled_roas`), bảng, cột, ngưỡng `EXPLAIN` | B + C | Tên trong file này là tạm; cột ngưỡng cho ví dụ biến thể 6.2 |
| 4 | Kỳ chưa đủ 30 ngày sau đơn cuối thì `reconciled_revenue` còn thiếu refund muộn → báo "số tạm" hay chặn? | B | ✅ **Chốt theo plan v2.2:** seed cố định `as_of_date = 2026-12-05` → tháng 10 đã đủ 30 ngày. Kỳ chưa đủ → **vẫn trả số**, kèm cảnh báo "số tạm" (cờ cohort maturity), **không chặn**. Cờ này thuộc **MVP3** (task C10 của C); tên field thêm vào contract khi làm C10 |

---

## 10. Giới hạn hiện tại (2MVP, 21/11)

> Khác biệt giữa contract và code ở mốc 2MVP. Hết giới hạn nào thì xóa dòng đó.

| # | Giới hạn | Hành vi hiện tại | Hướng xử lý |
|---|----------|------------------|-------------|
| 1 | **Chưa có API đọc lịch sử revise** | `revise` 2 cổng đã có (mục 5 › `PlanDecision`, `ReportDecision`). Plan `superseded` chỉ lưu nội bộ (`TicketRecord.plan_history`); draft cũ sau Gate 2 `revise` bị thay, không lưu | Thêm endpoint lịch sử revision nếu cần audit |
| 2 | **Number Check theo loại báo cáo** | UC03 đối chiếu `summary_text` với evidence bằng code: khớp → `pass`; sai → `fail`, `summary_text = null`. Plan đơn domain qua `RawReportBuilder` vẫn `skipped`. Analyst vẫn phải approve Gate 2 và có thể gửi `edited_summary` | Mở rộng kiểm số cho các loại báo cáo khác khi có writer tương ứng |
| 3 | **Chưa có field coverage / unexplained difference trong schema** | Không thêm field API tùy ý. Sales-only bị loại khỏi ROAS nhưng còn trong `domain_results`; sources của UC03 đã lấy `tables` theo template/version từ manifest | A/B/C thống nhất schema trước khi thêm quality flags nâng cao. Xem `docs/reconciliation.md` |
| 4 | **Gate 1 chưa hash nội dung plan** | Chỉ check `revision` (+ `confirmed_variants`) | Thêm hash plan vào `PlanDecision` sau 2MVP |
| 5 | **`est_cost.rows_scanned = 0`** | Validator tạm `DevQueryValidator` (guard SELECT-only, chưa `EXPLAIN` thật) → `too_broad` chưa xảy ra trong thực tế | Đưa validator `EXPLAIN` (đang ở `eval/postgres_plan_validator.py`) vào `src/` (C06) |
| 6 | **`PLANNER_LLM=stub`** (MOCK) | Bật bằng env `PLANNER_LLM=stub` để FE nối UI khi chưa có `OPENAI_API_KEY`. Chỉ thay bước LLM classify (luôn ra UC03); build plan, SQL mẫu, Executor, DB vẫn thật. Nhãn: `plan.summary` có tiền tố `[MOCK PLANNER — không gọi LLM]`, response thành công có header `X-Planner-Mode: stub`. **Cấm** khi `APP_ENV=production`. Câu hỏi phải có năm (vd "Tháng 10/2026") hoặc `period_hint`, không thì kẹt ở `needs_clarification`. Gate 1 `revise` **bỏ qua `feedback`**: trả lại plan cũ với `revision + 1` (luôn `200`, không ra `422`). Gate 2 `revise` cũng **bỏ qua `feedback`**: trả lại draft cũ (cùng `report_id`, cùng lời) với `DraftReport.revision + 1`, không bao giờ `requires_replan` | Demo / eval / E2E nộp bài dùng `PLANNER_LLM=openai` (mặc định) |
| 7 | **Ticket lưu Postgres JSONB khi đặt `TICKET_DB_URL`** (rỗng = RAM) | Có URL: ticket ở bảng `tickets` (`PostgresTicketRepository`), restart / redeploy không mất; rỗng: dict trong RAM, restart là mất. Còn 3 giới hạn: (1) khóa chống approve trùng theo `ticket_id` là `asyncio.Lock` trong 1 process → chỉ chạy **1 instance / 1 worker**; (2) đọc / ghi **1** ticket vẫn gọi DB đồng bộ trong hàm async (chặn event loop vài ms); riêng `GET /tickets` chạy ở luồng phụ, chỉ đọc lại dòng đã đổi (`list_written`) và không đổi gì thì trả `304`; (3) ticket lệch schema hiện tại bị bỏ khỏi `GET /tickets` và log `ticket_id`, còn `GET /tickets/{id}` vẫn lỗi | (1) khóa ở DB (`SELECT ... FOR UPDATE`) khi cần nhiều instance; (2) `asyncio.to_thread` hoặc driver async khi tải cao; (3) migration dữ liệu khi đổi schema `TicketRecord` |
| 8 | **Body `{detail}` mặc định của FastAPI** | `401` và `422` do Pydantic vẫn trả `{detail}` (mục 2 › Body lỗi tầng API) | Đổi sang `{code, message}` nếu FE cần |
| 9 | **Trần LLM/ngày toàn cục, đếm in-memory** (LLM10) | `LLM_DAILY_CAP` (mặc định `150`) đếm chung mọi user vì auth đang mock → **1 người spam có thể làm hết lượt trong ngày của người khác**. Bộ đếm nằm trong RAM: chỉ đúng khi chạy **1 instance**, restart là về 0. `PLANNER_LLM=stub` không bị đếm. Output mỗi lần gọi giới hạn bởi `LLM_MAX_TOKENS` (mặc định `1024`). Env đọc lúc khởi động → đổi trên Railway cần restart service, không cần sửa code | Khi có auth thật: quota theo user; nhiều instance: đếm ở Redis / DB |
| 10 | **Revise Gate 1 gửi lại `original_ticket` cho LLM** (LLM01) — *chờ B xác nhận* | `revise_query_plan` đưa nguyên câu hỏi của Manager (role khác) vào prompt revise của Analyst. Prompt đã ghi giá trị chỉ lấy từ `analyst_feedback`, code kiểm giá trị phải có nguyên văn trong feedback → tác động thấp | Bỏ `question` khỏi `original_ticket` (chỉ gửi phần cần cho ngữ cảnh) nếu B xác nhận prompt không cần |
| 11 | **Injection gián tiếp qua `campaign_name` ở Gate 2** (LLM01) — *chờ B xác nhận* | `_interpret_feedback` gửi `current_summary` (chứa `campaign_name` từ DB Marketing / nền tảng ads) cho LLM. Output chỉ là enum `status` + `presentation`, lời văn do code render → tác động thấp | Gửi metadata trình bày hiện tại (`layout` / `detail` / `language`) thay vì toàn văn summary, hoặc đánh dấu rõ là dữ liệu không tin cậy trong prompt |
| 13 | **Hiểu ngược chiều kênh khi câu không đọc được mệnh đề kênh** (#120) | "đừng / chớ / miễn" đã vào `_NEGATION_WORDS`: câu "đừng lấy email" mà LLM điền ngược chiều (`channels: ["email"]`) → fallback từ chối → guard chặn → proposal ("chỉ kênh Email") để Manager thấy sai (intent khác `query_metric` 1 metric → hỏi lại chip). **Còn lại**: (1) "dung lay email" không dấu **chưa** nhận là phủ định ("dung" đa nghĩa với "dùng") → LLM điền `channels: ["email"]` vẫn ra READY chỉ lấy Email, chỉ Analyst thấy ở Gate 1 qua `params.channels`; (2) "đừng lấy X" mà LLM điền **đúng** `exclude_channels` vẫn ra proposal thay vì READY (an toàn, thừa 1 lần bấm [Đúng]) | Nhận "dung lay" khi có ngữ cảnh rõ (vd theo sau là "lấy / tính" + kênh); thêm "đừng / chớ / miễn" vào nhánh exclude để ca LLM đúng chiều ra READY |
| 14 | **Coverage dữ liệu khai báo tĩnh** | Planner / Gate 1 `revise` so kỳ với `coverage` trong `catalog/data_products.yaml` (hiện `2026-08` → `2026-11` cho cả `marketing` lẫn `sales`), không đọc DB lúc chạy. Nạp thêm tháng mà quên sửa yaml → Planner vẫn hỏi lại kỳ mới; xóa bớt dữ liệu mà không sửa yaml → lại ra bảng rỗng. Startup log `data_coverage_mismatch` nhắc khi yaml lệch DB (chỉ log, không tự sửa) | Nạp / xóa dữ liệu thì sửa `coverage` trong yaml cùng PR; theo dõi log `data_coverage_mismatch` sau deploy |
| 15 | **Dải tháng ghi năm ở cả 2 đầu chưa đọc được kỳ** | "từ tháng 8/2026 đến tháng 11/2026" → Planner hỏi lại kỳ ("Xác nhận lại các mốc thời gian và năm cần phân tích."). Lỗi đọc kỳ có sẵn từ trước, không do kiểm coverage; "từ tháng 8 đến tháng 11/2026" / "từ tháng 8 đến hết tháng 11 năm 2026" đọc được | Mở rộng bộ đọc dải tháng nhận năm ở đầu trước |
