# Architecture Diagram — DATA-08

> **Draft — target architecture, chưa implement.** Chờ nhóm chốt (xem [mục 9](#9-câu-hỏi-mở--đề-xuất-chờ-nhóm-chốt)).
> Code hiện tại trong `src/` vẫn là template ReAct; khi mâu thuẫn, code là source of truth.
> Cập nhật: 2026-11-17.

**Đề tài:** AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh.

**Hướng tiếp cận:** agent điều phối truy vấn liên domain (**Ô tô — MySQL**, **Gọi xe — Postgres**),
mỗi domain là một data product có owner riêng. Hai domain ghép với nhau ở mức đã aggregate theo
khóa **tháng × `region_code`** (xem [mục 9](#9-câu-hỏi-mở--đề-xuất-chờ-nhóm-chốt), E–F). Lấy cảm hứng từ Uber QueryGPT: **không** "prompt → SQL" một bước,
mà là pipeline nhiều agent nhỏ (plan → retrieve context → sinh SQL theo domain → kiểm tra bằng code
→ chạy → hợp nhất → viết câu trả lời có nguồn), có HITL cho User duyệt plan **bằng lời** trước khi sinh SQL
(Validator + `EXPLAIN` chạy sau Approve, trước khi Executor chạy), và mọi bước kiểm tra
cú pháp / quyền / chi phí / con số đều **xác định bằng code**, không giao cho LLM.

---

## Phạm vi demo 21/11

Các mục 1–9 bên dưới mô tả **kiến trúc target**. Demo 21/11 theo PRD chỉ dùng một phần, cụ thể:

| Thành phần | Target | Demo 21/11 |
|------------|--------|------------|
| Planner | LLM phân rã câu hỏi thành câu con theo domain | Nhận diện 3 mẫu câu hỏi Q1–Q3; câu khác → báo "chưa hỗ trợ" hoặc hỏi lại |
| Catalog | LlamaIndex + Chroma | YAML tĩnh |
| SQL agent | LLM sinh SQL theo dialect | SQL template điền tham số (tháng, `region_code`) |
| Validator | sqlglot syntax · RBAC/RLS · EXPLAIN cost | **Giữ đủ:** AST đúng 1 `SELECT`, allowlist, RBAC/RLS, `EXPLAIN` + ngưỡng. SQL template cũng phải qua Validator |
| Retry SQL agent | Validator / Grain check fail → SQL agent viết lại (≤ k) | Không áp dụng: Validator / Grain check fail → báo lỗi |
| HITL, Executor read-only, Grain check, DuckDB aggregator, Number check | Như mục 2 (HITL trước Router) | Giữ. Planner check RBAC mức domain trước HITL (`forbidden` sớm); User duyệt plan bằng lời (không hiện SQL, không có `est_cost`); sau Approve, Validator fail → báo lỗi, không chạy query |
| Writer | LLM viết câu trả lời có nguồn | LLM hoặc template — nhóm chốt (mục 9, H) |
| Cache, Data quality / drift, Trino / BigQuery | Nâng cao (mục 4, 7) | Để sau demo |
| UI | Chat, duyệt plan, trang Domain Owner | Tối thiểu: User duyệt plan + xem kết quả; Domain Owner chỉ xem metric / bảng / nguồn |

**3 mẫu câu hỏi demo hỗ trợ** (trích từ PRD — file ngoài repo):

- **Q1:** Tháng 10/2026, theo từng `region_code`: số xe bán hợp lệ và số chuyến gọi xe hoàn tất?
- **Q2:** Tháng 10/2026, theo từng `region_code`: doanh thu ô tô và doanh thu gọi xe (hiển thị riêng)?
- **Q3:** Tháng 9 và 10/2026, mỗi `region_code`: doanh thu hai mảng thay đổi thế nào (chênh lệch tính bằng code)?

Khác đơn vị tiền / thuế thì **không** cộng tổng hoặc tính tỷ trọng liên domain.

---

## 1. System Overview

```mermaid
graph TB
    U([User]) --> FE
    DO([Domain Owner]) --> FE

    FE["Frontend<br/>Next.js"] -->|"REST + SSE"| API

    subgraph Backend["Backend — FastAPI"]
        API["API + Auth<br/>RBAC theo role/domain"]
        Agent["LangGraph Agent<br/>planner → router → SQL agents → aggregator"]
        Cache["Cache<br/>câu hỏi + kết quả query"]
        Audit[("Audit log")]
        API --> Agent
        Agent <--> Cache
        API --> Audit
        Agent --> Audit
    end

    Agent --> LLM["LLM Service"]
    Agent --> Catalog["Catalog data product<br/>LlamaIndex + Chroma"]
    Semantic["Semantic layer<br/>YAML theo domain"] -->|index| Catalog

    subgraph Conn["Connector layer — read-only"]
        MY[("Ô tô<br/>MySQL")]
        PG[("Gọi xe<br/>Postgres")]
    end
    Agent --> Conn
    Region["Bảng mã khu vực chung<br/>region_code (conformed dimension)"]
    Semantic -.->|"tham chiếu"| Region

    subgraph Adv["Nâng cao"]
        Trino["Trino<br/>federated query"]
        BQ[("BigQuery")]
    end
    Agent -.-> Trino
    Trino -.-> Conn
    Trino -.-> BQ
```

- **User**: đặt câu hỏi, xem & duyệt query plan, nhận câu trả lời có trích nguồn.
- **Domain Owner**: quản lý catalog + access policy của domain mình, xem audit log (chi tiết [mục 3](#3-data--governance-layer)).

---

## 2. Agent Flow (LangGraph)

```mermaid
flowchart TD
    Q([Câu hỏi của User]) --> C{"Cache hit?"}
    C -->|hit| Ans
    C -->|miss| Cat["Catalog search<br/>tìm data product, metric, SQL mẫu"]
    Cat --> P["Planner (LLM)<br/>phân rã thành câu con theo domain"]
    P --> B{"Query budget<br/>≤ N câu con?"}
    B -->|vượt| P
    B -->|ok| RB{"RBAC mức domain (code)<br/>role được cấp mọi domain trong plan?"}
    RB -->|không| Deny([forbidden + ghi audit, chưa sinh SQL])
    RB -->|có| H{"HITL<br/>User duyệt plan bằng lời<br/>(không hiện SQL)"}
    H -->|sửa| P
    H -->|reject| Stop([Dừng, không chạy query])
    H -->|approve| R["Router<br/>fan-out song song"]

    subgraph SQLAgents["Per-domain SQL agents"]
        S1["Ô tô agent<br/>MySQL dialect"]
        S2["Gọi xe agent<br/>Postgres dialect"]
    end
    R --> S1 & S2

    S1 & S2 --> V{"Validator (code, sau Approve, trước khi chạy)<br/>sqlglot syntax → RBAC/RLS → EXPLAIN cost"}
    V -->|"fail, retry ≤ k"| SQLAgents
    V -->|"fail quá k lần"| Err
    V -->|pass| X["Executor<br/>read-only + result cache"]
    X --> G{"Grain check (code, trên kết quả)<br/>1 dòng = 1 tháng × 1 region_code?"}
    G -->|"fail, retry ≤ k<br/>kèm lỗi cụ thể"| SQLAgents
    G -->|"fail quá k lần"| Err
    G -->|pass| A["Aggregator<br/>DuckDB join theo tháng × region_code,<br/>xử lý xung đột"]
    A --> DQ["Data quality check<br/>drift, lệch giữa nguồn → cảnh báo"]
    DQ --> W["Writer (LLM)<br/>trả lời + trích nguồn"]
    W --> N{"Number check (code)<br/>số khớp 100% kết quả?"}
    N -->|pass| Ans([Trả lời + nguồn + SQL])
    N -->|"fail lần 1 → viết lại"| W
    N -->|"fail lần 2"| Err([Báo lỗi + trả bảng kết quả thô])
```

| Node | Làm gì | Tương ứng Uber QueryGPT |
|------|--------|-------------------------|
| Cache | Trả lời ngay nếu câu hỏi/plan đã chạy gần đây (có TTL) | Caching để giảm chi phí LLM + query |
| Catalog search | Lấy data product, schema, định nghĩa metric, SQL mẫu tương tự | Schema & Table Agent + vector DB |
| Planner | Phân rã câu hỏi liên domain thành câu con, mỗi câu 1 domain | Intent Agent |
| Query budget | Giới hạn số câu con / câu hỏi; vượt → Planner rút gọn plan | Kiểm soát "rủi ro truy vấn nặng" |
| RBAC mức domain | **Trước HITL:** role không được cấp ≥ 1 domain trong plan → `forbidden` ngay, ghi audit, không hỏi User duyệt plan không chạy được — **thuần code** | — (governance Data Mesh) |
| HITL | **Trước Router:** `interrupt` LangGraph, User xem plan **bằng lời** (câu con theo domain, chỉ số, khoảng thời gian, khóa ghép tháng × `region_code`) — **không hiện SQL**: approve (→ Router) / sửa (→ Planner) / reject | Human-in-the-loop cho truy vấn quan trọng |
| SQL agent | Column pruning + sinh SQL đúng dialect của nguồn; câu con liên domain luôn aggregate về tháng × `region_code` | Column Pruning Agent + SQL generation |
| Validator | **Sau Approve, trước khi chạy:** parse AST (sqlglot) → kiểm tra quyền (RBAC/RLS lớp 2, mức bảng / dòng) → ước lượng cost (`EXPLAIN`), fail ở bước nào báo lỗi của bước đó — **thuần code**, chặn cứng kể cả khi User đã Approve | Kiểm tra cú pháp, logic, rủi ro trước khi chạy |
| Executor | Chạy SQL qua connector bằng user read-only | — |
| Grain check | **Trên kết quả:** có cột `month` + `region_code`; không trùng khóa (`COUNT(*) = COUNT(DISTINCT (month, region_code))`); `month` đã cắt về đầu tháng; `region_code` có trong bảng mã khu vực. Fail → SQL agent viết lại (chung giới hạn k) kèm lỗi cụ thể — **thuần code** | — (đảm bảo join liên domain đúng grain) |
| Aggregator | Load kết quả vào DuckDB in-memory, join theo tháng × `region_code`, phát hiện xung đột (vd khu vực chỉ có ở 1 domain) | — (phần Data Mesh riêng của đề) |
| Writer + Number check | Viết câu trả lời; code đối chiếu mọi con số với kết quả, sai → viết lại 1 lần, vẫn sai → báo lỗi | — (ràng buộc "khớp 100%" của đề) |

---

## 3. Data & Governance Layer

```mermaid
graph TB
    subgraph Domain["Mỗi domain = 1 data product"]
        YAML["Semantic layer YAML<br/>bảng, cột, metric, owner, policy"]
        DB[("Source DB")]
    end

    DO([Domain Owner]) -->|"sửa YAML / policy"| YAML
    DO -->|xem| Audit[("Audit log")]
    YAML -->|"index pipeline<br/>khi YAML đổi"| Chroma["Chroma<br/>LlamaIndex"]
    DB -->|"schema introspection<br/>phát hiện schema drift"| Chroma

    Agent["Agent"] -->|retrieve| Chroma
    Agent -->|"SQL đã qua Validator"| Policy{"RBAC/RLS<br/>role được phép domain?"}
    Policy -->|có| DB
    Policy -->|không| Deny([Từ chối + ghi audit])
    Agent --> Audit
```

- **YAML là nguồn chuẩn** cho định nghĩa metric (semantic layer); Chroma chỉ là index để tìm kiếm.
  Đổi định nghĩa = sửa YAML qua PR → diff rõ, owner review được.
- **Governance**: role chỉ thấy/truy vấn domain được cấp; agent không vượt rào sang domain khác.
  Mọi query (kể cả bị từ chối) ghi audit log: ai hỏi, plan, SQL, domain, cost, thời gian.
- **Schema drift**: index pipeline so schema thật với YAML, lệch → cảnh báo Domain Owner
  (hạn chế "metadata cũ" mà Uber nêu).
- **Bảng mã khu vực chung** (`region_code`): conformed dimension dùng chung cho cả 2 domain.
  Mỗi domain tự map dữ liệu gốc (địa chỉ đại lý, điểm đón...) sang `region_code` trong data product
  của mình; YAML khai báo cột nào là `region_code` và cột thời gian nào dùng để cắt tháng.

---

## 4. Data Quality: Drift & Giải thích biến động (Nâng cao)

```mermaid
flowchart LR
    T["Trigger<br/>định kỳ hoặc khi User hỏi 'vì sao X thay đổi'"] --> M["Tính metric theo kỳ<br/>từ semantic layer"]
    M --> S{"Kiểm định thống kê (code)<br/>z-score row count/null rate<br/>KS test / PSI phân phối<br/>schema diff"}
    S -->|"không lệch"| OK([Ghi nhận, không cảnh báo])
    S -->|lệch| L["Lineage<br/>sqlglot AST → column-level lineage"]
    L --> D["Phân rã đóng góp<br/>theo dimension / bảng upstream"]
    D --> E["LLM giải thích<br/>chỉ dùng số đã tính"]
    E --> Out(["Báo cáo nguyên nhân<br/>+ cảnh báo Domain Owner"])
```

- **Phát hiện** bằng kiểm định thống kê xác định (không hỏi LLM "có drift không").
- **Truy nguyên** bằng lineage: parse SQL/biến đổi thành AST để biết metric phụ thuộc cột/bảng nào,
  từ đó khoanh vùng nguyên nhân (nguồn upstream đổi, định nghĩa metric khác nhau giữa domain, dữ liệu bẩn).
- **Giải thích**: LLM chỉ diễn giải từ số liệu đã tính sẵn → vẫn qua Number check như mục 2.

---

## 5. Ví dụ: một câu hỏi liên domain

> "Top 3 khu vực có nhiều chuyến gọi xe nhất Q3/2026, và số ô tô bán ra theo từng tháng ở các khu vực đó?"

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Next.js
    participant AG as Agent
    participant CT as Catalog
    participant RH as Gọi xe (Postgres)
    participant CA as Ô tô (MySQL)

    U->>FE: Đặt câu hỏi
    FE->>AG: POST /api/v1/query (header X-Role: user, X-User)
    AG->>CT: Tìm data product + metric "số chuyến", "xe bán ra"
    AG->>AG: Planner → 2 câu con, join key = tháng × region_code → check RBAC mức domain
    AG-->>FE: status = awaiting_approval: plan bằng lời, không SQL (interrupt)
    U->>FE: Approve
    FE->>AG: POST /api/v1/query/{session_id}/decision {action: approve}
    AG->>AG: Router → SQL từng domain → Validator (syntax → RBAC → EXPLAIN)
    par Song song
        AG->>RH: SQL số chuyến GROUP BY tháng, region_code (plan đã duyệt, SQL đã validate)
    and
        AG->>CA: SQL số xe bán GROUP BY tháng, region_code (plan đã duyệt, SQL đã validate)
    end
    RH-->>AG: Kết quả (đã aggregate)
    CA-->>AG: Kết quả (đã aggregate)
    AG->>AG: Grain check 2 kết quả → DuckDB join tháng × region_code → lấy top 3 → Writer → Number check
    AG-->>FE: Trả lời + nguồn (domain, bảng, SQL)
```

---

## 6. Deployment

```mermaid
graph LR
    subgraph Dev["Dev — docker-compose"]
        dFE["frontend"]
        dBE["backend<br/>+ Chroma index"]
        dPG[("postgres<br/>Gọi xe")]
        dMY[("mysql<br/>Ô tô")]
        dFE --> dBE --> dPG
        dBE --> dMY
    end

    subgraph GCP["Prod — Google Cloud"]
        rFE["Cloud Run<br/>frontend image"]
        rBE["Cloud Run<br/>backend image<br/>Chroma build sẵn trong image"]
        sPG[("Cloud SQL<br/>Postgres")]
        sMY[("Cloud SQL<br/>MySQL")]
        SM["Secret Manager<br/>API key, DB password"]
        rFE --> rBE
        rBE --> sPG
        rBE --> sMY
        rBE --> SM
    end

    rBE --> LLM["LLM API"]
```

- Cloud Run là **stateless**: container có thể bị tắt/tạo lại bất cứ lúc nào, file ghi vào đĩa sẽ mất.
  Vì vậy Chroma được build sẵn vào image (đọc-only lúc chạy); YAML đổi → build lại image.
- Cloud SQL tính tiền theo giờ chạy instance → cần chốt (xem mục 9, D).

---

## 7. Component Details

| Component | Technology | Vai trò | Mức |
|-----------|-----------|---------|-----|
| Frontend | Next.js | Chat, hiển thị & duyệt plan, trang Domain Owner | Cơ bản |
| Backend | FastAPI | API, auth, RBAC, SSE stream | Cơ bản |
| Agent orchestration | LangGraph | Planner → HITL → router → SQL agents → Validator → executor → aggregator → writer | Cơ bản |
| Planner / Writer | LLM | Phân rã câu hỏi; viết câu trả lời có nguồn | Cơ bản |
| Catalog | LlamaIndex + Chroma | Tìm data product, schema, metric, SQL mẫu | Cơ bản |
| Semantic layer | YAML theo domain | Nguồn chuẩn định nghĩa metric + policy | Cơ bản |
| Connectors | MySQL (Ô tô), Postgres (Gọi xe) | Chạy SQL read-only từng nguồn | Cơ bản |
| Bảng mã khu vực | Bảng dimension `region_code` dùng chung | Khóa join liên domain (cùng với tháng) | Cơ bản |
| Validator | sqlglot + RBAC/RLS + `EXPLAIN` | Kiểm tra cú pháp, quyền, cost trước khi chạy | Cơ bản |
| Aggregator | DuckDB in-memory | Join/merge kết quả nhiều nguồn | Cơ bản |
| Grain check | Python + DuckDB (code) | Kiểm tra kết quả từng domain đúng grain tháng × `region_code` trước khi join | Cơ bản |
| Number check | Python (code) | Đối chiếu mọi con số với kết quả query | Cơ bản |
| Audit log | Bảng trong Postgres | Ghi lại mọi plan/query/từ chối | Cơ bản |
| Cache + query budget | In-memory (MVP) | Giảm số query & chi phí LLM | Nâng cao |
| Data quality / drift | Kiểm định thống kê + sqlglot lineage | Phát hiện drift, giải thích biến động | Nâng cao |
| Federated query | Trino, BigQuery | Truy vấn liên nguồn tập trung | Nâng cao |
| Eval | BIRD-SQL, Spider 2.0 (+ golden set liên domain) | Đo độ chính xác SQL + câu trả lời liên nguồn | Nâng cao |
| Deploy | Docker, Cloud Run, Cloud SQL | Môi trường prod | Cơ bản |

---

## 8. Mapping ràng buộc của đề → thiết kế

| Ràng buộc (đề DATA-08) | Xử lý ở đâu |
|------------------------|-------------|
| HITL xem kế hoạch truy vấn trước khi chạy | Node HITL trước Router (mục 2): User duyệt plan bằng lời trước khi sinh SQL; Validator + `EXPLAIN` chặn tiếp bằng code trước khi Executor chạy |
| Governance, không vượt rào domain | RBAC mức domain trước HITL (mục 2) + RBAC/RLS trong Validator + Policy (mục 3) |
| Kiểm tra cú pháp, phân quyền, ước lượng cost bằng code | Validator (mục 2) |
| Con số diễn giải khớp 100% kết quả | Number check sau Writer (mục 2) |
| Hiệu năng / chi phí nhiều nguồn được kiểm soát | Cache + query budget + EXPLAIN cost |
| Độ chính xác kết quả hợp nhất | Grain check + Aggregator DuckDB (mục 2) + Eval (mục 7) |
| Semantic layer nhất quán | YAML nguồn chuẩn → Chroma (mục 3) |
| AST/lineage + kiểm định thống kê, giải thích biến động | Data quality (mục 4) |

---

## 9. Câu hỏi mở / đề xuất, chờ nhóm chốt

| # | Vấn đề | Đề xuất (chờ nhóm chốt) |
|---|--------|-------------------------|
| A | Quyền Domain Owner | Quản lý catalog + access policy domain mình, xem audit log. Chưa thêm HITL thứ 2 (owner duyệt query). |
| B | Semantic layer | YAML theo domain là nguồn chuẩn, index vào Chroma. |
| C | Aggregator | DuckDB in-memory để join chính xác theo khóa chung. |
| D | Deploy | Cloud SQL (prod) + docker-compose (dev); Chroma build vào image. **Cần chốt vì chi phí Cloud SQL.** |
| E | Số domain | ✅ **Đã chốt:** 2 domain — Ô tô (MySQL) + Gọi xe (Postgres); tạm bỏ BĐS. Lý do: đề chỉ yêu cầu ≥ 2 nguồn; 4 người, deadline 21/11 → 3 domain không kịp. |
| F | Khóa join liên domain | ✅ **Đã chốt:** tháng × `region_code`. Lý do: 2 domain không chung khách hàng/giao dịch → chỉ ghép được ở mức đã aggregate; hai bên dùng chung 1 bảng mã khu vực. |
| — | Bảng mã khu vực đặt ở đâu, ai là owner; cách map dữ liệu gốc → `region_code` ở mỗi domain | Chưa chốt. |
| G | Retry của Grain check | Grain check fail = query **đã chạy** trên DB, retry = chạy lại → **mỗi lần retry Grain check tính vào query budget**. Seed data nhỏ nên chưa đáng lo, nhưng cần chặn khi lên data thật. (Chỉ áp dụng target; demo không retry.) |
| H | Writer trong demo 21/11 | LLM hay template? Chưa chốt. LLM thì tự nhiên hơn nhưng phụ thuộc Number check; template thì chắc chắn khớp số. |
| I | Vị trí HITL | ✅ **Đã chốt lại 17/11 (thay bản "HITL sau Validator"):** HITL **trước** Router (Planner → budget → RBAC mức domain → HITL → Router → SQL → Validator → Executor). User duyệt plan **bằng lời**, không hiện SQL; Validator + `EXPLAIN` chạy sau Approve. Lý do: (1) user cuối không đọc SQL → hiện SQL + `est_cost` ở màn duyệt không giúp họ quyết định, chỉ gây rối; (2) duyệt sớm → sai hướng thì sửa ngay ở plan, không tốn công sinh SQL / `EXPLAIN` (đáng kể khi chuyển sang LLM sinh SQL); (3) an toàn không phụ thuộc người duyệt: Validator vẫn chặn cứng bằng code sau Approve. **Đánh đổi:** `too_broad` (`EXPLAIN` vượt ngưỡng) chỉ báo **sau** Approve; màn 02b không còn `est_cost`. ✅ **Chốt thêm:** Planner check RBAC mức domain trước HITL → `forbidden` báo sớm ở `POST /query`, User không phải duyệt plan không chạy được; Validator vẫn check RBAC/RLS lại sau Approve (defence-in-depth). Đã cập nhật theo: `api_contract.md` + `wireframe-ui-flow/ui-flow.md` (02b hiện plan bằng lời, bỏ "SQL thu gọn"). |
| — | Giá trị N (số câu con tối đa), k (số lần retry Validator / Grain check), TTL cache | Chưa có số, chốt khi implement. |
