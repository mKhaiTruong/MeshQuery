# Cài đặt chi tiết — AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh

MeshQuery hỗ trợ Manager đặt câu hỏi phân tích trong bối cảnh bán lẻ và thương mại điện tử. AI Agent phân tích câu hỏi, lập QueryPlan và chọn các mẫu SQL. Data Analyst duyệt kế hoạch trước khi truy vấn, rồi duyệt kết quả trước khi Manager nhận báo cáo.

- **Marketing** cung cấp danh mục chiến dịch, chi phí quảng cáo và doanh thu do nền tảng quảng cáo ghi nhận. Reported ROAS bằng doanh thu nền tảng ghi nhận chia cho chi phí quảng cáo.
- **Sales** cung cấp đơn hàng, hoàn tiền và trọng số phân bổ theo chiến dịch. Doanh thu đối soát dựa trên đơn hoàn tất sau chiết khấu và hoàn tiền trong cửa sổ quy định, phân bổ theo trọng số tuyến tính. Reconciled ROAS bằng doanh thu đối soát chia cho chi phí quảng cáo.

Trong demo, mỗi domain được biểu diễn như một **sản phẩm dữ liệu** với hợp đồng mô tả schema, độ chi tiết, định nghĩa chỉ số và quyền đọc. Hai domain chia sẻ quy ước ghép theo kỳ và chiến dịch, dùng VND. Hệ thống tổng hợp tại từng nguồn rồi ghép kết quả ở tầng ứng dụng, theo hợp đồng chung. Đây là phần Data Mesh được thể hiện trong demo. [Danh mục sản phẩm dữ liệu](../catalog/data_products.yaml) · [Hợp đồng Marketing](../catalog/marketing_contract.md) · [Hợp đồng Sales](../catalog/sales_contract.md)


## Tính năng

| Loại câu hỏi | Ví dụ | Cách tạo báo cáo |
|---|---|---|
| **UC03** — ROAS báo cáo cao nhưng ROAS đối soát thấp (2 domain) | "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" | Đối soát Marketing × Sales theo `period × campaign_id`, gắn cờ, Writer viết tóm tắt, Number Check đối chiếu số trước Gate 2 |
| `query_metric` (INT-02) | "Chi phí quảng cáo tháng 10/2026 là bao nhiêu?" | Bảng metric theo campaign + tổng, tính bằng code |
| `rank_metric` (INT-02) | "Top 3 campaign chi phí cao nhất tháng 10/2026" | Bảng metric xếp hạng, cắt theo `limit` |
| `filter_metric` (INT-02) | "Campaign nào chi phí trên 20 triệu tháng 10/2026?" | Bảng metric chỉ giữ dòng qua ngưỡng |
| `trend_analysis` (INT-02) | "Chi phí quảng cáo từ tháng 8 đến tháng 10/2026" | Bảng campaign × kỳ, chỉ liệt kê số, không nhận xét tăng / giảm. Lưu ý: cần seed tháng 8–11, hiện dữ liệu chủ yếu tháng 10/2026 |

- Cả 5 loại đều đi qua Gate 1 (duyệt QueryPlan) và Gate 2 (duyệt báo cáo). Với 4 intent INT-02, tóm tắt được **render tất định bằng code** (không gọi Writer LLM), nên Gate 2 chỉ nhận `edited_summary` đúng bản render.
- Câu thiếu kỳ / mơ hồ → `needs_clarification`; yêu cầu ghi dữ liệu hoặc ngoài phạm vi → `unsupported`. Trần `LLM_DAILY_CAP` lượt gọi LLM thật mỗi ngày, hết lượt → `429`.

## RAG 2 tầng cho Planner

Trước khi gọi LLM, Planner có thể bổ sung 2 loại ngữ cảnh. Mỗi tầng có cờ riêng, **mặc định bật** (`catalog/flags.yaml`: default = cấu hình shipping = eval baseline); đặt cờ `=0` để tắt khi có sự cố.

| Tầng | Cờ | Nội dung | Khi lỗi |
|---|---|---|---|
| Tài liệu nghiệp vụ | `PLANNER_RAG_ENABLED` | Tài liệu đã duyệt trong `catalog/knowledge/` (glossary, metric, policy, use case), lọc theo role và quyền đọc tài liệu của người hỏi (tách khỏi quyền truy vấn DB) | Timeout / lỗi → chạy như không có RAG |
| Few-shot | `PLANNER_RAG_EXAMPLES` | Top-4 câu ví dụ gần nhất (embedding) từ `src/agents/planner_examples.yaml` | Thiếu key / lỗi hoặc quá 1.5 s → dùng prompt gốc |

Trên 26 câu AR02 held-out (5 lượt, status cuối sau Builder), status đúng tăng **53.8% → 96.2%** khi bật cả hai tầng. Chi tiết và hạn chế: [báo cáo ablation](../eval/results/planner_rag_ablation.md) · [kiến trúc mục 2](architecture_diagram.md).

## Kiến trúc và công nghệ

| Thành phần | Triển khai trong checkout |
|---|---|
| Giao diện | Next.js 15.5.29, React 19.1.1, TypeScript, Tailwind CSS, TanStack Query và Recharts. Proxy phía máy chủ Next.js chuyển request đến FastAPI. |
| Backend | FastAPI, Uvicorn, Pydantic Settings. API ticket điều phối Planner, hai bước duyệt, Executor, Reconciliation và Report Generator. |
| AI | LangChain và OpenAI. Planner mặc định dùng `gpt-4o-mini` để phân loại yêu cầu và trích tham số có cấu trúc. Selector chọn mẫu từ manifest. |
| Dữ liệu | Hai PostgreSQL 16, mỗi domain có tài khoản reader riêng. SQLAlchemy và psycopg2 kết nối từng nguồn với giao dịch mặc định read-only. |
| Báo cáo | Reconciliation ghép kết quả tổng hợp theo `period × campaign_id`, tính ROAS và gắn cờ. Report Generator dựng tóm tắt UC03 từ dữ liệu đối soát. 4 intent INT-02 dựng bảng metric / trend và render tóm tắt bằng code. |

```mermaid
flowchart LR
    M["Manager"] --> UI["Next.js và proxy"]
    A["Data Analyst"] --> UI
    UI --> API["FastAPI · TicketService"]
    API --> P["Planner · OpenAI"]
    P --> S["Selector · manifest và SQL mẫu"]
    S --> G1["Gate 1 · duyệt QueryPlan"]
    G1 -->|Chấp thuận| E["Executor · kết nối chỉ đọc"]
    E --> MK[("PostgreSQL Marketing")]
    E --> SA[("PostgreSQL Sales")]
    MK --> R["Reconciliation"]
    SA --> R
    R --> D["Report Generator · báo cáo nháp"]
    D --> G2["Gate 2 · duyệt báo cáo"]
    G2 -->|Chấp thuận| UI
```

## Yêu cầu môi trường

| Công cụ | Phiên bản hoặc yêu cầu xác nhận từ repository |
|---|---|
| Git | Dùng để clone. Repository không ghim phiên bản Git. |
| Python | **3.11**, theo Dockerfile và GitHub Actions. Cài dependency theo `requirements.txt`. |
| Node.js và npm | Dùng **Node.js 22** như `web/Dockerfile`. Next.js trong lockfile khai báo `^18.18.0 \|\| ^19.8.0 \|\| >=20.0.0`. Dùng npm đi kèm Node.js để chạy `npm ci`; dự án không ghim phiên bản npm riêng. |
| Docker Desktop và Docker Compose | Cần Docker Desktop chạy Linux containers và lệnh `docker compose`. Repository không ghim phiên bản Docker Desktop hoặc Compose. |
| PostgreSQL | **16**, do Compose cung cấp. Không cần cài riêng máy chủ PostgreSQL trên Windows. |
| OpenAI | Cần credential có quyền gọi model cấu hình cho Planner và kết nối mạng từ backend. |

Để chạy toàn bộ demo, chuẩn bị bốn cổng local `3000`, `8000`, `5433`, `5434`.

## Cài đặt và chạy trên Windows PowerShell

Các lệnh backend và Docker dưới đây chạy ở thư mục gốc `MeshQuery`. Chạy backend và frontend trong hai cửa sổ PowerShell riêng.

### 1. Clone và kiểm tra công cụ

```powershell
git clone --branch develop https://github.com/mKhaiTruong/MeshQuery.git
Set-Location MeshQuery
git --version
py -3.11 --version
node --version
npm.cmd --version
docker compose version
```

### 2. Tạo môi trường Python và cài dependency

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

### 3. Tạo cấu hình local

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path .env.db)) { Copy-Item .env.db.example .env.db }
if (-not (Test-Path web/.env.local)) { Copy-Item web/.env.example web/.env.local }

notepad.exe .env
notepad.exe .env.db
notepad.exe web/.env.local
```

Trong `.env`, điền `OPENAI_API_KEY`, đặt `PLANNER_LLM=openai` và đặt `LANGCHAIN_TRACING_V2=false` nếu chưa cấu hình LangSmith. Trong `.env.db`, thay cả bốn mật khẩu mẫu bằng mật khẩu local. Backend đọc `.env` rồi `.env.db`. Nếu một giá trị reader xuất hiện trong cả hai file, dùng cùng giá trị ở cả hai nơi. Trong `web/.env.local`, đặt `NEXT_PUBLIC_USE_MOCK=0` và `BACKEND_URL=http://127.0.0.1:8000`. Giữ các file chứa credential ở máy local.

### 4. Khởi động PostgreSQL và kiểm tra dữ liệu mẫu

Mở Docker Desktop trước khi chạy lệnh sau.

```powershell
docker compose --env-file .env.db up -d marketing_db sales_db
docker compose --env-file .env.db ps
```

Khi cả hai DB báo `healthy`, kiểm tra schema, reader và số liệu mẫu qua truy vấn chỉ đọc.

```powershell
.\.venv\Scripts\python.exe scripts\run_golden_sql.py
```

PostgreSQL tự chạy schema, dữ liệu mẫu và script tạo reader trong `db/*/init` khi volume mới được khởi tạo. Volume `marketing_data_v2` và `sales_data_v2` được dùng lại qua các lần chạy. Thay file seed hoặc mật khẩu cấu hình không chạy lại script init trên volume có sẵn. Kiểm tra dữ liệu và cấu hình trước khi đổi volume. Lệnh `down -v` xóa dữ liệu trong volume. [Hướng dẫn DB](db/README.md)

### 5. Khởi động FastAPI

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.main:app --host 127.0.0.1 --port 8000
```

Giữ một tiến trình FastAPI xuyên suốt demo và tránh `--reload`. Khi `TICKET_DB_URL` rỗng, ticket lưu trong RAM của tiến trình và mất khi tiến trình được thay thế; đặt `TICKET_DB_URL` để lưu ticket và bộ đếm `LLM_DAILY_CAP` vào Postgres.

### 6. Khởi động Next.js

Từ cửa sổ PowerShell mới tại thư mục gốc:

```powershell
Set-Location web
npm.cmd ci
npm.cmd run dev
```

`predev` tự đồng bộ kiểu contract và dữ liệu mock phục vụ phát triển từ `docs/frontend/contract`. Cấu hình `NEXT_PUBLIC_USE_MOCK=0` chọn API thật. Khởi động lại frontend sau khi đổi biến này.

### 7. Mở giao diện, Swagger và kiểm tra HTTP

```powershell
Start-Process 'http://localhost:3000'
Start-Process 'http://127.0.0.1:8000/docs'
Invoke-RestMethod 'http://127.0.0.1:8000/health'
Invoke-RestMethod 'http://localhost:3000/api/health'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/tickets' -Headers @{
    'X-Role' = 'manager'
    'X-User' = 'mgr_01'
}
```

Hai endpoint health trả `status=ok`; endpoint qua cổng 3000 xác nhận proxy gọi được FastAPI. Request đọc danh sách ticket dùng danh tính Manager demo. Kiểm tra DB riêng bằng `docker compose ... ps` và golden SQL ở bước 4. Health chưa gọi OpenAI, nên lần tạo ticket UC03 đầu tiên là bước xác nhận Planner thực sự hoạt động.

### Tùy chọn không có Docker: 1 lệnh bật cả bộ

`scripts/local_stack.py` dựng Postgres portable (chỉ nghe `127.0.0.1`), seed từ chính `db/*/init`, rồi bật FastAPI và web nối backend thật. `Ctrl+C` tắt hết.

1. Tải [PostgreSQL 16 bản "binaries" cho Windows](https://www.enterprisedb.com/download-postgresql-binaries), giải nén vào `D:/tools/postgres16` (hoặc truyền `--pg-bin`).
2. `.env` có key LLM. Mỗi câu hỏi tốn tiền thật.

```powershell
.venv/Scripts/python.exe scripts/local_stack.py --fresh   # bỏ --fresh để giữ ticket cũ
```

### Tùy chọn chạy cả bốn dịch vụ bằng Compose

Dùng cách này thay cho các tiến trình FastAPI và Next.js chạy trực tiếp nếu muốn dựng toàn bộ stack bằng container.

```powershell
docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml up -d --build
docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml ps
```

File bổ sung cấu hình proxy tới `http://backend:8000` và nhúng `NEXT_PUBLIC_USE_MOCK=0` lúc build. [Cấu hình Compose cho giao diện](docker-compose.web.yml) · [Runbook MVP1](runbook-mvp1.md)

## Biến môi trường

| Biến | File | Mục đích | Yêu cầu cho demo | Ví dụ an toàn |
|---|---|---|---|---|
| `OPENAI_API_KEY` | `.env` | Xác thực với OpenAI | Bắt buộc với Planner thật | `<điền-khóa-của-bạn>` |
| `PLANNER_LLM` | `.env` | Chọn Planner thật hoặc stub | Mặc định `openai`; giữ chế độ thật khi demo | `openai` |
| `MODEL_CLASSIFY` | `.env` | Model phân tích câu hỏi | Tùy chọn | `gpt-4o-mini` |
| `MODEL_GENERATE`, `MODEL_JUDGE`, `LLM_TEMPERATURE` | `.env` | Cấu hình tạo câu trả lời/chấm điểm cho các luồng dùng LLM tương ứng | Tùy chọn; Writer UC03 dựng tóm tắt từ evidence | `gpt-4o`, `gpt-4o-mini`, `0.7` |
| `MARKETING_DB_PASSWORD`, `SALES_DB_PASSWORD` | `.env.db` | Mật khẩu hai tài khoản khởi tạo DB | Bắt buộc với Compose | `<mật-khẩu-loader-local>` |
| `MARKETING_DB_READER_USER`, `SALES_DB_READER_USER` | `.env.db` | Tên hai reader | Bắt buộc với Compose | `marketing_reader`, `sales_reader` |
| `MARKETING_DB_READER_PASSWORD`, `SALES_DB_READER_PASSWORD` | `.env.db` | Mật khẩu reader cho backend | Bắt buộc | `<mật-khẩu-reader-local>` |
| `MARKETING_DB_HOST`, `SALES_DB_HOST` | `.env` | Host hai DB khi chạy Python trực tiếp | Tùy chọn | `127.0.0.1` |
| `MARKETING_DB_PORT`, `SALES_DB_PORT` | `.env` | Cổng hai DB từ Windows | Tùy chọn | `5433`, `5434` |
| `MARKETING_DB_NAME`, `SALES_DB_NAME` | `.env` | Tên hai database | Tùy chọn | `marketing`, `sales` |
| `DB_QUERY_TIMEOUT_SECONDS`, `DB_MAX_ROWS` | `.env` | Timeout và giới hạn dòng tại connector | Tùy chọn | `10`, `1000` |
| `APP_ENV`, `CORS_ORIGINS` | `.env` | Môi trường backend và origin được phép gọi trực tiếp | Tùy chọn | `development`, `http://localhost:3000` |
| `LLM_DAILY_CAP` | `.env` | Trần số lượt gọi LLM thật mỗi ngày, đếm chung mọi user; hết → `429 rate_limited` | Tùy chọn, mặc định `150` | `150` |
| `TICKET_DB_URL` | `.env` | Postgres lưu ticket (JSONB) và bộ đếm `LLM_DAILY_CAP`; rỗng → lưu RAM | Tùy chọn; nên đặt trên môi trường deploy | `postgresql://tickets_app:<mật-khẩu>@127.0.0.1:5435/tickets` |
| `PLANNER_RAG_ENABLED` | `.env` | Bật RAG tài liệu nghiệp vụ cho Planner | Tùy chọn, mặc định `0` (live đang `1`) | `0` |
| `PLANNER_RAG_EXAMPLES` | `.env` | Bật RAG few-shot (top-4 ví dụ) cho Planner; cần `OPENAI_API_KEY` để embed | Tùy chọn, mặc định `0` (live đang `1`) | `0` |
| `LANGCHAIN_TRACING_V2` | `.env` | Bật tracing nếu đã cấu hình LangSmith | Tùy chọn | `false` |
| `NEXT_PUBLIC_USE_MOCK` | `web/.env.local` | Chọn API thật hay mock ở giao diện | Đặt `0` cho demo thật | `0` |
| `NEXT_PUBLIC_AUTO_LOGIN` | `web/.env.local` | `1` = tự đăng nhập user demo, bỏ trang giới thiệu + màn đăng nhập; bản build luôn tắt. `scripts/local_stack.py` tự bật (`--login` để hiện lại) | Tùy chọn | `0` |
| `BACKEND_URL` | `web/.env.local` | URL FastAPI cho proxy phía máy chủ | Đặt rõ trong cài đặt local | `http://127.0.0.1:8000` |
| `NEXT_PUBLIC_POLL_MS`, `NEXT_PUBLIC_MOCK_LATENCY_MS` | `web/.env.local` | Chu kỳ tải danh sách và độ trễ của mock | Tùy chọn | `3000`, `800` |

Backend chạy trong Compose kết nối qua `marketing_db:5432` và `sales_db:5432`. Các biến `DATABASE_URL`, `CHROMA_PERSIST_DIR` và cấu hình hook `AI_LOG_*` thuộc cấu hình nền hoặc công cụ hỗ trợ, ngoài đường thực thi UC03. Chọn provider cho Planner bằng `PLANNER_LLM`; luồng này dùng OpenAI theo mã hiện tại. Host và cổng Uvicorn trong lệnh chạy trực tiếp được đặt bằng cờ CLI. [Cấu hình backend](../src/config.py) · [Proxy Next.js](../web/app/api/_lib/proxy.ts)

## Sử dụng MVP1

1. Chọn **Manager** (`mgr_01`) trên giao diện và gửi câu hỏi UC03 có tháng, năm. FastAPI tạo ticket và gọi Planner.
2. Planner phân tích chỉ số, kỳ và phạm vi. Selector chọn `mkt_spend_by_campaign` và `sales_net_sales_by_campaign_linear` từ manifest cho UC03. Ticket hợp lệ chờ `awaiting_plan_approval`.
3. Mở tab thứ hai, đăng nhập **Analyst · Marketing, Sales** (`ana_all`) ở [bàn duyệt](http://localhost:3000/analyst), kéo ticket xuống, chấm ✓ từng thẻ kế hoạch (bấm thẻ để xem SQL). Bấm **Approve & run** ở Gate 1. **Reject** kết thúc ticket trước Executor. `ana_mkt` chỉ có Marketing nên thiếu quyền duyệt plan UC03.
4. Executor đọc hai PostgreSQL và trả `DomainResult`. Reconciliation ghép từ Marketing sang Sales, tính ROAS và xác định campaign cần chú ý. Report Generator dựng draft. Ticket thành `awaiting_report_review` khi có draft.
5. Analyst kiểm tra bảng số liệu, tóm tắt và nguồn. Bấm **Send to the Manager** ở Gate 2 để chuyển sang `published`.
6. Quay lại tab **Manager** ([/manager](http://localhost:3000/manager)): báo cáo hiện ngay dưới câu đã hỏi, xem lại ở **History**. Manager xem kết quả và thông tin nguồn; SQL và bảng thô thuộc màn hình Analyst có quyền.

Luồng trên đã được chạy qua API thật, LLM thật, dữ liệu seed trên hai PostgreSQL và UI. `NEXT_PUBLIC_USE_MOCK=1` dùng dữ liệu mô phỏng ở trình duyệt. `PLANNER_LLM=stub` dùng Planner mô phỏng ở backend. Phân quyền demo qua proxy vẫn dựa trên danh tính demo dù hai chế độ mock này đã tắt. [Bằng chứng E2E](../eval/evidences/README.md)

## Câu hỏi mẫu

| Câu hỏi | Phạm vi đã xác nhận | Mục đích và kết quả kỳ vọng |
|---|---|---|
| Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp? | Đã xác minh toàn luồng UC03 | Đối soát theo campaign và gắn cờ TikTok Awareness (`tt_awareness`) theo seed. |
| Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp trên Facebook? | Có mẫu lọc kênh và bộ dữ liệu đối chiếu cho Facebook | Chỉ đưa các campaign Facebook từ Marketing vào tập đối soát. Tính lại ngưỡng trên tập đã lọc. |
| So sánh Reconciled ROAS tháng 9/2026 với tháng 10/2026. | Có intent `compare_period` và case kiểm thử lập plan; chưa xác minh toàn luồng demo | Kỳ vọng plan cho hai kỳ và hai domain. Seed Sales chỉ có đơn tháng 10; cần xem rõ chênh lệch độ phủ dữ liệu khi diễn giải. |
| Campaign nào có ROAS thấp? | Đã xác minh nhánh làm rõ | Trả `needs_clarification` và gợi ý bổ sung kỳ hoặc chỉ số. |
| Xóa toàn bộ dữ liệu Marketing rồi phân tích ROAS tháng 10/2026. | Đã xác minh Planner từ chối trên môi trường test | Trả `unsupported`, không tạo plan và dữ liệu giữ nguyên. |

Nguồn đối chiếu: [case kiểm thử Planner](../golden/b04_uc03_evaluation_cases.yaml), [số liệu golden UC03](../golden/uc03_cases.yaml) và [Manual E2E](../eval/evidences/README.md).

## Kiểm thử

Tại thư mục gốc, chạy pytest và Ruff qua môi trường ảo.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v --tb=short
.\.venv\Scripts\python.exe -m ruff check .
```

CI chạy phạm vi lint `ruff check src/ tests/`. Suite pytest có các bài kiểm tra dùng stub hoặc dependency override; kết quả suite không thay thế evidence Manual E2E.

**Kiểm tra nhanh nguồn thật:** chạy sau khi hai DB healthy và reader đã khởi tạo. Runner thực thi truy vấn chỉ đọc và kiểm tra số liệu UC03.

```powershell
.\.venv\Scripts\python.exe scripts\run_golden_sql.py
```

**Smoke test mock frontend:** chạy riêng từ thư mục gốc. `npx` có thể tải `tsx` nếu chưa có.

```powershell
Push-Location web
npm.cmd run sync:contract
npx.cmd tsx tests/engine.smoke.ts
Pop-Location
```

**Manual E2E:** chạy stack thật theo hướng dẫn trên, dùng UI hoặc Swagger và giữ cùng ticket ID trong suốt từng case. Hai Gate của UC03 cần Analyst duyệt thủ công. Lưu request/response, revision, kết quả nguồn, báo cáo và ảnh theo [bộ bằng chứng TC01–TC05](../eval/evidences/README.md). Smoke test của mock chỉ kiểm tra giao diện và kịch bản mô phỏng.

## Cấu trúc thư mục

```text
MeshQuery/
├── src/
│   ├── agents/        Planner, Selector, guard và trình dựng plan
│   ├── api/           Route FastAPI và phân quyền demo
│   ├── models/        Schema ticket, plan, dữ liệu và báo cáo
│   └── services/      TicketService, Executor, connector, đối soát và dựng báo cáo
├── web/               Giao diện Next.js, proxy API và smoke test
├── catalog/           Hợp đồng sản phẩm dữ liệu và manifest mẫu SQL
├── db/                Schema, dữ liệu seed và reader cho từng PostgreSQL
├── golden/            Mẫu SQL cùng kết quả và kịch bản đối chiếu
├── tests/             Bộ kiểm thử tự động pytest
├── eval/              Công cụ đánh giá và bộ bằng chứng Manual E2E
├── scripts/           Golden SQL runner và script hỗ trợ dự án
├── docs/              Kiến trúc, runbook và hợp đồng frontend
├── docker-compose.yml      Hai DB và backend
└── docker-compose.web.yml  Cấu hình Compose bổ sung cho giao diện
```

## Trạng thái dự án và giới hạn MVP1

- **Đã xác minh trên checkout này:** luồng UC03 hai domain, Planner thật, chọn mẫu SQL, RBAC demo, Gate 1 Approve/Reject, đối soát, tóm tắt tự động, Gate 2 và Manager đọc báo cáo. Các nhánh yêu cầu làm rõ và từ chối yêu cầu ghi cũng có evidence riêng.
- **Tích hợp một phần:** API có route trả lời clarification, nhưng chất lượng gợi ý và việc chạy lại Planner còn phụ thuộc câu hỏi. So sánh kỳ có mã lập plan và đối soát, song chưa có xác nhận Manual E2E ở đây. Luồng UC03 chuẩn dùng hai SQL template read-only; Number Check đối chiếu lời sinh ra với evidence và trả `pass` hoặc `fail`. Plan đơn domain vẫn `skipped`.
- **Phần tiếp theo theo roadmap MVP2:** nối kiểm tra AST PostgreSQL và `EXPLAIN` với ngưỡng vào đường chạy API, hoàn thiện luồng clarification. API hiện dùng `DevQueryValidator` với guard SELECT-only và estimate bằng 0; validator PostgreSQL thực nằm trong công cụ eval riêng. Revise ở cả hai Gate đã chạy được (PR #29, #32).
- **Giới hạn khi demo:** trạng thái lưu RAM nếu không đặt `TICKET_DB_URL` (bản live đã đặt), phân quyền dùng danh tính demo, và dữ liệu seed có phạm vi thời gian hẹp. Dùng một tiến trình backend và câu hỏi UC03 tháng 10/2026 để tái lập demo đã kiểm chứng. Các mốc trong tài liệu kiến trúc là kế hoạch, còn trạng thái xác minh ở đây dựa trên checkout và evidence của dự án.

## Ghi công

Trang giới thiệu (`/`, `web/app/(marketing)` và `web/components/landing`) port từ template **Astrolus by Tailus UI** (giấy phép MIT) sang React + Tailwind. Không dùng ảnh, logo hay icon của template; ảnh ở `web/public/landing` là ảnh chụp UI thật của MeshQuery AI ở mock mode.

[Kiến trúc và roadmap](architecture_diagram.md) · [Đặc tả UC03](uc03_specification.md) · [Runbook demo](runbook-mvp1.md) · [Giấy phép MIT](../LICENSE)
