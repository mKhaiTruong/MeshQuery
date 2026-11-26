# Architecture Diagram — DATA-08

> **Draft — target architecture, chưa implement.** Bám [api_contract.md](api_contract.md) bản 19/11 (contract là nguồn chuẩn; lệch thì sửa file này).
> Code hiện tại trong `src/` vẫn là template ReAct; khi mâu thuẫn, code là source of truth.
> Cập nhật: 2026-11-19, theo **plan v2.2 của B** (mốc MVP1 / MVP2 / MVP3, câu demo chính UC03).

**Đề tài:** AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh.

**Triển khai C (22/11):** `TicketService` mặc định dùng `ReconciledReportBuilder`:
`Executor → DomainResult[] → ReconciliationEngine (DuckDB) → EvidenceBundle → DraftReport`.
Engine join aggregate, tính 2 ROAS, median/cờ và comparisons theo contract; Linear vẫn nằm trong SQL Sales.
Giữ nguyên interface `ReportBuilder` để B nối writer. Hiện `summary_text=null`, Number check skipped;
Analyst cần nhập lời tại Gate 2. Chi tiết và giới hạn: [reconciliation.md](reconciliation.md).
Các sơ đồ dưới đây tiếp tục mô tả target (gồm Writer/Number check chưa tích hợp).

**Hướng tiếp cận (đổi hướng 19/11):** Manager gửi **ticket** hỏi về hiệu quả quảng cáo (**Reported ROAS** do nền tảng ads tự báo vs **Reconciled ROAS** đối soát với doanh thu Sales) trên 2 domain
**Marketing** (chi phí quảng cáo) và **Sales** (doanh thu), cả 2 đều **Postgres**, mỗi domain là một data product có owner riêng.
Hai domain ghép ở mức đã aggregate theo khóa **`period × campaign_id`**.
Planner **không sinh SQL tự do**: nó tìm (retrieval) trong **ngân hàng SQL mẫu đã duyệt**, chỉ điền tham số hoặc, khi buộc phải, để LLM chỉnh mẫu thành **biến thể**.
Analyst (người dùng tool chính) duyệt ở **2 cổng**: Gate 1 (Plan + SQL, trước khi chạy) và Gate 2 (kết quả, trước khi publish cho Manager).
Mọi bước kiểm tra cú pháp / chi phí / quyền / grain / con số đều **xác định bằng code**, không giao cho LLM.

---

## Scope theo mốc (plan v2.2)

Các mục 1–9 mô tả **kiến trúc target**. Mỗi mốc cộng dồn lên mốc trước:

| Mốc | Ngày | Có gì (thêm so với mốc trước) | Chưa có |
|-----|------|-------------------------------|---------|
| **MVP1** | 21/11 | **Dev-only.** Ticket → Planner (trả được `needs_clarification` / `unsupported`, B01) → **Selector** chọn template từ **manifest** (B03; cách chọn — rule / LLM / NumPy cosine — do B quyết, embedding là **tùy chọn** theo v2.2, "MVP1 chưa cần vector DB") → **2 SQL mẫu** (Marketing + Sales, `kind = template`) → Executor → **2 `DomainResult` thật** từ 2 Postgres | Gate 1 / Gate 2, reconcile (join + 2 loại ROAS + cờ), SQL Guard, biến thể, UI |
| **MVP2** | 28/11 | **SQL Guard** (syntax/AST đúng 1 `SELECT` read-only → `EXPLAIN` + ngưỡng) · **reconciliation** (Grain check → DuckDB left join `period × campaign_id` → `reported_roas` / `reconciled_roas` → `flag_roas_gap`) · **Gate 1** (RBAC theo `X-User`, Approve / Revise / Reject) · luồng **Manager trả lời clarification** đầy đủ (`POST /clarification` + chip ở M1; A05, D07) | Gate 2, biến thể |
| **MVP3** | 05/12 | **Writer + Number check** (B10, B11) · **Gate 2** (`DraftReport` → `PublishedReport`, RBAC ở `/report/decision`) · **biến thể** (`awaiting_variant_approval`, tick từng query) · **dashboard UC03** · cờ "số tạm" cohort maturity (task C10 của C) | Deploy cloud |
| **Final** | — | **Deploy Cloud Run** (A15): `SessionStore` in-memory + `--min-instances=1 --max-instances=1` (mục 6) | — |

- **Chạy demo:** Docker Compose **local** (D04) cho các mốc MVP1–MVP3; Cloud Run chỉ ở Final (mục 6, mục 9 D).
- **Ngoài 3 mốc (target):** Chroma, ticket store Postgres, cache, data quality / drift, Trino / BigQuery, SSE, UI Domain Owner. Demo dùng REST đồng bộ, auth **MOCK** header `X-Role` / `X-User`.
- **Seed cố định `as_of_date = 2026-12-05`** → tháng 10 đủ cửa sổ refund 30 ngày của Net Sales (contract #17).

**Ticket demo** (số liệu placeholder, xem contract mục 6–7):

- **Chính — UC03:** *"Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"* → 2 query `kind = template`;
  code tính `reported_roas = attributed_revenue / ad_spend`, `reconciled_roas = reconciled_revenue / ad_spend`, rồi đánh cờ:
  "cao" = `reported_roas ≥` trung vị các campaign có spend, "thấp" = `reconciled_roas < low_ratio × reported_roas` (`low_ratio` mặc định 0.7).
- **Biến thể (MVP3):** "ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên" → mẫu Sales không có tham số ngưỡng → LLM thêm `AND (o.gross_amount - o.discount_amount) >= 500000` (`kind = variant`); Marketing vẫn `template`.
- **So sánh kỳ (không phải biến thể):** "ROAS tháng 10 so với tháng 9 theo campaign" → chạy cùng mẫu cho 2 kỳ (4 query `template`), op `compare_period` do code xử lý.
- **Mơ hồ:** "ROAS dạo này thế nào?" → `needs_clarification`, hỏi lại Manager kèm lựa chọn ("Tháng 10/2026", "Quý 3/2026").

`reconciled_roas` là **chỉ số liên domain duy nhất** được phép, tính bằng code; 2 domain phải cùng `currency` và cùng grain. `reported_roas` chỉ dùng số của Marketing.

---

## 1. System Overview

```mermaid
graph TB
    M([Manager]) --> FE
    AN([Analyst]) --> FE
    DO([Domain Owner]) -.->|"target"| FE

    FE["Frontend<br/>Next.js"] -->|"REST (demo) · SSE (target)"| API

    subgraph Backend["Backend — FastAPI"]
        API["API + Auth<br/>X-Role / X-User (mock)<br/>RBAC theo X-User ở Gate 1 + Gate 2"]
        Agent["LangGraph Agent<br/>planner → validator → executor → aggregator → writer"]
        Tickets[("Ticket store<br/>demo: SessionStore in-memory<br/>target: Postgres")]
        Audit[("Audit log")]
        API --> Agent
        API --> Tickets
        Agent --> Tickets
        API --> Audit
        Agent --> Audit
    end

    Agent --> LLM["LLM Service"]
    Agent --> Bank["Ngân hàng SQL<br/>demo: manifest + Selector (cách chọn B quyết)<br/>target: Chroma, embed câu hỏi mẫu<br/>payload: template_id → SQL mẫu"]
    Repo["SQL mẫu + câu hỏi mẫu + semantic YAML<br/>(file trong repo, duyệt qua PR)"] -->|index| Bank

    subgraph Conn["Connector layer — read-only"]
        MK[("Marketing<br/>Postgres<br/>ad_spend, campaigns")]
        SL[("Sales<br/>Postgres<br/>orders, refunds, order_attribution")]
    end
    Agent --> Conn

    subgraph Adv["Nâng cao"]
        Trino["Trino<br/>federated query"]
        BQ[("BigQuery")]
    end
    Agent -.-> Trino
    Trino -.-> Conn
    Trino -.-> BQ
```

- **Manager**: gửi ticket, trả lời câu hỏi lại khi ticket mơ hồ, đọc `PublishedReport`. **Không** thấy plan / SQL / bảng thô.
- **Analyst**: nhận ticket từ hàng đợi, duyệt Gate 1 (Plan + SQL) và Gate 2 (kết quả). Chỉ mở được plan của domain mình được cấp.
- **Domain Owner** (target, ngoài demo): quản lý semantic YAML + SQL mẫu của domain mình, xem audit log (mục 3, mục 9 A).

---

## 2. Agent Flow (LangGraph)

```mermaid
flowchart TD
    T([Ticket từ Manager]) --> E["Retrieval ngân hàng SQL<br/>embed câu hỏi → top-k câu hỏi mẫu<br/>payload: template_id → SQL mẫu"]
    E --> P{"Planner<br/>phân loại kết quả retrieval"}
    P -->|"vừa khít"| Bind["Điền tham số của mẫu<br/>grain, period_*, channels, compare_*<br/>kind = template"]
    P -->|"biến thể"| Var["LLM chỉnh SQL mẫu<br/>kind = variant + diff_from_template + variant_reason"]
    P -->|"mơ hồ"| Clar(["needs_clarification<br/>hỏi lại Manager kèm lựa chọn"])
    P -->|"ngoài nhóm"| Uns(["unsupported"])
    Clar -.->|"Manager chọn (POST /clarification)"| P

    Bind & Var --> V{"Validator (code, trước Gate 1)<br/>sqlglot syntax/AST → EXPLAIN"}
    V -->|"biến thể không parse được, retry ≤ k"| Var
    V -->|"hết k lần → rơi về mẫu gốc"| Bind
    V -->|"không phải đúng 1 SELECT"| Wna(["unsupported: write_not_allowed"])
    V -->|"EXPLAIN vượt ngưỡng"| TB["plan too_broad<br/>(Analyst revise / reject)"]
    V -->|pass| Q[("Hàng đợi Analyst<br/>awaiting_plan_approval")]
    TB --> Q

    Q --> RB{"RBAC theo X-User (code)<br/>GET /plan · POST /plan/decision"}
    RB -->|"thiếu ≥ 1 domain"| D403(["HTTP 403 forbidden + audit<br/>ticket ở lại hàng đợi"])
    D403 -.->|"Analyst khác"| Q
    RB -->|đủ quyền| G1{"Gate 1 — Analyst<br/>duyệt Plan + SQL<br/>biến thể: xác nhận từng query"}
    G1 -->|"revise (revision + 1)"| P
    G1 -->|reject| Rej(["rejected<br/>ticket.feedback cho Manager"])
    G1 -->|approve| X["Executor<br/>read-only, song song theo domain × kỳ"]

    X -->|"DB lỗi"| F1(["failed: source_error"])
    X --> GC{"Grain check (code)<br/>1 dòng = 1 period × 1 campaign_id?"}
    GC -->|fail| F2(["failed: grain_error"])
    GC -->|pass| AG["Aggregator (DuckDB, code)<br/>left join period × campaign_id từ Marketing<br/>COALESCE reconciled_revenue → reported_roas / reconciled_roas<br/>→ flag_roas_gap → compare_period"]
    AG --> W["Writer (LLM)<br/>summary_text từ EvidenceBundle"]
    W --> N{"Number check (code)<br/>số trong summary khớp rows / comparisons?"}
    N -->|"fail → summary_text = null"| G2
    N -->|pass| G2{"Gate 2 — Analyst<br/>RBAC theo X-User (thiếu → 403, ở lại hàng đợi)<br/>duyệt DraftReport<br/>(sửa lời được, không sửa số)"}
    G2 -->|"revise → plan mới, qua Gate 1 lại"| P
    G2 -->|reject| Rej
    G2 -->|approve| Pub(["PublishedReport → Manager"])
```

**4 nhánh của Planner** (ngưỡng similarity chưa chốt, mục 9 M):

| Nhánh | Khi nào | Kết quả |
|-------|---------|---------|
| Vừa khít | Câu hỏi khớp câu hỏi mẫu; mọi yêu cầu đều là **tham số của mẫu** (kỳ, grain, kênh) hoặc việc code làm được (`compare_period`) | `kind = template`, plan `awaiting_approval` |
| Biến thể | Khớp mẫu nhưng có yêu cầu mẫu **không có tham số** (vd ngưỡng giá trị đơn) → LLM đổi cấu trúc SQL | `kind = variant`, plan `awaiting_variant_approval` |
| Mơ hồ | Khớp nhóm câu hỏi nhưng thiếu thông tin để điền tham số (vd thiếu kỳ), hoặc nhiều mẫu sát nhau | `needs_clarification` + `error.suggestions` → Manager chọn |
| Ngoài nhóm | Không câu hỏi mẫu nào đủ gần | `unsupported` |

| Node | Làm gì | Tương ứng Uber QueryGPT |
|------|--------|-------------------------|
| Retrieval ngân hàng SQL | **Demo (MVP1, B03):** Selector chọn template từ **manifest**; cách chọn (rule / LLM / NumPy cosine) do B quyết, embedding tùy chọn. **Target:** embed câu hỏi ticket, tìm top-k **câu hỏi mẫu** trong Chroma; payload trỏ `template_id` (+ `template_version`) → SQL mẫu đã duyệt. 1 câu hỏi mẫu có thể trỏ nhiều mẫu (ROAS = 1 mẫu Marketing + 1 mẫu Sales) | Vector DB các SQL mẫu ("SQL samples") |
| Planner | Phân 4 nhánh; dựng `QueryPlan(status, domains, metrics, operations, params, revision)`, mỗi `PreparedQuery` là 1 domain × 1 kỳ | Intent Agent |
| Biến thể (LLM) | Chỉ chỉnh **từ mẫu**, không viết SQL mới; code sinh `diff_from_template` để Analyst xem | SQL generation (giới hạn trong mẫu) |
| Validator | **Trước Gate 1:** parse AST (đúng 1 `SELECT` read-only) → `EXPLAIN` + ngưỡng → `est_cost`. **Không** check RBAC vì chưa biết Analyst nào sẽ mở — **thuần code** | Kiểm tra cú pháp, rủi ro trước khi chạy |
| RBAC | **Ở Gate 1 và Gate 2**, theo `X-User`: thiếu domain → HTTP `403`, ghi audit, ticket ở lại hàng đợi. Gate 1 check 2 lần (mở plan + bấm quyết định) vì revision có thể đổi giữa chừng; Gate 2 check ở `/report/decision` vì report chứa số liệu mọi domain trong plan | — (governance Data Mesh) |
| Gate 1 | Analyst xem Plan + SQL + `est_cost`; biến thể phải nằm đủ trong `confirmed_variants`; gửi kèm `revision` (lệch → `409`) | Human-in-the-loop cho truy vấn quan trọng |
| Executor | Chạy SQL qua connector bằng user read-only, song song theo domain × kỳ → `DomainResult` | — |
| Grain check | Trên kết quả: có `period` + `campaign_id`, không trùng khóa (`COUNT(*) = COUNT(DISTINCT (period, campaign_id))`), `period` đúng format của `grain` — **thuần code** | — (đảm bảo join đúng grain) |
| Aggregator | DuckDB in-memory: **left join từ Marketing** theo `period × campaign_id`; `reconciled_revenue` không khớp → `COALESCE` = 0 → `reconciled_roas = 0`; chỉ `ad_spend = 0` mới ra 2 ROAS = `null`; `reported_roas` / `reconciled_roas` → `flag_roas_gap` (trung vị + `low_ratio`, trả kèm `thresholds`) → `compare_period` → `comparisons` → `EvidenceBundle` | — (phần Data Mesh riêng của đề) |
| Writer + Number check | LLM viết `summary_text` chỉ từ số đã tính; code đối chiếu mọi con số, sai → `summary_text = null`, Analyst tự viết ở Gate 2 | — (ràng buộc "khớp 100%" của đề) |
| Gate 2 | RBAC theo `X-User` rồi Analyst duyệt `DraftReport`: approve → `PublishedReport` (đóng băng số), revise → plan mới qua Gate 1, reject → `ticket.feedback` | — |

> **Linear attribution nằm ở SQL mẫu Sales**, không ở aggregator: `reconciled_revenue = SUM(net_sales × order_attribution.credit_weight)`,
> Net Sales theo v2.2 = đơn `completed`, gross − discount − refund trong 30 ngày (tên cột chờ C chốt);
> refund cộng dồn theo `order_id` trước khi join (tránh nhân dòng). `attributed_revenue` lấy thẳng từ Marketing. Aggregator chỉ join + tính tỷ lệ + đánh cờ.

---

## 3. Data & Governance Layer

```mermaid
graph TB
    subgraph Domain["Mỗi domain = 1 data product"]
        YAML["Semantic YAML<br/>bảng, cột, metric, owner, policy"]
        SQLT["SQL mẫu + câu hỏi mẫu<br/>template_id, version, params"]
        DB[("Source DB — Postgres")]
    end

    DO([Domain Owner]) -->|"PR sửa YAML / SQL mẫu"| YAML
    DO -->|PR| SQLT
    DO -->|xem| Audit[("Audit log")]
    YAML & SQLT -->|"index pipeline<br/>khi file đổi"| Chroma["Ngân hàng SQL<br/>demo: manifest · target: Chroma"]
    DB -->|"schema introspection<br/>phát hiện schema drift"| Chroma

    Agent["Agent"] -->|retrieve| Chroma
    AN([Analyst]) -->|"mở plan / duyệt report (X-User)"| Policy{"RBAC<br/>được cấp mọi domain trong plan?"}
    Policy -->|có| G1["Gate 1 → Executor → DB · Gate 2"]
    Policy -->|không| Deny(["403 + ghi audit<br/>ticket ở lại hàng đợi"])
    Agent --> Audit
```

- **File trong repo là nguồn chuẩn** cho định nghĩa metric (YAML) và SQL mẫu; manifest (demo) / index Chroma (target) chỉ để chọn mẫu, build lại được từ file.
  Đổi định nghĩa / thêm mẫu = PR → diff rõ, owner review được; đổi SQL mẫu thì tăng `template_version`.
- **Governance:** Manager không chạm DB / SQL. Analyst chỉ mở plan / duyệt report được khi được cấp **mọi** domain trong `QueryPlan.domains`.
  Ghi audit log: ai mở / duyệt plan nào (revision nào), SQL đã chạy, lần bị `403`, quyết định Gate 1 / Gate 2.
- **Khóa join `campaign_id`:** bảng `marketing.campaigns` là dimension (`campaign_id`, `campaign_name`, `channel`) do Marketing sở hữu;
  Sales tham chiếu `campaign_id` qua `sales.order_attribution` (mỗi đơn → các campaign chạm đơn, `credit_weight` Linear, tổng weight = 1).
  Doanh thu không gắn campaign có spend trong kỳ (vd organic) không vào ROAS.
- **Schema drift:** index pipeline so schema thật với YAML / SQL mẫu, lệch → cảnh báo Domain Owner (hạn chế "metadata cũ" mà Uber nêu).

---

## 4. Data Quality: Drift & Giải thích biến động (Nâng cao)

```mermaid
flowchart LR
    T["Trigger<br/>định kỳ hoặc ticket hỏi 'vì sao ROAS thay đổi'"] --> M["Tính metric theo kỳ<br/>từ SQL mẫu đã duyệt"]
    M --> S{"Kiểm định thống kê (code)<br/>z-score row count/null rate<br/>KS test / PSI phân phối<br/>schema diff<br/>tổng credit_weight / đơn = 1"}
    S -->|"không lệch"| OK([Ghi nhận, không cảnh báo])
    S -->|lệch| L["Lineage<br/>sqlglot AST → column-level lineage"]
    L --> D["Phân rã đóng góp<br/>theo campaign / channel / bảng upstream"]
    D --> E["LLM giải thích<br/>chỉ dùng số đã tính"]
    E --> Out(["Báo cáo nguyên nhân<br/>+ cảnh báo Domain Owner"])
```

- **Phát hiện** bằng kiểm định thống kê xác định (không hỏi LLM "có drift không").
- **Check attribution (code):** tổng `credit_weight` của mỗi đơn phải = 1
  (vd `SELECT order_id FROM order_attribution GROUP BY order_id HAVING ABS(SUM(credit_weight) - 1) > 1e-6`).
  Lệch → doanh thu đơn đó bị đếm thừa / thiếu khi chia cho campaign → ROAS sai; cảnh báo Domain Owner Sales.
- **Truy nguyên** bằng lineage: parse SQL thành AST để biết metric phụ thuộc cột/bảng nào
  (vd ROAS giảm do `refunds` tăng, do `credit_weight` đổi, hay do spend tăng).
- **Giải thích**: LLM chỉ diễn giải từ số đã tính sẵn → vẫn qua Number check + Gate 2 như mục 2.

---

## 5. Ví dụ: ticket UC03 (đủ 2 Gate, MVP3)

> "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" (JSON đầy đủ: contract mục 6.1).
> Biến thể (MVP3) chỉ khác ở bước Planner + Gate 1: plan `awaiting_variant_approval`, Analyst gửi thêm `confirmed_variants` (contract mục 6.2).

```mermaid
sequenceDiagram
    actor M as Manager
    actor A as Analyst
    participant API as FastAPI
    participant AG as Agent
    participant BK as Ngân hàng SQL
    participant MK as Marketing (Postgres)
    participant SL as Sales (Postgres)

    M->>API: POST /api/v1/tickets (X-Role: manager)
    API->>AG: Planner
    AG->>BK: Embed câu hỏi → top-k câu hỏi mẫu
    BK-->>AG: mkt_spend_by_campaign + sales_net_sales_by_campaign_linear
    AG->>AG: Cả 2 mẫu chỉ điền params (template, low_ratio = 0.7)
    AG->>AG: SQL Guard: syntax/AST → EXPLAIN (est_cost)
    API-->>M: ticket awaiting_plan_approval (không thấy plan)
    A->>API: GET /tickets/{id}/plan (X-User: ana_all)
    API->>API: RBAC: ana_all có marketing + sales → pass
    API-->>A: QueryPlan awaiting_approval + SQL
    A->>API: POST /plan/decision {approve, revision: 1}
    API->>API: RBAC lại → pass
    par Song song
        AG->>MK: SQL ad_spend + attributed_revenue theo period × campaign_id
    and
        AG->>SL: SQL reconciled_revenue (Net Sales × credit_weight Linear) theo period × campaign_id
    end
    MK-->>AG: DomainResult
    SL-->>AG: DomainResult
    AG->>AG: Grain check → DuckDB left join → reported_roas / reconciled_roas → flag_roas_gap → Writer → Number check
    API-->>A: ticket awaiting_report_review + DraftReport (rows có cờ + thresholds)
    A->>API: POST /report/decision {approve, revision: 1} (RBAC → pass)
    API-->>M: ticket published → PublishedReport (không có SQL)
```

---

## 6. Deployment

```mermaid
graph LR
    subgraph Dev["Demo MVP1–MVP3 — Docker Compose local (D04)"]
        dFE["frontend"]
        dBE["backend<br/>+ manifest ngân hàng SQL<br/>+ SessionStore in-memory"]
        dMK[("postgres<br/>Marketing")]
        dSL[("postgres<br/>Sales")]
        dFE --> dBE --> dMK
        dBE --> dSL
    end

    subgraph GCP["Final — Cloud Run (A15)"]
        rFE["Cloud Run<br/>frontend image"]
        rBE["Cloud Run<br/>backend image<br/>--min-instances=1 --max-instances=1<br/>index ngân hàng SQL build sẵn<br/>SessionStore in-memory"]
        sPG[("Cloud SQL Postgres<br/>DB marketing + DB sales")]
        SM["Secret Manager<br/>API key, DB password"]
        rFE --> rBE
        rBE --> sPG
        rBE --> SM
    end

    rBE --> LLM["LLM API"]
```

- **MVP1–MVP3 chạy Docker Compose local (D04)**: 1 máy, 1 process backend → `SessionStore` in-memory dùng chung được, không cần flag gì. Cloud Run chỉ ở **Final (A15)**.
- Cloud Run là **stateless**: container có thể bị tắt/tạo lại bất cứ lúc nào, file ghi vào đĩa sẽ mất.
  Vì vậy manifest / index ngân hàng SQL (target: Chroma) được build sẵn vào image (đọc-only lúc chạy); SQL mẫu / YAML đổi → build lại image.
- **Ticket store ở Final vẫn là `SessionStore` in-memory** → phải chạy `--min-instances=1 --max-instances=1`:
  - `--max-instances=1`: Cloud Run mặc định tự scale ra nhiều container, mỗi container có RAM riêng → request Gate 1 có thể rơi vào
    container không có ticket. Giới hạn 1 instance thì mọi request dùng chung 1 bộ nhớ.
  - `--min-instances=1`: Cloud Run mặc định **scale to zero** khi rảnh (không có request) → container bị tắt, `SessionStore` mất hết ticket
    (vd Manager gửi ticket, Analyst 20 phút sau mới mở thì ticket đã mất). Giữ tối thiểu 1 instance thì container không bị tắt vì rảnh.
  - Đánh đổi (chấp nhận cho demo): **tốn chi phí** giữ 1 container chạy liên tục kể cả khi không ai dùng; vẫn **mất ticket** khi container
    restart / deploy lại; không scale được. Target: ticket store + audit log trong Postgres → bỏ được cả 2 flag.
- Cả 2 domain đều Postgres → prod có thể dùng **1 instance Cloud SQL, 2 database**, mỗi domain 1 user read-only riêng (đỡ chi phí so với 2 instance). Chờ chốt (mục 9 D).

---

## 7. Component Details

| Component | Technology | Vai trò | Mức |
|-----------|-----------|---------|-----|
| Frontend | Next.js | Manager: gửi ticket, trả lời clarification, đọc report · Analyst: hàng đợi, Gate 1, Gate 2 | Cơ bản |
| Backend | FastAPI | API `/tickets*`, auth mock, RBAC ở Gate 1 | Cơ bản |
| Agent orchestration | LangGraph | Retrieval → Planner → Validator → (Gate 1) → Executor → Aggregator → Writer → (Gate 2) | Cơ bản |
| Ngân hàng SQL + Selector | Manifest + Selector (demo, B03: rule / LLM / NumPy cosine, B chọn; embedding tùy chọn) · Chroma (target) | Chọn SQL mẫu đã duyệt theo `template_id` | Cơ bản |
| Planner | LLM + code | Phân 4 nhánh, điền tham số, tạo biến thể khi cần | Cơ bản |
| Semantic layer | YAML theo domain | Nguồn chuẩn định nghĩa metric + policy | Cơ bản |
| Connectors | Postgres (Marketing), Postgres (Sales) | Chạy SQL read-only từng nguồn | Cơ bản |
| Validator | sqlglot + `EXPLAIN` | Kiểm tra cú pháp + cost trước Gate 1 | Cơ bản |
| RBAC | Python (code) | Check theo `X-User` ở `GET /plan`, `/plan/decision`, `/report/decision` | Cơ bản |
| Grain check | Python + DuckDB (code) | Kết quả từng domain đúng grain `period × campaign_id` | Cơ bản |
| Aggregator | DuckDB in-memory | Left join, `COALESCE`, `reported_roas` / `reconciled_roas`, `flag_roas_gap`, `compare_period` | Cơ bản |
| Writer + Number check | LLM + Python (code) | Viết `summary_text`, đối chiếu mọi con số | Cơ bản |
| Ticket store + Audit log | `SessionStore` in-memory (demo) · bảng Postgres (target) | Ticket, plan revisions, report, quyết định 2 gate, lần bị `403` | Cơ bản |
| Cache | In-memory (MVP) | Giảm số query & chi phí LLM | Nâng cao |
| Data quality / drift | Kiểm định thống kê + sqlglot lineage | Phát hiện drift, giải thích biến động ROAS | Nâng cao |
| Federated query | Trino, BigQuery | Truy vấn liên nguồn tập trung | Nâng cao |
| Eval | Golden set ticket ROAS | Đo độ chính xác retrieval / biến thể / câu trả lời | Nâng cao |
| Deploy | Docker Compose local (MVP1–MVP3, D04) · Cloud Run (Final, A15) · Cloud SQL (target) | Môi trường chạy demo / prod | Cơ bản |

---

## 8. Mapping ràng buộc của đề → thiết kế

| Ràng buộc (đề DATA-08) | Xử lý ở đâu |
|------------------------|-------------|
| HITL xem kế hoạch truy vấn trước khi chạy | Gate 1 (mục 2): Analyst xem Plan + SQL + `est_cost`, biến thể phải xác nhận từng query. Thêm Gate 2 duyệt kết quả trước khi tới Manager |
| Governance, không vượt rào domain | RBAC theo `X-User` ở Gate 1 + Manager không chạm SQL / DB + audit log (mục 2, 3) |
| Kiểm tra cú pháp, phân quyền, ước lượng cost bằng code | Validator syntax + `EXPLAIN` trước Gate 1; RBAC ở Gate 1 (mục 2) |
| Con số diễn giải khớp 100% kết quả | Number check sau Writer + Analyst duyệt ở Gate 2 (mục 2) |
| Hiệu năng / chi phí nhiều nguồn được kiểm soát | SQL mẫu đã duyệt + `EXPLAIN` ngưỡng (`too_broad`) + cache (nâng cao) |
| Độ chính xác kết quả hợp nhất | SQL mẫu đã duyệt + Grain check + Aggregator DuckDB (mục 2) + Eval (mục 7) |
| Semantic layer nhất quán | YAML + SQL mẫu trong repo là nguồn chuẩn → index ngân hàng SQL (mục 3) |
| AST/lineage + kiểm định thống kê, giải thích biến động | Data quality (mục 4) |

---

## 9. Câu hỏi mở / đề xuất, chờ nhóm chốt

| # | Vấn đề | Trạng thái |
|---|--------|------------|
| A | Vai trò Domain Owner | Chưa chốt. Demo **không** có (contract bỏ `GET /catalog`). Đề xuất target: review PR semantic YAML + SQL mẫu của domain mình, xem audit log. |
| B | Semantic layer | YAML theo domain là nguồn chuẩn, index cùng SQL mẫu vào ngân hàng SQL. |
| C | Aggregator | ✅ **Đã chốt:** DuckDB in-memory; `reported_roas`, `reconciled_roas` và cờ UC03 tính bằng code (contract #9, #18). |
| D | Deploy | ✅ **Đã chốt theo plan v2.2:** MVP1–MVP3 chạy **Docker Compose local** (D04). **Final** (A15) deploy Cloud Run `--min-instances=1 --max-instances=1` + `SessionStore` in-memory (không scale to zero → không mất ticket khi rảnh; đánh đổi: tốn chi phí giữ 1 container chạy liên tục); manifest ngân hàng SQL build vào image. Target: ticket store + audit log trong Postgres, Chroma. **Còn cần chốt vì chi phí:** đề xuất 1 instance Cloud SQL Postgres, 2 database + docker-compose (dev). |
| E | Domain | ✅ **Đã chốt 19/11:** Marketing (`ad_spend`, `campaigns`) + Sales (`orders`, `refunds`, `order_attribution`), cả 2 Postgres. Thay Ô tô / Gọi xe bản 17/11. |
| F | Khóa join | ✅ **Đã chốt 19/11 (với B):** `period × campaign_id`, left join từ Marketing; `channel` lấy từ `campaigns`; `reconciled_revenue` = Net Sales (v2.2: đơn `completed`, gross − discount − refund trong 30 ngày) × `credit_weight` (Linear). |
| G | Retry khi Grain check fail | Demo: không retry → `failed` (`grain_error`), Analyst revise. Target: retry = chạy lại query trên DB → cần giới hạn. |
| H | Writer | ✅ **Đã chốt:** LLM viết `summary_text`; Number check fail → `null`, Analyst tự viết qua `edited_summary` ở Gate 2. |
| I | Vị trí HITL | ✅ **Đã chốt 19/11, thay bản 17/11 "HITL trước Router, duyệt plan bằng lời":** 2 cổng do Analyst — Gate 1 (Plan + **SQL**) và Gate 2 (kết quả). Lý do: Analyst là người dùng tool chính (bottleneck) và đọc được SQL; SQL lấy từ mẫu đã duyệt nên có sẵn trước khi duyệt → validate (syntax + `EXPLAIN`) trước Gate 1, Analyst thấy luôn `est_cost` / `too_broad`. |
| J | RBAC chạy ở đâu | ✅ **Đã chốt 19/11:** theo `X-User` ở `GET /plan` + `/plan/decision` + `/report/decision` (lúc tạo ticket chưa biết Analyst nào mở). Bị chặn → `403`, ticket ở lại hàng đợi. |
| K | Ticket mơ hồ hỏi lại ai | ✅ **Đã chốt 19/11:** Manager, kèm danh sách lựa chọn (`POST /tickets/{id}/clarification`). |
| L | Grain | ✅ **Đã chốt 19/11:** tham số `week \| month`, mặc định `month`. |
| M | Ngưỡng retrieval cho 4 nhánh | Chưa chốt, phụ thuộc cách chọn của Selector (B03, B quyết). Nếu dùng NumPy cosine / Chroma: top-k, ngưỡng similarity "vừa khít" vs "ngoài nhóm", khoảng cách giữa 2 mẫu đầu để coi là "mơ hồ". Cần golden set ticket để chỉnh. |
| N | Quy trình đưa mẫu vào ngân hàng SQL | Chưa chốt: ai duyệt mẫu mới (Analyst hay Domain Owner), biến thể được duyệt nhiều lần có thành mẫu mới không. |
| O | Gate 2 có check RBAC không | ✅ **Đã chốt 19/11:** có, check ở `/report/decision` (contract mục 1 #15). Lý do: `DraftReport` chứa số liệu mọi domain trong plan; không check thì Analyst thiếu quyền vẫn duyệt được. |
| P | Mốc cho phần v2.2 chưa nêu | ✅ **Đã chốt theo plan v2.2:** Writer + Number check ở **MVP3** (B10, B11) · Planner trả `needs_clarification` / `unsupported` từ **MVP1** (B01), luồng Manager trả lời clarification đầy đủ ở **MVP2** (A05, D07) · demo chạy Docker Compose local (D04), deploy Cloud Run ở **Final** (A15). "SQL Guard" trong v2.2 = Validator ở mục 2. |
| — | Giá trị k (retry biến thể), ngưỡng `EXPLAIN`, TTL cache | Chưa có số, chốt khi implement. |

---

## 10. Trạng thái triển khai được kiểm chứng ngày 26/11/2026

Mục này cập nhật trạng thái **đã triển khai** của sơ đồ target phía trên, trên `develop` commit `bb7476b`. Phần mô tả mốc 22/11 ở đầu file là lịch sử; không dùng nó làm trạng thái nghiệm thu hiện tại. Branch `feat/number-check` đang tách riêng nên chưa tính vào trạng thái `develop` ở đây.

```mermaid
flowchart LR
    Manager --> API[FastAPI Ticket API]
    API --> Planner[Planner OpenAI + Selector]
    Planner --> Gate1[Gate 1: Analyst duyệt plan]
    Gate1 --> SQL[Executor: SQL mẫu chỉ đọc]
    SQL --> MK[(Marketing PostgreSQL)]
    SQL --> SL[(Sales PostgreSQL)]
    MK --> R[Reconciliation DuckDB]
    SL --> R
    R --> Writer[Writer template + grounding]
    Writer --> Gate2[Gate 2: Analyst duyệt draft]
    Gate2 --> Published[PublishedReport cho Manager]
```

| Thành phần | Trạng thái trên commit này | Bằng chứng |
|---|---|---|
| Hai data product | Marketing và Sales là hai PostgreSQL có reader riêng; semantic contract và lineage ở [`catalog`](../catalog/marketing_contract.md), [`data lineage`](data_lineage_contract.md). | [`golden SQL local`](../eval/evidences/gate3_c_local/README.md): ba case PASS trên DB seed. |
| Planner và SQL mẫu | Planner thật phân tích ticket, Selector chọn mẫu trong manifest. `exclude_channels` đã có trong SQL/contract sau PR #40; Planner hiểu câu N5 đầy đủ còn cần kiểm E2E riêng. | `src/agents/planner.py`, `src/agents/template_selector.py`, `catalog/template_manifest.yaml`. |
| Duyệt và phân quyền | Gate 1 trước query, Gate 2 trước publish; RBAC dựa trên `X-User` demo. | `tests/test_api/test_ticket_gates.py`, [`Guardrails & Safety`](guardrails_safety_report.md). |
| Đối soát và báo cáo | `ReconciliationEngine` ghép theo `period × campaign_id`, tính ROAS/cờ; Writer template sinh lời và grounding kiểm claim. Trên `develop` này `checks.number` UC03 vẫn `skipped`. | `src/services/reconciliation.py`, `src/services/report_generator.py`; PR Number Check riêng cần merge để đổi trạng thái. |
| Performance | Mười lượt pipeline local với OpenAI và hai DB seed đã đo. | [`Cost & Performance local`](../eval/evidences/gate3_c_local/README.md). |

**Chưa xác nhận ở production:** URL, độ trễ thực địa, xác thực production, validator `EXPLAIN` thật, lưu ticket bền vững. Các phần target trong mục 1–9 không được coi là đã hoàn thành chỉ vì có trên sơ đồ.
