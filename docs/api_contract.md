# API Contract — MeshQuery AI (demo 21/11)

> **Draft — contract-first.** Mục 8: #1, #2 đã chốt 17/11, còn #3 (tên metric).
> Owner: A (FastAPI). Cập nhật: 2026-11-17.
> Nguồn bám: [architecture_diagram.md › Phạm vi demo 21/11](architecture_diagram.md#phạm-vi-demo-2111)
> · [ui-flow.md](wireframe-ui-flow/ui-flow.md) (màn 02b + bảng trạng thái màn 04).
> Khi mâu thuẫn với code trong `src/`: code là source of truth, file này phải cập nhật theo.

---

## 1. Quyết định đã chốt

| # | Quyết định | Ghi chú |
|---|------------|---------|
| 1 | Demo dùng **REST đồng bộ** | Diagram ghi `REST + SSE` là target → SSE (stream tiến trình ①–⑥) để **sau demo** |
| 2 | Auth demo = header `X-Role: user \| domain_owner` | **MOCK login**, không có token/user thật. Thiếu header hoặc giá trị khác → `401` |
| 3 | Prefix mọi endpoint: `/api/v1` | Khớp `app.include_router(router, prefix="/api/v1")` trong `src/main.py` |
| 4 | Không có field tổng / tỷ trọng liên domain | Khác thuế / định nghĩa doanh thu (`net_amount` vs `fare_amount`), có thể khác đơn vị tiền → tiền có `currency` riêng từng domain |
| 5 | 2 user mock cho role `user`, chọn bằng header `X-User` (bảng dưới) | Bắt buộc khi `X-Role: user`; thiếu hoặc sai → `401`. Cũng là **MOCK** |
| 6 | `domain_owner` gọi `POST /query` / `/decision` → `403` | Demo: Owner chỉ xem catalog. **Sau demo** (có login thật, 1 người nhiều role / quyền domain) mới tính cho Owner hỏi |
| 7 | Thêm `Result.raw_by_domain?: {<domain>: {columns, rows}}` | Bảng thô **riêng từng domain** (không join), dùng cho `grain_error` và `raw_only` |
| 8 | Thêm status `too_broad` (màn 04 "Câu hỏi quá rộng") | `EXPLAIN` vượt ngưỡng; có `error.suggestions`. Trả ở **`POST /decision`** sau Approve (có `plan`, chưa chạy query nào). Vượt query budget thì xử lý trước HITL (Planner rút gọn plan), không thành `too_broad`. Demo Q1–Q3 hiếm khi xảy ra, có để contract khớp UI |
| 9 | HITL **trước** Router: 02b chỉ hiện plan **bằng lời**, không có `sql` / `est_cost` | Chốt lại 17/11, thay bản "Validator trước HITL" (xem [architecture_diagram.md › mục 9, I](architecture_diagram.md#9-câu-hỏi-mở--đề-xuất-chờ-nhóm-chốt)). Validator (syntax → RBAC → `EXPLAIN`) chạy **sau Approve** → `too_broad` (và `forbidden` lớp 2) trả ở `POST /decision`. SQL chỉ hiện ở kết quả cuối, trong `Result.sources[].sql` |
| 10 | Planner chặn sớm **RBAC mức domain** | Plan đụng domain mà user không được cấp → `forbidden` trả ngay ở **`POST /query`** (có `plan`, chưa sinh SQL). Validator vẫn check RBAC lại sau Approve (defence-in-depth) |

### User mock (RBAC demo)

| `X-Role` | `X-User` | Domain được cấp | Dùng để demo |
|----------|----------|-----------------|--------------|
| `user` | `demo_all` | `car_sales`, `ride_hailing` | Q1–Q3 chạy đủ → `done` |
| `user` | `demo_car` | chỉ `car_sales` | Hỏi Q1–Q3 → plan có `ride_hailing` → Planner check RBAC mức domain → `POST /query` trả `forbidden` luôn (có `plan`, không cần Approve, chưa sinh SQL) |
| `domain_owner` | (không cần) | — (chỉ xem catalog) | `GET /catalog` |

---

## 2. Endpoints

| Method | Path | Role | Body | Response | Ghi chú |
|--------|------|------|------|----------|---------|
| `POST` | `/api/v1/query` | `user` | `QueryRequest` | `QueryResponse` | Bắt đầu 1 câu hỏi; demo thường trả `awaiting_approval` |
| `POST` | `/api/v1/query/{session_id}/decision` | `user` | `DecisionRequest` | `QueryResponse` | Duyệt plan (màn 02b). Approve → sinh SQL → Validator → chạy; có thể trả `too_broad` / `forbidden` (lớp 2). `edit` có trong contract nhưng **demo trả `501`** |
| `GET` | `/api/v1/catalog` | `domain_owner` | — | `CatalogResponse` | Chỉ xem metric / bảng / cột / nguồn. `user` gọi → `403` |
| `POST` | `/api/v1/chat` | — | `ChatRequest` (template) | `ChatResponse` | **Deprecated** — giữ đến khi B thay graph, rồi xóa |
| `POST` | `/api/v1/chat/resume` | — | `ResumeRequest` (template) | `ChatResponse` | **Deprecated** — như trên |

### HTTP status code

> Trạng thái nghiệp vụ (kể cả lỗi như `forbidden`, `grain_error`) trả **`200`** + `QueryResponse.status`.
> HTTP 4xx/5xx chỉ dùng cho lỗi ở tầng API.

| Code | Khi nào |
|------|---------|
| `200` | Request hợp lệ, xem `status` trong body |
| `401` | Thiếu `X-Role` hoặc giá trị không thuộc `user \| domain_owner`; hoặc `X-Role: user` mà thiếu / sai `X-User` |
| `403` | Sai role cho endpoint: `user` gọi `/catalog`, `domain_owner` gọi `/query` hoặc `/decision` |
| `404` | `session_id` không tồn tại (endpoint `/decision`) |
| `409` | Gọi `/decision` khi session **không** ở `awaiting_approval`; hoặc `POST /query` kèm `session_id` **đang** ở `awaiting_approval` (phải approve / reject plan cũ trước) |
| `422` | Body sai schema (Pydantic validation) |
| `501` | `action = edit` (demo chưa hỗ trợ) |
| `500` | Lỗi không lường trước trong API / graph; SQL template không parse được (bug) |

---

## 3. `QueryResponse.status` → màn hình UI

| `status` | Trả ở endpoint | Màn | Khi nào xảy ra | `plan` | `result` | `error` |
|----------|----------------|-----|----------------|:------:|:--------:|:-------:|
| `awaiting_approval` | `POST /query` | 02b | Planner + check RBAC mức domain pass, graph dừng ở HITL interrupt, **chưa sinh SQL**. Plan chỉ có mô tả bằng lời, không có `sql` / `est_cost` | ✅ | — | — |
| `clarify` | `POST /query` | 04 · Hỏi lại | Ý định chưa rõ (gần giống Q1–Q3 nhưng thiếu tháng / chỉ số) | — | — | ✅ (+ `suggestions`) |
| `unsupported` | `POST /query` | 04 · Ngoài phạm vi | Câu hỏi không thuộc Q1–Q3, hoặc guardrail chặn yêu cầu ghi/xóa | — | — | ✅ |
| `forbidden` | `POST /query` (chính) · `POST /decision` (lớp 2) | 04 · Không có quyền | **`POST /query`:** Planner check RBAC mức domain: role không được cấp ≥ 1 domain trong plan → **dừng cả plan**, không cần Approve, chưa sinh SQL. **`POST /decision`:** Validator RBAC sau Approve chặn lại (defence-in-depth; demo hầu như không xảy ra vì Planner đã chặn). Cả hai đều ghi audit log | ✅ | — | ✅ |
| `too_broad` | `POST /decision` | 04 · Câu hỏi quá rộng | Sau Approve: `EXPLAIN` của ≥ 1 domain vượt ngưỡng → **dừng cả plan**, không chạy query nào. Demo Q1–Q3 hiếm khi xảy ra | ✅ | — | ✅ (+ `suggestions`) |
| `done` | `POST /decision` | 03 | Approve → chạy query, Grain check + Number check pass | ✅ | ✅ | — |
| `rejected` | `POST /decision` | (ở lại hội thoại, "Đã hủy") | User bấm Reject → không chạy query nào | ✅ | — | — |
| `source_error` | `POST /decision` | 04 · Lỗi nguồn | DB của 1 domain không sẵn sàng; trả một phần nếu được | ✅ | có thể (1 phần) | ✅ |
| `grain_error` | `POST /decision` | 04 · Không ghép được | Kết quả 1 domain không đúng grain 1 dòng = 1 `month` × 1 `region_code` (demo: không retry, báo lỗi luôn) | ✅ | ✅ (`raw_by_domain`, `rows = []`, `answer_text = null`) | ✅ |
| `raw_only` | `POST /decision` | 04 · Chưa diễn giải được | Number check fail → chỉ bảng số liệu thô | ✅ | ✅ (`rows` + `raw_by_domain`, `answer_text = null`) | ✅ |

> **Thứ tự check trong Validator (sau Approve, trả ở `POST /decision`):** syntax/AST → RBAC → `EXPLAIN`. Fail ở bước nào trả status của bước đó và dừng, không check bước sau:
> - syntax lỗi (sqlglot không parse được) → HTTP **`500`**: demo dùng SQL template nên lỗi cú pháp là bug của nhóm, không phải lỗi của user.
>   Target (LLM sinh SQL): SQL agent retry ≤ k theo diagram rồi mới báo lỗi.
> - AST không phải đúng 1 `SELECT` read-only → `unsupported` + `error.code = write_not_allowed` (guardrail)
> - RBAC → `forbidden` (lớp 2; lớp 1 là Planner ở `POST /query`)
> - `EXPLAIN` vượt ngưỡng → `too_broad`

---

## 4. Request models

### `QueryRequest`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `message` | `string` (1–2000 ký tự) | ✅ | D (user nhập) | Câu hỏi tiếng Việt |
| `session_id` | `string` (uuid) | optional | D | Có → hỏi tiếp trong cùng hội thoại; không có → A sinh mới. Session đang `awaiting_approval` → `409` |
| `domain_filter` | `"car_sales" \| "ride_hailing" \| null` | optional | D (dropdown màn 01) | `null` = Tất cả. Thêm domain = mở rộng enum |

### `DecisionRequest`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `action` | `"approve" \| "edit" \| "reject"` | ✅ | D (nút 02b) | `edit` → `501` trong demo |
| `feedback` | `string` | optional | D | Dành cho `edit` (sau demo); `reject` có thể kèm lý do |

---

## 5. Response models

### `QueryResponse`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `session_id` | `string` (uuid) | ✅ | A | = LangGraph `thread_id` |
| `status` | enum (mục 3) | ✅ | A (map từ state của B) | |
| `plan` | `Plan \| null` | optional | B | Có/không theo bảng mục 3 |
| `result` | `Result \| null` | optional | B | |
| `error` | `Error \| null` | optional | B (A cho lỗi tầng API) | |

### `Plan`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `question_id` | `"Q1" \| "Q2" \| "Q3"` | ✅ | B (planner) | Demo chỉ 3 mẫu |
| `periods` | `string[]` dạng `YYYY-MM` | ✅ | B | vd `["2026-10"]`; Q3 = `["2026-09","2026-10"]` |
| `join_key` | `string[]` | ✅ | B | Cố định `["month","region_code"]` |
| `summary` | `string` | ✅ | B (planner, template) | Tóm tắt cả plan bằng lời, hiện đầu màn 02b |
| `sub_queries` | `SubQuery[]` | ✅ | B | 1 phần tử / domain |

### `SubQuery`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `domain` | `"car_sales" \| "ride_hailing"` | ✅ | B | Thêm domain = mở rộng enum |
| `source` | `"mysql" \| "postgres"` | ✅ | B | car_sales = mysql, ride_hailing = postgres |
| `metric` | `string` | ✅ | B | Tên metric trong catalog YAML (danh sách chính thức: mục 8) |
| `description` | `string` | ✅ | B (planner, template) | Mô tả câu con bằng lời cho user duyệt, vd "Đếm số xe bán hợp lệ theo tháng × khu vực, tháng 10/2026" |

> `SubQuery` **không có** `sql` / `est_cost`: lúc duyệt plan chưa sinh SQL, chưa chạy `EXPLAIN` (mục 1 #9).
> SQL đã chạy thật nằm ở `Result.sources[].sql`.

### `Result`

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `rows` | `Row[]` | ✅ | B (DuckDB aggregator) | Mỗi dòng = 1 `month` × 1 `region_code`; `[]` khi `grain_error` |
| `answer_text` | `string \| null` | ✅ (nullable) | B (writer) | `null` khi `raw_only` / `grain_error` |
| `sources` | `Source[]` | ✅ | B | Thẻ nguồn màn 03, 1 phần tử / domain; có SQL đã chạy thật (`Source.sql`) |
| `raw_by_domain` | `{<domain>: {columns: string[], rows: any[][]}}` | optional | B (executor) | Bảng thô riêng từng domain, không join. Có khi `grain_error` / `raw_only`. `rows[i][j]` ứng với `columns[j]` |
| `deltas` | `Delta[]` | optional | B (**code**, không phải LLM) | Chỉ có ở Q3 |

### `Delta` (Q3)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `region_code` | `string` | ✅ | B | |
| `domain` | `string` | ✅ | B | |
| `metric` | `string` | ✅ | B | |
| `from_month` | `string` `YYYY-MM` | ✅ | B | vd `"2026-09"` |
| `to_month` | `string` `YYYY-MM` | ✅ | B | vd `"2026-10"` |
| `from_value` | `number` | ✅ | B | |
| `to_value` | `number` | ✅ | B | |
| `diff` | `number` | ✅ | B (**code**) | `to_value − from_value` |
| `currency` | `string` | optional | B | Chỉ khi metric là tiền |

### `Row` / `DomainValue` / `Source` / `Error`

| Model | Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|-------|------|----------|--------|---------|
| `Row` | `month` | `string` `YYYY-MM` | ✅ | B (DuckDB aggregator) | |
| | `region_code` | `string` | ✅ | B (DuckDB aggregator) | Mã khu vực dùng chung (conformed dimension) |
| | `values` | `{<domain>: DomainValue}` | ✅ | B (DuckDB aggregator) | Key = tên domain (`car_sales`, `ride_hailing`, …). Domain lỗi / bị lọc → **không có key**. Thêm domain mới (vd BĐS) không đổi schema |
| `DomainValue` | `metric` | `string` | ✅ | B | |
| | `value` | `number` | ✅ | B (executor) | |
| | `currency` | `string` (vd `"VND"`) | optional | B (từ catalog YAML) | **Chỉ có khi metric là tiền** (Q2, Q3); riêng từng domain |
| `Source` | `domain` | `string` | ✅ | B | |
| | `table` | `string` | ✅ | B (từ catalog YAML) | vd `car_sales.orders` |
| | `metric_definition` | `string` | optional | B (từ catalog YAML) | Định nghĩa từ catalog YAML |
| | `sql` | `string` | ✅ | B (SQL template) | SQL đã qua Validator + chạy thật; nút "Xem truy vấn SQL" trong thẻ nguồn. **Nơi duy nhất** SQL xuất hiện trong response |
| `Error` | `code` | `string` | ✅ | B (A cho lỗi tầng API) | Trùng giá trị `status`, hoặc `write_not_allowed` cho guardrail |
| | `message` | `string` | ✅ | B (A cho lỗi tầng API) | Tiếng Việt, hiện thẳng lên UI |
| | `suggestions` | `string[]` | optional | B | Chip lựa chọn (`clarify`, `unsupported`, `too_broad`) |
| | `denied_domains` | `string[]` | optional | B (validator RBAC) | Chỉ cho `forbidden` |

> Q3: `rows` có 2 tháng × mỗi `region_code`; chênh lệch nằm trong `deltas` (B tính bằng code).
> `answer_text` chỉ diễn giải lại, số phải khớp `deltas` (Number check).

### `CatalogResponse` (`GET /catalog`, đọc từ YAML tĩnh)

| Field | Type | Bắt buộc | Ai tạo | Ghi chú |
|-------|------|----------|--------|---------|
| `domains[]` | `CatalogDomain[]` | ✅ | A (đọc YAML) | |
| `domains[].domain` | `string` | ✅ | | `car_sales` / `ride_hailing` |
| `domains[].source` | `"mysql" \| "postgres"` | ✅ | | |
| `domains[].owner` | `string` | optional | | |
| `domains[].metrics[]` | `{name, definition, currency?}` | ✅ | | |
| `domains[].tables[]` | `{name, columns[]: {name, type, description?}}` | ✅ | | |

---

## 6. Ví dụ JSON — Q1 (3 bước)

> Giá trị `region_code`, số liệu, tên bảng/metric là **placeholder — chờ C chốt seed**.
> Tên cột theo schema minh họa của PRD:
> car_sales (MySQL) `sale_id, sale_date, region_code, sale_status, net_amount` ·
> ride_hailing (Postgres) `trip_id, completed_at, region_code, trip_status, fare_amount`.

**Bước 1 — request**

```http
POST /api/v1/query
X-Role: user
X-User: demo_all
Content-Type: application/json
```
```json
{
  "message": "Tháng 10/2026, theo từng region_code: số xe bán hợp lệ và số chuyến gọi xe hoàn tất?",
  "domain_filter": null
}
```

**Bước 2 — response `awaiting_approval` (màn 02b)**

```json
{
  "session_id": "6f1c2a9e-0000-4000-8000-000000000001",
  "status": "awaiting_approval",
  "plan": {
    "question_id": "Q1",
    "periods": ["2026-10"],
    "join_key": ["month", "region_code"],
    "summary": "Lấy số liệu tháng 10/2026 từ 2 mảng Ô tô và Gọi xe, rồi ghép theo tháng × khu vực.",
    "sub_queries": [
      {
        "domain": "car_sales",
        "source": "mysql",
        "metric": "valid_units_sold",
        "description": "Đếm số xe bán hợp lệ theo tháng × khu vực, tháng 10/2026"
      },
      {
        "domain": "ride_hailing",
        "source": "postgres",
        "metric": "completed_trips",
        "description": "Đếm số chuyến gọi xe hoàn tất theo tháng × khu vực, tháng 10/2026"
      }
    ]
  },
  "result": null,
  "error": null
}
```

**Bước 3 — approve → `done` (màn 03)**

```http
POST /api/v1/query/6f1c2a9e-0000-4000-8000-000000000001/decision
X-Role: user
X-User: demo_all
```
```json
{ "action": "approve" }
```
```json
{
  "session_id": "6f1c2a9e-0000-4000-8000-000000000001",
  "status": "done",
  "plan": { "...": "giống bước 2" },
  "result": {
    "rows": [
      {
        "month": "2026-10", "region_code": "R01",
        "values": {
          "car_sales":    { "metric": "valid_units_sold", "value": 120 },
          "ride_hailing": { "metric": "completed_trips",  "value": 45210 }
        }
      },
      {
        "month": "2026-10", "region_code": "R02",
        "values": {
          "car_sales":    { "metric": "valid_units_sold", "value": 87 },
          "ride_hailing": { "metric": "completed_trips",  "value": 30122 }
        }
      }
    ],
    "answer_text": "Tháng 10/2026: R01 bán 120 xe hợp lệ và có 45.210 chuyến hoàn tất; R02 bán 87 xe và có 30.122 chuyến.",
    "sources": [
      {
        "domain": "car_sales", "table": "car_sales.orders",
        "metric_definition": "Số sale_id có sale_status = 'valid'",
        "sql": "SELECT DATE_FORMAT(sale_date, '%Y-%m') AS month, region_code, COUNT(sale_id) AS valid_units_sold FROM orders WHERE sale_status = 'valid' AND sale_date >= '2026-10-01' AND sale_date < '2026-11-01' GROUP BY 1, 2"
      },
      {
        "domain": "ride_hailing", "table": "ride_hailing.trips",
        "metric_definition": "Số trip_id có trip_status = 'completed'",
        "sql": "SELECT to_char(completed_at, 'YYYY-MM') AS month, region_code, COUNT(trip_id) AS completed_trips FROM trips WHERE trip_status = 'completed' AND completed_at >= '2026-10-01' AND completed_at < '2026-11-01' GROUP BY 1, 2"
      }
    ]
  },
  "error": null
}
```

> Ví dụ tiền (Q2): `"values": { "car_sales": { "metric": "revenue", "value": 15400000000, "currency": "VND" }, "ride_hailing": { "metric": "revenue", "value": 2100000000, "currency": "VND" } }`
> (car_sales = `SUM(net_amount)`, ride_hailing = `SUM(fare_amount)`) — không có field tổng 2 domain:
> dù cùng `VND`, 2 số khác thuế / định nghĩa doanh thu (`net_amount` vs `fare_amount`) nên cộng lại vô nghĩa.

**Ví dụ Q3 (rút gọn: 1 region, 1 domain)** — `result`:

```json
{
  "rows": [
    { "month": "2026-09", "region_code": "R01",
      "values": { "car_sales": { "metric": "revenue", "value": 14200000000, "currency": "VND" } } },
    { "month": "2026-10", "region_code": "R01",
      "values": { "car_sales": { "metric": "revenue", "value": 15400000000, "currency": "VND" } } }
  ],
  "deltas": [
    { "region_code": "R01", "domain": "car_sales", "metric": "revenue",
      "from_month": "2026-09", "to_month": "2026-10",
      "from_value": 14200000000, "to_value": 15400000000,
      "diff": 1200000000, "currency": "VND" }
  ],
  "answer_text": "R01: doanh thu ô tô tăng 1,2 tỷ VND từ 09/2026 sang 10/2026.",
  "sources": [
    { "domain": "car_sales", "table": "car_sales.orders",
      "sql": "SELECT DATE_FORMAT(sale_date, '%Y-%m') AS month, region_code, SUM(net_amount) AS revenue ..." }
  ]
}
```

## 7. Ví dụ JSON — `forbidden`, `too_broad` và `rejected`

**`forbidden`** — `X-User: demo_car` hỏi Q1 → Planner check RBAC mức domain, chặn `ride_hailing` ngay ở **response của `POST /query`**
(trước HITL, không cần Approve; dừng cả plan, kể cả `car_sales`, chưa sinh SQL):

```json
{
  "session_id": "6f1c2a9e-0000-4000-8000-000000000002",
  "status": "forbidden",
  "plan": { "...": "plan Q1 như mục 6" },
  "result": null,
  "error": {
    "code": "forbidden",
    "message": "Bạn chưa được cấp quyền domain Gọi xe. Yêu cầu đã được ghi vào audit log — liên hệ Domain Owner.",
    "denied_domains": ["ride_hailing"]
  }
}
```

**`too_broad`** — user đã Approve, Validator chạy `EXPLAIN` thấy vượt ngưỡng → **response của `POST /decision`**
(dừng cả plan, không chạy query nào):

```json
{
  "session_id": "6f1c2a9e-0000-4000-8000-000000000004",
  "status": "too_broad",
  "plan": { "...": "plan vừa được approve" },
  "result": null,
  "error": {
    "code": "too_broad",
    "message": "Câu hỏi cần quét quá nhiều dữ liệu. Hãy thu hẹp khoảng thời gian hoặc khu vực.",
    "suggestions": ["Chỉ xem tháng 10/2026", "Chỉ xem 1 mảng (Ô tô hoặc Gọi xe)"]
  }
}
```

**`rejected`** — user bấm Reject ở 02b:

```json
{ "action": "reject", "feedback": "Sai tháng" }
```
```json
{
  "session_id": "6f1c2a9e-0000-4000-8000-000000000003",
  "status": "rejected",
  "plan": { "...": "plan vừa bị reject" },
  "result": null,
  "error": null
}
```

---

## 8. Câu hỏi mở cho B / D

| # | Câu hỏi | Hỏi ai | Đề xuất của A |
|---|---------|--------|---------------|
| 1 | `EXPLAIN` chạy ở bước nào — trước HITL hay sau Approve? Quyết định cả `est_cost` lẫn `too_broad` | B | ✅ **Chốt lại 17/11: `EXPLAIN` chạy SAU Approve** (cả Validator sau HITL; thay bản "trước HITL") → 02b chỉ có plan bằng lời, không `est_cost`; `too_broad` trả ở `POST /decision`. `forbidden` mức domain vẫn trả sớm ở `POST /query` nhờ Planner check RBAC (mục 1 #10) |
| 2 | D cần **polling** hay đợi response đồng bộ? (Approve → chạy 2 DB + aggregate có thể mất vài giây) | D | ✅ **Chốt mặc định 17/11:** đợi đồng bộ + spinner màn 02; SSE sau demo |
| 3 | Danh sách **metric chính thức** (tên field `metric`, đơn vị, `currency`) cho Q1–Q3 | B (+ C) | Tên trong file này (`valid_units_sold`, `completed_trips`, `revenue`) là tạm |
| 4 | **Hạn góp ý** | — | `17/11 22:00`. #1, #2 đã chốt; còn #3 |
