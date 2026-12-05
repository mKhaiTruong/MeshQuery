# UI Flow – MeshQuery AI (bản 19/11)

> **Nguồn chuẩn:** [api_contract.md](../api_contract.md) + [architecture_diagram.md](../architecture_diagram.md) bản 19/11. Lệch thì sửa file này theo 2 file đó.
> **[wireframe.md](wireframe.md) chưa cập nhật** (D làm sau): số màn 01–07 trong đó là bản 17/11 (luồng chat 1 người dùng), **không** khớp số màn ở đây.
> Số màn khớp 4 màn của task D01: **M1 · A1 · A2 · M2**. Màn có tiền tố **T** là target, ngoài demo 21/11.
> Theo mốc plan v2.2 ([architecture › Scope theo mốc](../architecture_diagram.md#scope-theo-mốc-plan-v22)): Gate 1 (A1) từ **MVP2**; Gate 2 (A2), **biến thể** và dashboard UC03 từ **MVP3**.

## 1. Vai trò và màn hình

| Màn | Vai | Tên | Làm gì | Endpoint chính |
|---|---|---|---|---|
| **M1** | Manager | Ticket | Gửi ticket · trả lời câu hỏi lại bằng chip (`needs_clarification`) · danh sách ticket của mình + trạng thái | `POST /tickets` · `GET /tickets` (chỉ ticket của mình) · `POST /tickets/{id}/clarification` · `GET /tickets/{id}` |
| **A1** | Analyst | Plan approval (Gate 1) | Xem plan + SQL + `est_cost` + `diff_from_template`, tick từng biến thể, Approve / Revise / Reject | `GET /tickets` · `GET /tickets/{id}/plan` · `POST /plan/decision` |
| **A2** | Analyst | Report approval (Gate 2) | Duyệt `DraftReport`: sửa được lời diễn giải, **không** sửa được số | `GET /tickets/{id}` (đọc `draft_report`) · `POST /report/decision` |
| **M2** | Manager | Final | Đọc `PublishedReport` (số liệu + nguồn, **không** có SQL) | `GET /tickets/{id}` |
| T1 | Analyst | Data Catalog | Xem bảng / cột / metric / SQL mẫu | target (contract đã bỏ `GET /catalog`) |
| T2 | Manager · Analyst | Lịch sử | Tìm lại ticket cũ, chạy lại | target |
| T3 | Domain Owner | Quản trị domain | Audit log, review PR semantic YAML + SQL mẫu | target |

- **Hàng đợi Analyst không phải màn riêng**: là danh sách bên trái của A1/A2 (`GET /tickets?status=`).
  Bấm 1 ticket thì mở Gate theo status: `awaiting_plan_approval` → **A1**, `failed` → **A1** với banner lỗi (`error.code`), chỉ Revise / Reject,
  `awaiting_report_review` → **A2**, status khác → chỉ đọc.
- **Manager không bao giờ thấy plan / SQL / bảng thô** (contract mục 5 › Quyền xem).

## 2. Sơ đồ điều hướng

```mermaid
flowchart LR
    subgraph Manager
        M1["M1 Ticket<br/>gửi ticket · chip trả lời · danh sách + trạng thái"]
        M2["M2 Final<br/>PublishedReport, không SQL"]
        M1 -->|"ticket published → bấm mở"| M2
        M2 -->|"Quay lại danh sách"| M1
    end

    subgraph Analyst["Analyst — danh sách hàng đợi bên trái"]
        Q["Hàng đợi ticket<br/>(panel trái của A1/A2)"]
        A1["A1 Plan approval<br/>Gate 1"]
        A2["A2 Report approval<br/>Gate 2"]
        Q -->|"awaiting_plan_approval"| A1
        Q -->|"awaiting_report_review"| A2
        A1 -->|"Approve → chạy xong"| A2
        A2 -->|"Revise → plan revision mới"| A1
    end

    M1 -.->|"ticket vào hàng đợi"| Q
    A2 -.->|"Approve → published"| M2

    T1["T1 Data Catalog"]:::target
    T2["T2 Lịch sử"]:::target
    T3["T3 Quản trị domain"]:::target
    A1 -.-> T1
    M1 -.-> T2
    classDef target stroke-dasharray: 5 5,color:#888
```

## 3. Luồng chính: ticket UC03

**Ví dụ** (contract mục 6.1): Manager hỏi *"Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"*.
Cả 2 query là **mẫu** (`template`), không có biến thể; code tính `reported_roas`, `reconciled_roas` rồi đánh cờ (`flag_roas_gap`).
Ticket có biến thể (MVP3) chỉ khác ở bước 3–4, xem mục 6.4.

| Bước | Ai | Hành động | Hệ thống / Giao diện | Màn |
|---|---|---|---|---|
| 1 | Manager | Gõ câu hỏi; tùy chọn `grain` (mặc định Tháng), kỳ, ưu tiên → **Gửi** | `POST /tickets`; Planner chạy đồng bộ (spinner) → ticket hiện đầu danh sách, badge **Chờ duyệt kế hoạch** | M1 |
| 2 | Analyst | Bấm ticket trong hàng đợi | `GET /plan` (RBAC theo `X-User` pass) → mở A1 | A1 |
| 3 | Analyst | Đọc plan | Tóm tắt plan · `params` (có `low_ratio = 0.7`) · `operations` (… → 2 `ratio` → `flag_roas_gap`) · 2 thẻ query badge **Mẫu**: domain, kỳ, SQL, `est_cost` | A1 |
| 4 | Analyst | **Approve** | Plan `awaiting_approval` → Approve bật ngay. Gửi `{approve, revision}` → chạy query (spinner) → ticket sang **Chờ duyệt kết quả**, mở A2 | A1 → A2 |
| 5 | Analyst | Đọc `DraftReport` | Lời diễn giải (sửa được) · bảng 2 loại ROAS + cờ **flagged** + ngưỡng `thresholds` (**khóa, không sửa**) · badge Grain check / Number check · bảng thô từng domain (mở rộng) | A2 |
| 6 | Analyst | (Tùy chọn) sửa lời → **Approve** | Gửi `{approve, revision, edited_summary?}` → ticket **Đã có kết quả** | A2 |
| 7 | Manager | Bấm ticket **Đã có kết quả** | `PublishedReport`: lời diễn giải, bảng số, nguồn (domain, bảng, định nghĩa metric, `template_id`), người duyệt, thời điểm | M1 → M2 |

```mermaid
sequenceDiagram
    actor M as Manager
    actor A as Analyst
    participant UI as Giao diện
    participant API as API + Agent

    M->>UI: M1 · Gửi ticket
    UI->>API: POST /tickets
    API-->>UI: awaiting_plan_approval (không có plan)
    UI-->>M: M1 · badge "Chờ duyệt kế hoạch"
    A->>UI: Bấm ticket trong hàng đợi
    UI->>API: GET /tickets/{id}/plan (X-User)
    API-->>UI: QueryPlan awaiting_approval + SQL (2 mẫu)
    UI-->>A: A1 · Gate 1
    A->>UI: Approve
    UI->>API: POST /plan/decision {approve, revision}
    API-->>UI: awaiting_report_review + DraftReport (rows có cờ + thresholds)
    UI-->>A: A2 · Gate 2
    A->>UI: (sửa lời) → Approve
    UI->>API: POST /report/decision {approve, revision, edited_summary?}
    API-->>UI: published
    M->>UI: M1 · Bấm ticket "Đã có kết quả"
    UI->>API: GET /tickets/{id}
    API-->>UI: PublishedReport (không SQL)
    UI-->>M: M2 · Final
```

## 4. Nội dung từng màn

### M1 Ticket (Manager)
- **Form gửi ticket:** ô câu hỏi (1–2000 ký tự) · dropdown `grain` Tháng / Tuần (mặc định Tháng) · kỳ gợi ý (`period_hint`, format theo grain) · ưu tiên Thường / Cao.
- **Danh sách ticket của tôi:** câu hỏi, thời gian, badge trạng thái (bảng dưới). Ticket `rejected` hiện thêm **lý do** (`ticket.feedback`).
- **Chip trả lời** khi ticket `needs_clarification`: hiện `error.message` + chip từ `error.suggestions` → bấm chip gửi `POST /clarification {choice}`.
  Chọn chip, hoặc bấm **Khác…** để tự gõ câu trả lời (`choice` không bắt buộc thuộc `error.suggestions`).

| `Ticket.status` | Badge cho Manager | Manager làm gì |
|---|---|---|
| `needs_clarification` | Cần bạn trả lời | Chọn chip |
| `awaiting_plan_approval` | Chờ duyệt kế hoạch | Chờ |
| `awaiting_report_review` | Chờ duyệt kết quả | Chờ |
| `published` | Đã có kết quả | Mở **M2** |
| `rejected` | Bị từ chối + lý do | Gửi ticket mới nếu cần |
| `unsupported` | Chưa hỗ trợ | Gửi ticket khác |
| `failed` | Lỗi khi chạy (Analyst đang xử lý) | Chờ (Analyst `revise` hoặc `reject`) |

### A1 Plan approval — Gate 1 (Analyst)
- **Panel trái:** hàng đợi ticket (lọc theo status, sắp theo ưu tiên + thời gian).
- **Đầu màn:** câu hỏi gốc · `summary` · `revision` · `status` của plan.
- **Tham số:** `grain`, kỳ (+ kỳ so sánh nếu có), `channels`, `attribution`, `low_ratio` (khi có `flag_roas_gap`), `currency`. **Các bước xử lý:** `operations` (aggregate → join → ratio `reported_roas` / `reconciled_roas` → flag_roas_gap → compare_period).
- **Từng query** (1 thẻ / domain × kỳ): domain · kỳ · badge **Mẫu** (`template`) / **Biến thể** (`variant`, **MVP3**) · `template_id` + version · SQL · `est_cost.rows_scanned`.
  Biến thể (MVP3): hiện `diff_from_template` (dòng thêm / bớt tô màu) + `variant_reason` + ô tick **Đã kiểm tra**.
- **Nút:**
  - **Approve**: chỉ bật khi plan `awaiting_approval`, hoặc `awaiting_variant_approval` và đã tick đủ mọi biến thể. Plan `too_broad` → tắt.
  - **Revise**: bắt buộc nhập góp ý → Planner tạo revision mới, A1 tải lại.
  - **Reject**: bắt buộc nhập lý do (gửi cho Manager).

### A2 Report approval — Gate 2 (Analyst)
- **Lời diễn giải** (`summary_text`): ô sửa được → gửi `edited_summary`.
- **Bảng số liệu** (`rows`, **chỉ đọc**, không sửa được số):
  period · campaign · channel · `ad_spend` · `attributed_revenue` · `reconciled_revenue` · **`reported_roas`** · **`reconciled_roas`** · cờ **flagged** (dòng bị đánh cờ tô nổi; tooltip hiện `reported_high` / `reconciled_low`).
  Mặc định sắp campaign `flagged` lên đầu.
- **Ngưỡng** (`thresholds[period]`): trung vị `reported_roas` · `low_ratio` · số campaign có spend, ghi thành câu, vd *"Cao = Reported ROAS ≥ 5,5 (trung vị 4 campaign); Thấp = Reconciled ROAS < 0,7 × Reported ROAS"*.
- **So sánh kỳ** (`comparisons`, nếu có): chỉ đọc.
- **Kiểm tra:** badge Grain check / Number check (pass / fail).
- **Bảng thô từng domain** (`domain_results`, mở rộng khi cần đối chiếu).
- **Nút:** **Approve** · **Revise** (góp ý → plan revision mới → quay lại A1) · **Reject** (lý do cho Manager).

### M2 Final (Manager)
- Lời diễn giải bản cuối · bảng `rows` giống A2 (2 loại ROAS + cờ **flagged**, campaign bị đánh cờ lên đầu) · câu giải thích ngưỡng từ `thresholds` · `comparisons` (nếu có) · thẻ nguồn: domain, các bảng, định nghĩa metric, `template_id` · người duyệt · thời điểm publish.
- **Không có SQL, không có bảng thô** từng domain.

## 5. Luồng ngoại lệ

```mermaid
flowchart TD
    T["M1 · Gửi ticket"] --> P{"Planner"}
    P -->|"mơ hồ"| C["M1 · Chip trả lời<br/>needs_clarification"]
    C -->|"Manager chọn chip"| P
    P -->|"ngoài nhóm / yêu cầu ghi-xóa"| U["M1 · badge Chưa hỗ trợ<br/>unsupported"]
    P -->|"vừa khít / biến thể"| V{"Validator<br/>syntax + EXPLAIN"}
    V -->|"EXPLAIN vượt ngưỡng"| TB["A1 · banner Quá rộng<br/>chỉ Revise / Reject"]
    V -->|pass| Q["Hàng đợi Analyst"]
    Q --> R1{"RBAC theo X-User<br/>(mở A1 / bấm quyết định)"}
    R1 -->|"thiếu domain"| F1["A1 · 403: chưa được cấp domain<br/>ticket ở lại hàng đợi"]
    R1 -->|đủ| G1{"A1 · Gate 1"}
    G1 -->|Reject| RJ["M1 · Bị từ chối + lý do"]
    G1 -->|Revise| P
    G1 -->|Approve| X{"Chạy query"}
    X -->|"source_error / grain_error"| FL["A1 · banner Lỗi khi chạy (failed)<br/>Revise / Reject"]
    X -->|ok| N{"Number check"}
    N -->|fail| NW["A2 · Chưa diễn giải được<br/>Analyst tự viết lời"]
    N -->|pass| R2{"RBAC theo X-User<br/>(bấm quyết định A2)"}
    NW --> R2
    R2 -->|"thiếu domain"| F2["A2 · 403<br/>ticket ở lại hàng đợi"]
    R2 -->|đủ| G2{"A2 · Gate 2"}
    G2 -->|Reject| RJ
    G2 -->|Revise| P
    G2 -->|Approve| OK["M2 · Final"]
```

| Trường hợp | Khi nào (contract) | Hiện ở | Giao diện | Ai làm gì tiếp |
|---|---|---|---|---|
| **Cần trả lời** | Ticket `needs_clarification` | M1 | `error.message` + chip `error.suggestions` | Manager chọn chip → Planner chạy lại (có thể hỏi tiếp) |
| **Chưa hỗ trợ** | Ticket `unsupported`: không khớp mẫu nào, hoặc guardrail chặn ghi/xóa (`write_not_allowed`) | M1 | Badge + `error.message` | Manager gửi ticket khác; kết thúc |
| **Quá rộng** | Plan `too_broad`: `EXPLAIN` vượt ngưỡng (trước Gate 1) | A1 | Banner + `error.suggestions`, nút Approve tắt | Analyst Revise (thu hẹp kỳ / kênh) hoặc Reject |
| **Không có quyền domain** | HTTP `403` ở `GET /plan`, `/plan/decision`, `/report/decision` | A1 / A2 | Banner "Bạn chưa được cấp quyền domain …" (`denied_domains`), không hiện plan / report. Ticket **vẫn trong hàng đợi**, status không đổi | Analyst khác đủ quyền nhận ticket |
| **Lỗi khi chạy** | Ticket `failed`: `source_error` (DB không sẵn sàng) / `grain_error` (kết quả sai grain `period × campaign_id`) | A1 (Manager thấy badge Lỗi khi chạy ở M1) | Banner theo `error.code` | Analyst Revise hoặc Reject |
| **Bị từ chối** | Ticket `rejected` (Reject ở A1 hoặc A2) | M1 | Badge + `ticket.feedback` | Manager đọc lý do; kết thúc |
| **Chưa diễn giải được** | Number check fail → `summary_text = null` | A2 | Ô lời trống + cảnh báo "Số trong lời diễn giải không khớp, hãy tự viết" | Analyst tự viết (`edited_summary`) rồi Approve — Approve tắt khi ô còn trống |
| **Plan đã đổi** | HTTP `409`: `revision` gửi lên ≠ revision hiện tại | A1 / A2 | Banner "Kế hoạch đã có bản mới" + nút Tải lại | Analyst xem bản mới rồi quyết định lại |
| **Thiếu xác nhận biến thể** | HTTP `422`: `confirmed_variants` thiếu `query_id` có `kind = variant` | A1 | UI chặn trước bằng nút Approve tắt; nếu vẫn gặp → highlight biến thể chưa tick | Analyst tick đủ rồi Approve |

> Chưa diễn giải được: `PublishedReport.summary_text` bắt buộc có → Approve ở A2 cần `edited_summary` không rỗng.

## 6. Luồng phụ

### 6.1 Revise
- **Ở A1:** góp ý → plan `revision + 1` (bản cũ `superseded`) → A1 tải lại plan mới, vẫn qua Gate 1.
- **Ở A2:** góp ý → quay về Planner → plan revision mới → ticket về `awaiting_plan_approval` → **A1** (phải qua Gate 1 lại rồi mới tới Gate 2).

### 6.2 Hai Analyst cùng mở 1 ticket
Demo không khóa ticket (`assigned_analyst = null`). Người bấm quyết định sau sẽ gặp `409` (revision đã đổi) hoặc `409` (sai trạng thái) → banner + Tải lại.

### 6.3 Ticket so sánh kỳ
*"ROAS tháng 10 so với tháng 9 theo campaign"*: A1 hiện 4 thẻ query, đều **Mẫu** (mỗi domain × 2 kỳ), không có ô tick → Approve được ngay.
A2 / M2 hiện thêm bảng `comparisons` (giá trị kỳ trước, kỳ này, chênh lệch tính bằng code).

### 6.4 Ticket có biến thể (MVP3)
*"ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên"* (contract mục 6.2): mẫu Sales không có tham số ngưỡng → LLM thêm
`AND (o.gross_amount - o.discount_amount) >= 500000` → `q_sales_1` là **biến thể**, plan `awaiting_variant_approval`. Khác luồng chính ở:
- **Bước 3 (A1):** thẻ `q_sales_1` badge **Biến thể**, hiện `diff_from_template` + `variant_reason` + ô tick **Đã kiểm tra**.
- **Bước 4 (A1):** Approve chỉ bật khi đã tick **đủ** biến thể; gửi `{approve, revision, confirmed_variants: ["q_sales_1"]}`.

## 7. Màn target (ngoài demo 21/11)

- **T1 Data Catalog:** Analyst xem bảng / cột / định nghĩa metric / SQL mẫu trong ngân hàng; mở từ thẻ query ở A1.
- **T2 Lịch sử:** tìm lại ticket cũ theo câu hỏi / trạng thái / người gửi; "chạy lại" = tạo ticket mới với cùng câu hỏi (vẫn qua 2 Gate).
- **T3 Quản trị domain (Domain Owner):** audit log (ai mở / duyệt plan nào, các lần `403`), review PR sửa semantic YAML + SQL mẫu (sửa qua PR, không sửa trên giao diện), cảnh báo schema drift và check `credit_weight` (architecture mục 4).

## 8. Ánh xạ yêu cầu đề bài ↔ giao diện

| Mục tiêu sản phẩm | Thể hiện trên UI |
|---|---|
| Hỏi bằng tiếng Việt, không cần SQL | M1: Manager gửi ticket bằng lời, không bao giờ thấy SQL |
| Tổng hợp từ ≥ 2 domain | A2 / M2: bảng `reported_roas` (Marketing) cạnh `reconciled_roas` (Marketing + Sales, ghép theo `period × campaign_id`) + cờ UC03 |
| Metadata, định nghĩa metric, truy xuất nguồn | M2: thẻ nguồn (bảng, định nghĩa metric, `template_id`); A2: bảng thô từng domain |
| HITL xem kế hoạch truy vấn trước khi chạy | A1 Gate 1: plan + SQL + `est_cost`, biến thể có diff và phải tick từng query |
| Governance, không vượt rào domain | A1 / A2: `403` khi thiếu quyền, ticket ở lại hàng đợi; Manager không thấy SQL / bảng thô |
| Kiểm soát chi phí truy vấn | A1: `est_cost` từng query, banner "Quá rộng" khi `EXPLAIN` vượt ngưỡng |
| Con số diễn giải khớp 100% kết quả | A2: số bị khóa, chỉ sửa lời; Number check fail → Analyst tự viết |
| Truy vấn an toàn, chỉ đọc | M1: "Chưa hỗ trợ" khi yêu cầu ghi/xóa; chỉ chạy SQL mẫu đã duyệt hoặc biến thể đã được tick |
| Data Mesh: owner từng domain, audit | T3 (target) |
