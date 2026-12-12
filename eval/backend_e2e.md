# DATA-08 Backend E2E

## Baseline và đường chạy

Triển khai trên `feat/backend-e2e-evaluation` từ `9705e76`. Repo không có `AGENTS.md` ở thư mục gốc. Những merge gần nhất liên quan tới Planner xử lý kỳ viết bằng chữ, danh mục kênh, nhãn ROAS, ngân hàng RAG và lựa chọn biểu đồ. Nhánh này có AR11, ticket semantics, các kiểm tra Golden SQL, fixture seed và bộ test API. Bộ Gate 1 30 câu của nhánh trước không có trong checkout này.

| Bước | API | Vai trò và điều kiện |
|---|---|---|
| Tạo ticket | `POST /api/v1/tickets` | `mgr_01`, body `TicketCreate`. Planner chạy classify, RAG, kiểm tra metric và dựng plan. Kỳ vọng `awaiting_plan_approval`. |
| Đọc plan | `GET /api/v1/tickets/{id}/plan` | `ana_all`, có cả Marketing và Sales. So QueryPlan và bindings nghiệp vụ trước khi approve. |
| Gate 1 | `POST /api/v1/tickets/{id}/plan/decision` | Analyst gửi `PlanDecision` với revision hiện tại. Runtime thực thi qua executor và connector đọc dữ liệu. Kỳ vọng `awaiting_report_review` và `DraftReport`. |
| Data và đối soát | `DraftReport.evidence` | Bảng nguồn và kết quả đối soát, filter, rank hoặc trend được chấm theo fixture độc lập. |
| Report và grounding | Draft và Gate 2 | Ghi checks `grain` / `number` của production và chấm độc lập facts có cấu trúc cùng các claim số theo format đang hỗ trợ. UC03 gửi lại summary đã kiểm dưới dạng `edited_summary` để API chạy kiểm tra grounding lúc duyệt. |
| Gate 2 | `POST /api/v1/tickets/{id}/report/decision` | Analyst gửi `ReportDecision` với plan revision và report revision. Kỳ vọng `published`. |
| Đọc báo cáo | `GET /api/v1/tickets/{id}` | Manager đọc `PublishedReport`, kiểm tra facts, domain nguồn, summary, trạng thái và người duyệt. |

Adapter dùng FastAPI ASGI trong tiến trình với repository RAM riêng. Các dependency của route vẫn thực hiện kiểm tra role, domain và approval. Mock inject fixture classifier/verifier và tắt few-shot embedding cùng dashboard LLM để chạy offline. Live dùng cấu hình model và RAG của môi trường. POST, GET và cả hai approval đều chạy bằng production route. Adapter chỉ đọc analysis và bindings từ trace, phần còn lại lấy qua API hoặc quan sát connector.

## Dataset và oracle

`backend_e2e_v1.yaml` giữ 18 câu AR11 có nhãn plan và 12 biến thể cửa sổ thời gian có chỉ rõ case nguồn. Sáu nhóm `query_metric`, `compare_period`, `rank_metric`, `filter_metric`, `trend_analysis`, `UC03` mỗi nhóm 5 case. Báo cáo JSON mở rộng nhãn tham chiếu thành kỳ vọng của từng stage, gồm QueryPlan, raw rows, reconciliation, facts, grounding và lifecycle. Dataset là bộ kiểm backend nghiệp vụ, có dùng lại câu hỏi đã biết.

Fixture `data08-e2e-v1` bao phủ tháng 08–11/2026 và gồm zero spend, campaign Marketing không có Sales, campaign chỉ có Sales, đơn hủy, refund ngày 0/29/30, ngày chốt snapshot, attribution 50/50, tuần ISO và lọc kênh. Oracle Python tính trực tiếp trên từng giao dịch nguồn. Oracle không gọi Planner, builder, executor, reconciliation hoặc report renderer. Golden SQL viết riêng kiểm chứng số nguồn và điều kiện hoàn tiền trên PostgreSQL. SHA-256 khóa dataset, AR11 gốc, nội dung fixture, oracle và Golden SQL. Tất cả hash file chuẩn hóa CRLF thành LF.

PostgreSQL 16 chạy mặc định trong container Docker riêng, image `postgres:16-alpine` có sẵn. Hai database fixture được bootstrap bằng tài khoản khởi tạo và chạy query bằng reader chỉ có quyền SELECT, kết nối read-only, cổng loopback động. Runner dừng container do nó tạo sau phép thử. Chọn SQLite để chạy nhanh trên máy không có Docker. SQLite chạy SQL phát sinh qua shim cho date format, interval và array membership. Kết quả PostgreSQL mới xác nhận tương thích native với SQL production.

## Cách chạy

```powershell
python -m eval.run_backend_e2e --case-id E2E01 --output backend-e2e-one.json
python -m eval.run_backend_e2e --repeat 1 --output backend-e2e-30.json
python -m eval.run_backend_e2e --repeat 2 --output backend-e2e-60.json
python -m eval.run_backend_e2e --sql-engine sqlite --case-id E2E01 --output backend-e2e-sqlite.json
python -m eval.run_backend_e2e --mode live --repeat 1 --output backend-e2e-live.json
```

Live yêu cầu `PLANNER_LLM=openai` và `OPENAI_API_KEY`, có thể phát sinh chi phí. `--prices` nhận JSON ánh xạ model sang giá `input` và `output` theo USD/triệu token. Runner xuất JSON và bảng Markdown cùng tên, exit code 0 khi mọi case PASS, 1 nếu có FAIL, 2 nếu có ERROR hoặc tham số CLI không hợp lệ. Khi có lỗi upstream, downstream chưa chạy được ghi SKIPPED và nêu blocker. Fallback RAG được ghi riêng và không tự đổi verdict.

## Metrics

| Metric | Công thức và điều kiện |
|---|---|
| Intent / Status Accuracy | Intent đúng trên lượt đọc được QueryPlan. Ticket status đúng trên lượt thử POST. |
| Plan Exact / Field Accuracy | Plan đúng toàn bộ hoặc số nhóm trường đúng trên lượt có snapshot chuẩn hóa để đối chiếu. So status, revision, domains, metrics, operations, params, query windows, template và bindings; bỏ SQL text, summary và cost. |
| SQL Execution Success | Lượt tất cả query dự kiến chạy được trên lượt đã thực thi SQL. |
| Data Exact Match | Lượt khớp toàn bộ raw evidence với oracle trên lượt có evidence để chấm; căn thứ tự theo query, period, campaign. |
| Numeric / Row Accuracy | Giá trị tiền đúng hoặc dòng đúng trên các phần tử đã đối chiếu theo query, period và campaign. Chênh số tuyệt đối tối đa \(10^{-8}\). |
| Reconciliation Accuracy | Lượt khớp join, ROAS, cờ, ngưỡng hoặc comparison trên lượt đã kiểm đối soát. |
| Insight Accuracy | N/A khi API không cung cấp Business Insights. |
| Claim Accuracy / Unsupported Claim Rate | Tỷ lệ claim số khớp hoặc sai trong tập claim đã kiểm. Claim check dùng fact có cấu trúc, campaign hoặc total, kỳ, giá trị và ngưỡng ở các mẫu đang hỗ trợ. Đây là phép kiểm định dạng nghiệp vụ hiện tại, không phải bộ xác minh văn bản tự do. |
| Grounding Pass | Lượt qua kiểm tra evidence, claim độc lập và không có check production fail, trên lượt đã đến bước grounding. JSON giữ riêng production checks và chấm độc lập. |
| Report Completeness / Final Report Accuracy | Draft đủ fact và summary trên lượt kiểm draft. Báo cáo publish giữ đúng nội dung, nguồn và người duyệt trên lượt đọc report cuối. |
| E2E / Gate Completion | Lượt PASS hoặc qua gate tương ứng / tổng lượt yêu cầu. |
| Stage Success | PASS / lượt thực hiện stage, gồm cả FAIL và ERROR. SKIPPED tách riêng. |
| Consistency | Case có cùng trạng thái, verdict từng bước, plan, số liệu và facts chuẩn hóa giữa các lượt, trên case chạy lặp ít nhất hai lần. Lượt ERROR không tính nhất quán. |
| Infrastructure Error / RAG Fallback | Lượt ERROR hoặc có cảnh báo fallback theo từng tầng / tổng lượt. Mock không bật Few-shot RAG. |
| Latency / Token / Cost | P50 và P95 theo lượt và từng stage đã đo, thời gian SQL là tổng các query. Token theo callback của provider. Chi phí chỉ tính khi có usage và đủ đơn giá của các model quan sát được. |

## Findings

- Bốn case `E2E06`, `E2E18`, `E2E21`, `E2E30` có nhãn nghiệp vụ đầy đủ nhưng Planner hỏi lại kỳ trong câu dạng tuần. Các lượt đó dừng trước Gate 1. Báo cáo tổng hợp ghi riêng phân bố trạng thái khi tạo ticket.
- `E2E04` chạy đủ Marketing và Sales, khớp raw data và đối soát, nhưng draft so sánh hai domain chưa có `summary_text`. Runner dừng trước Gate 2 thay vì tự tạo lời diễn giải thay Analyst. Nhánh so sánh một domain hiện publish lời tóm tắt số query và số dòng nguồn. Bảng so sánh chi tiết chưa xuất hiện trong báo cáo một domain.
- `BusinessInsightService` và claim catalog tồn tại trong source. Ticket API hiện chưa gọi service này và schema report chưa trả danh sách insight để xác nhận, chỉnh hoặc loại bỏ. Insight Accuracy thiếu mẫu số. Phép đo hiện tại chấm các claim số trong report và các fact có cấu trúc.

## Kết quả xác minh

184 test pass, gồm PostgreSQL integration và đối chiếu Golden SQL. Chạy PostgreSQL mock 30 × 2 cho 50 PASS, 10 FAIL, 0 ERROR. SQL và raw data khớp 52/52 lượt thực thi. Reconciliation khớp 12/12 lượt đã chấm, claim số khớp 98/98, và cả 30 case nhất quán giữa hai vòng. Lượt này chạy Planner bằng fixture. Chưa có số đo live.
