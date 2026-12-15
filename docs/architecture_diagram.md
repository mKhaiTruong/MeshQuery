# Architecture Diagram — DATA-08

> Cập nhật bằng chứng Gate 3 đến ngày 05/12/2026; mô tả runtime đối chiếu code `develop@2295b51` ngày 04/12. Mục 10 ghi riêng các mốc production A xác nhận và trạng thái AR11 mới hơn. Các mốc MVP và thiết kế nâng cao dưới đây là kế hoạch v2.2, không phải bảng trạng thái nghiệm thu. [API contract](api_contract.md)

**Đề tài:** AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh.

**UC03 hiện tại:** `TicketService` dùng `ReportBuilderAdapter`:
`Executor → DomainResult[] → ReconciliationEngine (DuckDB) → EvidenceBundle → Writer → Number Check → DraftReport`.
Engine tính 2 ROAS, median/cờ và comparisons theo contract; Linear vẫn nằm trong SQL Sales.
Number Check đối chiếu lời Writer với evidence bằng code: khớp → `pass`; sai → `fail` và `summary_text=null`.
INT-02 (`query_metric`, `rank_metric`, `filter_metric`, `trend_analysis`) đi nhánh render bằng code riêng, Number Check `pass` theo cách dựng báo cáo. Fallback đơn domain qua `RawReportBuilder` (ví dụ `compare_period`) vẫn `skipped`; không áp trạng thái này cho mọi plan đơn domain. Chi tiết: [reconciliation.md](reconciliation.md), [trạng thái runtime](#10-trạng-thái-runtime-đối-chiếu-ngày-04122026).
Các sơ đồ thiết kế v2.2 và phần nâng cao mô tả target; không phải mọi thành phần đều đã triển khai. Luồng ticket hiện được điều phối bởi `TicketService`; graph LangGraph của API agent là luồng riêng. Xem mục 10 để phân biệt code hiện có với target.

**Hướng tiếp cận (đổi hướng 19/11):** Manager gửi **ticket** hỏi về hiệu quả quảng cáo (**Reported ROAS** do nền tảng ads tự báo vs **Reconciled ROAS** đối soát với doanh thu Sales) trên 2 domain
**Marketing** (chi phí quảng cáo) và **Sales** (doanh thu), cả 2 đều **Postgres**, mỗi domain là một data product có owner riêng.
Hai domain ghép ở mức đã aggregate theo khóa **`period × campaign_id`**.
Planner **không sinh SQL tự do**: nó tìm (retrieval) trong **ngân hàng SQL mẫu đã duyệt**, chỉ điền tham số hoặc, khi buộc phải, để LLM chỉnh mẫu thành **biến thể**.
Analyst (người dùng tool chính) duyệt ở **2 cổng**: Gate 1 (Plan + SQL, trước khi chạy) và Gate 2 (kết quả, trước khi publish cho Manager).
Mọi bước kiểm tra cú pháp / chi phí / quyền / grain / con số đều **xác định bằng code**, không giao cho LLM.

---

## Scope theo mốc (plan v2.2)

Bảng ghi các mốc theo kế hoạch v2.2. Xem mục 6 để biết cấu hình đang deploy.

| Mốc | Ngày | Có gì (thêm so với mốc trước) | Chưa có |
|-----|------|-------------------------------|---------|
| **MVP1** | 21/11 | **Dev-only.** Ticket → Planner (trả được `needs_clarification` / `unsupported`, B01) → **Selector** chọn template từ **manifest** (B03; cách chọn — rule / LLM / NumPy cosine — do B quyết, embedding là **tùy chọn** theo v2.2, "MVP1 chưa cần vector DB") → **2 SQL mẫu** (Marketing + Sales, `kind = template`) → Executor → **2 `DomainResult` thật** từ 2 Postgres | Gate 1 / Gate 2, reconcile (join + 2 loại ROAS + cờ), SQL Guard, biến thể, UI |
| **MVP2** | 28/11 | **SQL Guard** (syntax/AST đúng 1 `SELECT` read-only → `EXPLAIN` + ngưỡng) · **reconciliation** (Grain check → DuckDB left join `period × campaign_id` → `reported_roas` / `reconciled_roas` → `flag_roas_gap`) · **Gate 1** (RBAC theo `X-User`, Approve / Revise / Reject) · luồng **Manager trả lời clarification** đầy đủ (`POST /clarification` + chip ở M1; A05, D07) | Gate 2, biến thể |
| **MVP3** | 05/12 | **Writer + Number check** (B10, B11) · **Gate 2** (`DraftReport` → `PublishedReport`, RBAC ở `/report/decision`) · **biến thể** (`awaiting_variant_approval`, tick từng query) · **dashboard UC03** · cờ "số tạm" cohort maturity (task C10 của C) | Deploy cloud |
| **Final** | — | Deploy bản web và backend. Bản production chạy trên Railway, xem mục 6. | — |

- **Chạy local** bằng Docker Compose (D04). Bản nghiệm thu có URL trên Railway.
- **Target nâng cao** gồm Chroma, cache, data quality / drift, Trino / BigQuery, SSE và UI Domain Owner. Demo dùng REST đồng bộ và auth **MOCK** qua header `X-Role` / `X-User`.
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
        Tickets[("Ticket store<br/>PostgreSQL qua TICKET_DB_URL<br/>RAM khi biến này để trống")]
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
    X -->|"INT-02: op cuối là query / rank / filter / trend"| MT["Bảng metric (code)<br/>metric_table hoặc trend_table"]
    MT -->|"dữ liệu lệch (duplicate_row / period_mismatch / negative_spend)"| F3(["failed: grain_error"])
    MT --> RD["summary_text render tất định (code)<br/>không qua Writer LLM · number = pass"]
    RD --> G2
    X -->|UC03| GC{"Grain check (code)<br/>1 dòng = 1 period × 1 campaign_id?"}
    GC -->|fail| F2(["failed: grain_error"])
    GC -->|pass| AG["Aggregator (DuckDB, code)<br/>left join period × campaign_id từ Marketing<br/>COALESCE reconciled_revenue → reported_roas / reconciled_roas<br/>→ flag_roas_gap → compare_period"]
    AG --> W["Writer (LLM)<br/>summary_text từ EvidenceBundle"]
    W --> N{"Number check (code)<br/>số trong summary khớp rows / comparisons?"}
    N -->|"fail → summary_text = null"| G2
    N -->|pass| G2{"Gate 2 — Analyst<br/>RBAC theo X-User (thiếu → 403, ở lại hàng đợi)<br/>duyệt DraftReport<br/>(sửa lời được, không sửa số)<br/>INT-02: edited_summary phải đúng bản render"}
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

**Nhánh INT-02 (4 intent metric, PR #62–#66):** `ReportBuilderAdapter` xem op cuối của plan. Nếu là 1 trong 4 op dưới đây, adapter dựng `DraftReport` bằng code và **không** gọi Writer LLM.

| Op | Code tính bảng | Summary | Gate 2 |
|----|----------------|---------|--------|
| `query_metric` | Tổng + bảng theo campaign → `metric_table` | Render tất định bằng code: số trong lời lấy thẳng từ bảng, nên Number check `pass` | Analyst chỉ được gửi `edited_summary` **giống hệt** bản render |
| `rank_metric` | `metric_table` theo thứ tự hạng | 〃 | 〃 |
| `filter_metric` | `metric_table` chỉ gồm dòng qua ngưỡng | 〃 | 〃 |
| `trend_analysis` | `trend_table` campaign × kỳ | 〃, chỉ liệt kê số, không nhận xét tăng / giảm | 〃 |

Args, luật sắp xếp / làm tròn và module render của từng op: [api_contract.md dòng 253–260](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/blob/2e72a5f6d0457d2b9e45dd0c96c689bd2c445601/docs/api_contract.md?plain=1#L253-L260).

**Trần LLM (PR #61):** tối đa `LLM_DAILY_CAP` lượt gọi LLM thật / ngày, mặc định 150, đếm chung mọi user. Hết lượt → `429 rate_limited`, không gọi provider. Khi có `TICKET_DB_URL`, bộ đếm lưu ở bảng Postgres `llm_daily_usage`, nên restart không reset và các instance dùng chung. Không có biến này thì vẫn đếm in-memory như cũ.

**RAG 2 tầng cho Planner (PR #72, #73):** trước khi gọi LLM, `analyze_ticket` có thể bổ sung 2 loại ngữ cảnh. Mỗi tầng có cờ riêng, mặc định tắt (`.env.example`), nên đo / bật được từng tầng hoặc cả hai. Đang bật cả hai trên live từ 02/12.

| Tầng | Cờ | Lấy gì | Đưa vào đâu | Khi lỗi |
|------|----|--------|-------------|---------|
| Tài liệu nghiệp vụ (#72) | `PLANNER_RAG_ENABLED=1` | Tài liệu `approved` trong `catalog/knowledge/` (glossary, metric, policy, use case), lọc theo role + domain, tối đa 2400 byte | HumanMessage `{"ticket": …, "retrieved_business_context": …}` + `CONTEXT_INSTRUCTIONS` cuối system prompt | Timeout 0.5 s, lỗi hoặc thiếu scope → trace `fallback`, chạy như không có RAG |
| Few-shot (#73) | `PLANNER_RAG_EXAMPLES=1` | Top-4 ví dụ gần nhất theo embedding từ `src/agents/planner_examples.yaml` (chỉ AR02 development + câu tự soạn) | Cuối system prompt, trước `CONTEXT_INSTRUCTIONS` | Không dựng được embedder (vd thiếu key) → log `planner_rag_retriever_unavailable`; lỗi embedding → log `planner_rag_retrieval_failed`; quá **4 s** (đo 2026-12-15: p95 ~3.5 s) → log `planner_rag_retrieval_timeout` (lần quá hạn vẫn chạy nốt ở nền để cache embedding của kho). Cả hai trường hợp dùng prompt gốc, không trả 502 |

- **Quyền đọc tài liệu tách khỏi quyền truy vấn DB:** scope của RAG lấy từ `knowledge_domains` của user (`RetrievalScope.from_permissions`), không dùng quyền domain dữ liệu. Ví dụ Manager `mgr_01` đọc được tài liệu Marketing + Sales nhưng vẫn không có quyền truy vấn DB. Tài liệu `analyst_only` chỉ Analyst đọc được.
- RAG chỉ ảnh hưởng bước hiểu câu hỏi. Validate domain / metric (code), Gate 1 và SQL mẫu đã duyệt giữ nguyên, nên RAG không cấp thêm quyền truy vấn.
- Kết quả đo trên AR02 held-out: [`eval/results/planner_rag_ablation.md`](../eval/results/planner_rag_ablation.md).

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
    subgraph Dev["Docker Compose local (D04)"]
        dFE["web (Next.js)"]
        dBE["backend (FastAPI)"]
        dMK[("postgres<br/>Marketing")]
        dSL[("postgres<br/>Sales")]
        dTK[("postgres<br/>Tickets + llm_daily_usage")]
        dFE --> dBE --> dMK
        dBE --> dSL
        dBE --> dTK
    end

    subgraph Prod["Railway production"]
        rFE["web (Next.js)<br/>URL công khai"]
        rBE["backend (FastAPI)"]
        rMK[("postgres<br/>Marketing")]
        rSL[("postgres<br/>Sales")]
        rTK[("postgres<br/>Tickets + llm_daily_usage")]
        rFE -->|mạng nội bộ| rBE
        rBE --> rMK
        rBE --> rSL
        rBE -->|TICKET_DB_URL| rTK
    end

    dBE --> Budget["LLM service<br/>trần lượt/ngày + max_tokens"]
    rBE --> Budget
    Budget --> LLM["LLM API"]
```

- Bản Railway có web công khai, backend gọi qua mạng nội bộ và ba PostgreSQL cho Marketing, Sales và Tickets. [Live URL](https://web-production-242c229d.up.railway.app)
- PR #42 lưu ticket dạng JSONB qua `PostgresTicketRepository` khi có `TICKET_DB_URL`. A đã bật cấu hình này trên Railway và xác nhận ticket còn sau khi redeploy ngày 27/11. [Worklog 27/11](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/blob/c0bca69f8ac7584dedc58388dd180e31b1a4814e/WORKLOG.md#L174)
- Docker Compose trên `develop` có service `tickets_db` riêng cho local. Khi chạy backend với `TICKET_DB_URL` để trống, ứng dụng lưu ticket trong bộ nhớ của tiến trình.
- Khi có `TICKET_DB_URL`, `llm_daily_usage` dùng cùng PostgreSQL với ticket để lưu bộ đếm LLM qua restart và giữa các instance (PR #61). Mặc định `LLM_DAILY_CAP=150`, `LLM_MAX_TOKENS=1024`; hết trần lượt gọi trả `429 rate_limited` trước provider. Đây là trần số lượt gọi, không phải ngân sách tiền cho cả LLM và embedding.
- **A xác nhận production `2295b51` ngày 04/12, đã gồm #79/#85/#86** trong [cập nhật issue #83](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732). Mốc mới nhất: backend live `9099823` từ 06/12 22:10, đã có #100 và #105 (tắt route `/chat` cũ). Xem [Production ở mục 10](#production-trên-railway) để biết bằng chứng của từng mốc; không đồng nhất HEAD của `develop` với bản deploy.
- Seed T8–11 từ #80 tự chạy khi khởi tạo DB mới, nhưng cập nhật image backend không tự nạp vào DB đã có volume. **A đã xác nhận nạp seed lên production ngày 04/12 và kiểm tra trend khớp số** trong [issue #83](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732). [Hướng dẫn seed/coverage](data_seed_coverage.md) và [bằng chứng local](../eval/evidences/issue76_seed_coverage/README.md) vẫn ghi riêng phạm vi đo local.

---

## 7. Component Details

| Component | Technology | Vai trò | Mức |
|-----------|-----------|---------|-----|
| Frontend | Next.js | Manager: gửi ticket, trả lời clarification, đọc report · Analyst: hàng đợi, Gate 1, Gate 2 | Cơ bản |
| Backend | FastAPI | API `/tickets*`, auth mock, RBAC ở Gate 1; trần `LLM_DAILY_CAP` (mặc định 150 lượt / ngày, hết → `429`), có `TICKET_DB_URL` thì đếm bền ở bảng Postgres `llm_daily_usage` (PR #61) | Cơ bản |
| Điều phối ticket | `TicketService` | Planner → Validator → Gate 1 → Executor → `ReportBuilderAdapter` → Gate 2; nhánh UC03 và INT-02 ở mục 10. Graph LangGraph của API agent là luồng riêng. | Cơ bản |
| Ngân hàng SQL + Selector | Manifest + Selector (demo, B03: rule / LLM / NumPy cosine, B chọn; embedding tùy chọn) · Chroma (target) | Chọn SQL mẫu đã duyệt theo `template_id` | Cơ bản |
| Planner | LLM + code | Phân 4 nhánh, điền tham số, tạo biến thể khi cần | Cơ bản |
| Semantic layer | YAML theo domain | Nguồn chuẩn định nghĩa metric + policy | Cơ bản |
| Connectors | Postgres (Marketing), Postgres (Sales) | Chạy SQL read-only từng nguồn | Cơ bản |
| Validator | `DevQueryValidator` trong runtime mặc định | Guard SELECT-only, estimate tổng hợp bằng 0; AST + `EXPLAIN` thật là target, không phải năng lực production đã xác nhận | Demo / target |
| RBAC | Python (code) | Check theo `X-User` ở `GET /plan`, `/plan/decision`, `/report/decision` | Cơ bản |
| Grain check | Python + DuckDB (code) | Kết quả từng domain đúng grain `period × campaign_id` | Cơ bản |
| Aggregator | DuckDB in-memory | Left join, `COALESCE`, `reported_roas` / `reconciled_roas`, `flag_roas_gap`, `compare_period` | Cơ bản |
| Báo cáo + Number Check | Template Python + grounding UC03; render tất định INT-02 | UC03 kiểm lời với evidence, sai → `fail`/`summary_text=null`. INT-02 lấy số trực tiếp từ bảng, kiểm `edited_summary` bằng đúng bản render. LLM tham gia phân loại yêu cầu sửa lời UC03. | Cơ bản |
| Ticket store | `PostgresTicketRepository` qua `TICKET_DB_URL` (PR #42) | Lưu ticket và trạng thái để đọc lại sau khi backend khởi động lại | Cơ bản |
| Cache | In-memory (MVP) | Giảm số query & chi phí LLM | Nâng cao |
| Data quality / drift | Kiểm định thống kê + sqlglot lineage | Phát hiện drift, giải thích biến động ROAS | Nâng cao |
| Federated query | Trino, BigQuery | Truy vấn liên nguồn tập trung | Nâng cao |
| Eval | Golden set ticket ROAS | Đo độ chính xác retrieval / biến thể / câu trả lời | Nâng cao |
| Deploy | Docker Compose local, Railway production | Môi trường phát triển và nghiệm thu | Cơ bản |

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
| D | Deploy | Docker Compose cho local. Bản nghiệm thu chạy trên Railway với PostgreSQL lưu ticket (PR #42). Xem mục 6. |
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
| P | Mốc cho phần v2.2 chưa nêu | Writer + Number Check ở MVP3 (B10, B11). Planner trả `needs_clarification` và `unsupported` từ MVP1 (B01). Luồng Manager trả lời clarification ở MVP2 (A05, D07). Cấu hình deploy thực tế ở mục 6. "SQL Guard" trong v2.2 là Validator ở mục 2. |
| Q | INT-02: 4 intent metric | ✅ **Đã tích hợp (PR #62–#66):** tính bảng bằng code, render summary tất định, Gate 2 chỉ nhận `edited_summary` đúng bản render. ROAS hiện làm tròn half-up 2 chữ số trong code. Từ #81, Revise không tái tạo được báo cáo metric trả `409` hướng dẫn Reject, không yêu cầu sửa vào ô lời bị khóa. [API contract](api_contract.md), [runtime mục 10](#10-trạng-thái-runtime-đối-chiếu-ngày-04122026). |
| — | Giá trị k (retry biến thể), ngưỡng `EXPLAIN`, TTL cache | Chưa có số, chốt khi implement. |

---

## 10. Trạng thái runtime đối chiếu ngày 04/12/2026

Phần này thay snapshot UC03 ngày 26/11 bằng đối chiếu code đã merge trên
`develop@2295b51` (04/12). Đây là mô tả runtime và bằng chứng được dẫn bên dưới,
không phải tuyên bố đã kiểm thử E2E mọi chức năng trên production. Luồng ticket
được điều phối bởi `TicketService`; không đi qua graph LangGraph của API agent riêng.

```mermaid
flowchart TD
    Manager["Manager qua Next.js"] --> API["FastAPI / TicketService"]
    API --> Planner["Planner: intent, metric, kỳ, bộ lọc"]
    KB["RAG tài liệu nghiệp vụ<br/>PLANNER_RAG_ENABLED"] -.-> Planner
    EX["RAG few-shot top-4<br/>PLANNER_RAG_EXAMPLES"] -.-> Planner
    Planner --> Selector["Selector: SQL mẫu từ manifest<br/>bind tham số + SELECT-only validator"]
    Selector --> Gate1["Gate 1: Analyst duyệt plan và SQL"]
    Gate1 --> SQL["Executor + reader connectors"]
    SQL --> MK[("Marketing PostgreSQL")]
    SQL --> SL[("Sales PostgreSQL")]
    MK --> Results["DomainResult[]"]
    SL --> Results
    Results --> Adapter["ReportBuilderAdapter"]
    Adapter -->|"UC03"| R["ReconciliationEngine / DuckDB<br/>join period x campaign_id, ROAS, cờ"]
    R --> UC["Template UC03 + grounding<br/>Number Check pass/fail"]
    Adapter -->|"4 intent INT-02"| MT["Metric / trend table bằng code<br/>summary tất định, number = pass"]
    Adapter -->|"compare_period / plan khác"| FB["Fallback report builder<br/>không mặc định coi là summary INT-02"]
    UC --> Gate2["Gate 2: Analyst duyệt báo cáo"]
    MT --> Gate2
    FB --> Gate2
    Gate2 --> Published["PublishedReport cho Manager"]
    API --> Store[("PostgreSQL Tickets<br/>ticket + llm_daily_usage khi có TICKET_DB_URL")]
```

### Các thành phần đã có trong code

| Thành phần | Trạng thái trên `2295b51` | Nguồn đối chiếu |
|---|---|---|
| Nguồn dữ liệu | Marketing và Sales là hai PostgreSQL, mỗi nguồn có reader; ghép sau aggregate theo `period × campaign_id`. | [Marketing contract](../catalog/marketing_contract.md), [Sales contract](../catalog/sales_contract.md), [lineage](data_lineage_contract.md). |
| Planner / SQL mẫu | Các intent UC03, compare_period và 4 intent INT-02 đều đã có runtime. Selector lấy template trong manifest, bind kỳ/kênh; `exclude_channels` ở Marketing, Sales đối soát qua phép join. | [Capability registry](../src/agents/capability_registry.py), [Planner](../src/agents/planner.py), [Selector](../src/agents/template_selector.py), [manifest](../catalog/template_manifest.yaml). |
| RAG tài liệu nghiệp vụ (#72) | `PLANNER_RAG_ENABLED=1` bổ sung tài liệu `approved` trong `catalog/knowledge/`, lọc theo role và `knowledge_domains`; timeout 0.5 s hoặc thiếu scope thì fallback. Quyền đọc tài liệu không cấp quyền query DB. | [Planner context](../src/agents/agentic_rag/planner_context.py), [Knowledge Base](../src/agents/agentic_rag/knowledge_base.py). |
| RAG few-shot (#73/#74) | `PLANNER_RAG_EXAMPLES=1` lấy top-4 ví dụ từ bank riêng bằng embedding, nối vào system prompt. Hai cờ RAG độc lập, mặc định bật (cấu hình shipping = eval baseline, xem mục Công tắc). Search quá 4 s (tính từ lúc bắt đầu, chạy song song guard) dùng prompt gốc, giữ search nền để làm ấm cache. Embedding được cache (LRU trong process + SQLite trên đĩa khi đặt `PLANNER_RAG_EMBED_CACHE_DIR`; eval live tự dùng `eval/.embed_cache`), cache hit không gọi mạng. | [Example retriever](../src/agents/example_retriever.py), [Planner](../src/agents/planner.py). |
| Hai Gate / RBAC | Gate 1 duyệt trước query, Gate 2 trước publish; quyền dựa trên `X-User` demo. Backend kiểm lại quyền theo domain của plan. Auth header là cơ chế demo, không phải hệ thống đăng nhập production đầy đủ. | [TicketService](../src/services/ticket_service.py), [gate tests](../tests/test_api/test_ticket_gates.py), [Guardrails & Safety](guardrails_safety_report.md). |
| UC03 / Number Check | Engine tính ROAS/cờ bằng code. `build_draft` render template UC03, kiểm grounding độc lập; khớp → `pass`, sai → `fail` và `summary_text=null`. Không mô tả đây là LLM tự tính số hay tự viết toàn bộ draft. | [Reconciliation](../src/services/reconciliation.py), [report generator](../src/services/report_generator.py), [grounding](../src/services/report_grounding.py). |
| INT-02 (#62–#66) | Nhánh cuối `query_metric` / `rank_metric` / `filter_metric` dựng `metric_table`; `trend_analysis` dựng `trend_table`. Summary render bằng code từ bảng, không qua Writer LLM; Number Check `pass` theo cách dựng. Gate 2 chỉ nhận lời sửa khớp đúng bản render. | [Adapter](../src/services/report_builder_adapter.py), [metric evidence](../src/services/metric_evidence.py), [API contract](api_contract.md). |
| Ticket / trần LLM (#42/#61) | Khi có `TICKET_DB_URL`, ticket và bộ đếm lượt LLM được lưu PostgreSQL. Mặc định 150 lượt/ngày dùng chung user, output tối đa 1024 token/lượt; vượt trần lượt gọi → `429`, không gọi provider. | [App startup](../src/main.py), [LLM budget](../src/services/llm.py), [Postgres stores](../src/services/ticket_repository.py). |
| Seed T8–11 / coverage (#80) | Code đã có file seed bổ sung, loader chạy lại không nhân dữ liệu, truy vấn coverage theo tháng. Bằng chứng local: 3 golden tháng 10 cũ + 6 case mới PASS; coverage theo `spend_date` và completed `order_date` có attribution. | [Seed/coverage handoff](data_seed_coverage.md), [bằng chứng local](../eval/evidences/issue76_seed_coverage/README.md), [coverage script](../scripts/report_data_coverage.py). |
| Verifier / Revise (#79/#85/#86) | #79 thêm semantic verifier độc lập cho `query_metric`; #85/#86 cập nhật Gate 1 Revise và chuẩn hóa tham số/cách nói. Có trên `2295b51`; A xác nhận bản này đã deploy ngày 04/12 và thử Revise đổi kỳ / chỉ lấy kênh / top N thành công. | [Planner](../src/agents/planner.py), [plan revision](../src/agents/plan_revision.py), [xác nhận production của A](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732). |

### Giới hạn cần giữ rõ khi nghiệm thu

- SQL Guard mặc định vẫn là `DevQueryValidator`: SELECT-only, estimate bằng 0.
  AST/`EXPLAIN` thật, Chroma, Trino/BigQuery, cache query, drift và UI Domain Owner
  trong các sơ đồ target không được coi là đã triển khai chỉ vì xuất hiện trong thiết kế.
- `compare_period` đã dựng được plan, nhưng đi fallback của adapter; không gán
  chung cam kết summary/Number Check của INT-02 cho mọi plan so sánh kỳ.
- Coverage là tháng có dòng quan sát, không xác nhận đã nạp đủ mọi ngày/campaign.
  C đã bàn giao query; cảnh báo coverage trong API/UI của A/D là việc tiếp theo.
- Số đo 10 lượt trong [Cost & Performance local](../eval/evidences/gate3_c_local/README.md)
  là bằng chứng pipeline local ngày 26/11, không phải benchmark production của
  phiên bản mới có RAG/verifier. Cần đo lại cùng workload trên bản live được chốt.
- Bộ held-out AR11 và runner đã merge qua [PR #87](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/87)
  vào `develop@dcf6ed0` ngày 05/12. A đã chạy 1 lượt trên 30 câu; [báo cáo AR11](../eval/results/planner_ar11_v1.md)
  đã merge qua PR #97: đúng trạng thái 26/30, plan khớp 14/18 câu hợp lệ, false acceptance 0/6.
  Phép đo chỉ đến plan trước Gate 1, không chạy SQL và không phải benchmark production.
  Không đưa AR11 vào RAG/prompt; sau khi dùng các lỗi này để sửa Planner, cần bộ held-out mới
  để đo độ chính xác trên câu chưa từng dùng.

### Production trên Railway

[Live URL](https://web-production-242c229d.up.railway.app) ·
[Health check](https://web-production-242c229d.up.railway.app/api/health).

| Thông tin | Bằng chứng và giới hạn |
|---|---|
| Mốc deploy A xác nhận ngày 04/12 | [Cập nhật issue #83](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732): live `2295b51`, deployment backend `a7aa302d`, redeploy lúc 11:34. Đã gồm #79/#85/#86; web giữ nguyên vì lần cập nhật này không đổi `web/`. |
| Bản live được ghi nhận mới hơn | Backend live `9099823` từ 06/12 22:10, đã có #100 (sửa lỗi verifier ở [issue #98](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/98)) và #105. Bản trước: `3e3e25d` từ 05/12 19:28 (bản chạy pilot 06/12, xem [`eval/pilot/`](../eval/pilot/)). |
| Route boilerplate tắt (#105) | [PR #105](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/105) merge `9099823`: `/chat`, `/chat/resume`, `/status` (không role, không qua `LLM_DAILY_CAP`, dùng gpt-4o) mặc định trả 404, chỉ bật bằng `LEGACY_CHAT_ENABLED`. Live 06/12 22:10: `/api/v1/status`, `/api/v1/chat` trả 404. |
| Phạm vi code và dữ liệu | Mốc `2295b51` đã gồm 4 intent INT-02, RAG 2 tầng, lưu ticket/trần LLM bền, #79/#85/#86 và seed T8–11 (#80). Việc nạp seed production có xác nhận riêng của A ở #83, không chỉ suy từ file trong repo. |
| RAG trên live | [Worklog 02/12](../WORKLOG.md#2026-12-02) ghi A đã bật `PLANNER_RAG_ENABLED` và `PLANNER_RAG_EXAMPLES`. Ngày 04/12, A chạy `load_knowledge_base()` qua Railway SSH và ghi nhận **31 tài liệu KB** trong [issue #83](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732). Từ 15/12 hai cờ mặc định bật trong repo (xem mục Công tắc bên dưới). |
| Seed production T8–11 (#80) | A xác nhận đã nạp ngày 04/12 trong [issue #83](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/83#issuecomment-7409399732). Số dòng nguồn A ghi theo tháng 08 / 09 / 10 / 11: Marketing `ad_spend` **3 / 5 / 4 / 4**, Sales `orders` **5 / 5 / 7 / 6**. Không đồng nhất số dòng `orders` nguồn với coverage chỉ đếm đơn `completed` có attribution. |
| Kiểm tra chức năng trên live của A | Cùng cập nhật #83: trend chi phí T8–T11 **550 triệu / 875 triệu / 1 tỷ / 1,05 tỷ**, khớp tính tay; Revise Gate 1 đổi kỳ / chỉ lấy kênh / top N thành công. Đây là các phép thử được A ghi nhận, không thay cho toàn bộ golden suite hay benchmark hiệu năng. |
| Kiểm tra dịch vụ ngày 04/12 | C gọi `/api/health`, nhận `status=ok`, `env=production`. Payload không có mã commit, nên health không xác minh độc lập live đang chạy SHA nào hoặc cờ RAG hiện tại. |
| Lưu ticket | PostgreSQL qua `TICKET_DB_URL`; A đã ghi nhận ticket còn sau restart ở [worklog 27/11](../WORKLOG.md#2026-11-27). |
| Lỗi verifier #98 (đã sửa) | [Issue #98](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/98): verifier trả `unsupported` nhầm cho một số câu `query_metric` chứa tên kênh. [PR #100](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/100) đã merge vào `develop` tại commit `5b9431e` (NFC-normalize input và che tên kênh trước verifier); backend live `9099823` từ 06/12 22:10, đã có #100. |
| Bằng chứng production còn thiếu trong hồ sơ C | Output toàn bộ golden suite / coverage production và benchmark 3–5 ticket UC03 trên cùng bản live được chốt. Seed đã nạp và test trend của A đã có xác nhận riêng; bằng chứng local #80 không thay cho các phép đo production còn lại. |

Khi A xác nhận hoặc redeploy phiên bản mới hơn, cập nhật SHA cùng nguồn xác nhận,
giữ ngày và phạm vi của các phép thử đã có, rồi lưu golden/coverage và đo lại hiệu năng
trên đúng bản đó. Không coi trạng thái merge trên GitHub là bằng chứng deploy hoặc
gộp kết quả AR11 trước Gate 1 với kiểm thử SQL/báo cáo trên production.

### Công tắc: một cấu hình shipping

- Mọi cờ khai báo ở [`catalog/flags.yaml`](../catalog/flags.yaml), đọc qua `src.flags.flag(name)`; bảng sinh tự động ở [`RUNBOOK.md`](../RUNBOOK.md).
- **Luật: `default` trong flags.yaml = cấu hình shipping (production) = cấu hình eval baseline.** Số AR12 / HO1 live
  mô tả đúng app chạy với default, không cần tiền tố env. `act_eval.py` (live) từ chối chạy khi cờ baseline bị ghi đè.
- Env (Railway) / `.env` chỉ để ghi đè local hoặc khẩn cấp (vd tắt RAG khi embedding provider sập). Ghi đè lâu dài
  nghĩa là app lệch baseline → đổi `default`, đo lại, cập nhật baseline.
- Unit test pin RAG 2 tầng tắt ([`tests/conftest.py`](../tests/conftest.py)) để chạy offline, $0; test nào kiểm RAG tự bật cờ.
---

## 11. Patterns áp dụng (gợi ý mentor, #82)

Đối chiếu trên `develop` tại commit `dcf6ed0` (05/12/2026).

| Pattern | Áp dụng ở đâu | Bằng chứng / số đo |
|---|---|---|
| **Divide & Conquer** | LLM chỉ phân loại intent / metric / kênh / status. Code tự trích kỳ, top N, ngưỡng từ chính câu hỏi rồi ghi đè giá trị LLM trả: [`resolve_periods`, `resolve_trend_range`](../src/agents/planner.py), [`extract_ranking`, `extract_threshold`](../src/agents/capability_parameters.py), gom trong `_validate_analysis` (`planner.py`). | AR11 held-out (30 câu chưa dùng để chỉnh, 1 lượt): status 26/30, **0/6 câu ngoài phạm vi bị ra plan** (false acceptance). [Báo cáo AR11](../eval/results/planner_ar11_v1.md) đã merge qua PR #97. |
| **Branch → Resolve → Merge** | RAG 2 tầng chạy nhánh riêng, có timeout và fallback về prompt gốc: tài liệu nghiệp vụ [`retrieve_business_context`](../src/agents/agentic_rag/planner_context.py) (`RETRIEVAL_TIMEOUT_SECONDS = 0.5`, lỗi / quá hạn → không chèn context); few-shot `_system_prompt` trong [`planner.py`](../src/agents/planner.py) (`_RAG_EXAMPLES_TIMEOUT_SECONDS = 4.0`, quá hạn → prompt gốc, tìm kiếm chạy tiếp ở nền để cache). Không nhánh nào làm request lỗi. | Ablation AR02 held-out (26 câu × 5 lượt): status đúng **53.8% → 96.2%** khi bật cả hai tầng + #70. [`Planner RAG ablation`](../eval/results/planner_rag_ablation.md) |
| **Enrichment, Not Replacement** | Revise Gate 1 dựng `baseline` từ plan hiện tại; LLM chỉ trả phần thay đổi, code kiểm giá trị phải nằm trong góp ý rồi ghi đè lên `baseline` (`_apply_changes`, `_merge_revision` trong [`plan_revision.py`](../src/agents/plan_revision.py)). Góp ý chỉ làm 1 việc đi `_FAST_PATHS` bằng code, không gọi LLM. PR #85, #86. | Hết lỗi 500 khi Revise 4 intent metric (trước #86: 0/4 intent metric Revise được, luôn 500 khi LLM ra plan). Held-out 3 (câu mới): **0/15 → 5/15** câu cần sửa ra đúng; đo lại sau merge **WRONG 0** (không ra plan sai mà không báo), ERR 0. Nguồn: mô tả PR #86. |
| **Reflection Loop** | Đã có vòng critic: `run_classifier` (`planner.py`) retry khi JSON sai (`max_attempts=2`); Semantic Verifier `_verify_query_metric` (#79, viết lại ở #108) chấm bài Planner cho `query_metric`: nhận câu hỏi, metric Planner chọn và định nghĩa của metric đó cùng các metric dễ nhầm, dùng prompt riêng [`prompts/metric_verifier.md`](../prompts/metric_verifier.md) (1 lượt, không retry). Verdict `match` / `other_metric` / `unclear`; chỉ `match` **cùng metric** Planner chọn mới cho qua, còn lại (kể cả output sai schema hoặc lỗi provider) → hỏi lại. Verifier không bao giờ trả `unsupported`. #108: False Acceptance **0/24** ([`verifier_108.md`](../eval/results/verifier_108.md)). Đã thử thêm vòng sửa ở guard Revise (exp reflection `exp/revise-reflection` `906f5e1`, local, không push). | Exp reflection, 8 ca bị hỏi lại: cứu **0/8**. Bài học: guard Revise đọc góp ý bằng từ khóa, nên reflection chỉ sửa được lỗi mà code vốn tự sửa được. Hướng tiếp: Reflection cho verifier (#82 P2) + UI góp ý có cấu trúc (chip / trường) thay vì văn tự do. |

**Giới hạn đã biết:** Semantic Verifier (#79) từng phủ quyết nhầm câu `query_metric` có tên kênh (issue #98; AR11_08 là một ca). #100 sửa tạm bằng cách che tên kênh trước khi gửi verifier (live từ 05/12, `3e3e25d`; bản live hiện tại `9099823` từ 06/12 22:10). #108 bỏ bước che: verifier nhận câu gốc, prompt dặn bỏ qua kênh / kỳ (các guard khác đã kiểm), và không xác minh được thì hỏi lại thay vì `unsupported`. Regression #98 / AR11_08 trên #108: verifier `match` **9/9**, AR11_08 `ready` **2/2** ([`verifier_108.md`](../eval/results/verifier_108.md)). Số AR11 trong bảng trên đo trước #100. Verifier cũng tăng khoảng 546 ms p50 và phần lớn token LLM ở nhóm câu đã đo (PR #79).
