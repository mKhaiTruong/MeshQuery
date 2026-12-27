# DATA-08 Backend E2E

## Baseline và đường chạy

Đánh giá bản `feat/backend-e2e-evaluation@192e1e6`, sau khi merge develop với #146 Business Insights và #157 Gate 2 report experience. Không tìm thấy `AGENTS.md` ở thư mục gốc hoặc các thư mục tổ tiên của workspace. Bộ E2E, AR11, PostgreSQL fixture, Golden SQL và các test claim/Gate 2 đã có sẵn. Adapter sau merge còn thân hàm callback E2E nhưng mất tham số và lệnh gọi callback. Việc khôi phục callback duy trì cả lối chạy riêng cho Held-out Gate 1.

| Bước | API | Vai trò và điều kiện |
|---|---|---|
| Tạo ticket | `POST /api/v1/tickets` | `mgr_01`, body `TicketCreate`. Planner chạy classify, RAG, kiểm tra metric và dựng plan. Kỳ vọng `awaiting_plan_approval`. |
| Đọc plan | `GET /api/v1/tickets/{id}/plan` | `ana_all`, có cả Marketing và Sales. So QueryPlan và bindings nghiệp vụ trước khi approve. |
| Gate 1 | `POST /api/v1/tickets/{id}/plan/decision` | Analyst gửi `PlanDecision` với revision hiện tại. Runtime thực thi qua executor và connector đọc dữ liệu. Kỳ vọng `awaiting_report_review` và `DraftReport`. |
| Data và đối soát | `DraftReport.evidence` | Bảng nguồn và kết quả đối soát, filter, rank hoặc trend được chấm theo fixture độc lập. |
| Insight | `GET /api/v1/tickets/{id}/report/insights/evidence` và `POST /api/v1/tickets/{id}/report/decision` | Draft được tạo ở Gate 1 rồi mới gắn Insight. Analyst kiểm tra claim của snapshot và dùng `action=revise` với `insight_review` để verify, edit, remove hoặc regenerate. Verify giữ revision; các thay đổi nội dung tăng revision và vô hiệu hóa xác minh cũ. |
| Report và grounding | Draft và Gate 2 | Ghi checks `grain` / `number` của production và chấm độc lập facts có cấu trúc cùng các claim số theo format đang hỗ trợ. UC03 gửi lại summary đã kiểm dưới dạng `edited_summary` để API chạy kiểm tra grounding lúc duyệt. |
| Gate 2 | `POST /api/v1/tickets/{id}/report/decision` | Analyst gửi `ReportDecision` với plan revision và report revision. Kỳ vọng `published`. |
| Đọc báo cáo | `GET /api/v1/tickets/{id}` | Manager đọc `PublishedReport`, kiểm tra facts, domain nguồn, summary, trạng thái và người duyệt. |

Adapter dùng FastAPI ASGI trong tiến trình với repository RAM riêng. Các dependency của route vẫn thực hiện kiểm tra role, domain và approval. Mock inject fixture classifier/verifier và phản hồi LLM Insight, tắt few-shot embedding cùng dashboard LLM để chạy offline. Insight generation, grounding của production, lưu revision và publish vẫn chạy qua route thật. Live dùng model và RAG của môi trường. Runner bật cờ Business Insights trong dependency riêng của phiên đánh giá. Adapter đọc analysis và bindings từ trace, phần còn lại lấy qua API hoặc quan sát connector.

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
python -m eval.run_backend_e2e --insight-lifecycle edit-remove --output insight-edit-remove.json
python -m eval.run_backend_e2e --insight-lifecycle regenerate --output insight-regenerate.json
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
| Insight Accuracy | Lượt mà các Insight được oracle xác nhận và API trả receipt hợp lệ / lượt đến bước Insight có thể chấm. Ca oracle xác định không có đủ bằng chứng cho claim so sánh được ghi SKIPPED. |
| Insight Item Accuracy | Item được kiểm chứng độc lập / item có kết quả deterministic. Item cần người đánh giá xuất hiện riêng trong `insight_item_verdicts`, chưa được đưa vào report publish tự động. |
| Claim Accuracy / Unsupported Claim Rate | Tỷ lệ claim số khớp hoặc sai trong tập claim đã kiểm. Claim check dùng fact có cấu trúc, campaign hoặc total, kỳ, giá trị và ngưỡng ở các mẫu đang hỗ trợ. Đây là phép kiểm định dạng nghiệp vụ hiện tại, không phải bộ xác minh văn bản tự do. |
| Grounding Pass | Lượt qua kiểm tra evidence, claim độc lập và không có check production fail, trên lượt đã đến bước grounding. JSON giữ riêng production checks và chấm độc lập. |
| Report Completeness / Final Report Accuracy | Draft đủ fact và summary trên lượt kiểm draft. Báo cáo publish giữ đúng nội dung, nguồn và người duyệt trên lượt đọc report cuối. |
| E2E / Gate Completion | Lượt PASS hoặc qua gate tương ứng / tổng lượt yêu cầu. |
| Stage Success | PASS / lượt thực hiện stage, gồm cả FAIL và ERROR. SKIPPED tách riêng. |
| Consistency | Case có cùng trạng thái, verdict từng bước, plan, số liệu và facts chuẩn hóa giữa các lượt, trên case chạy lặp ít nhất hai lần. Lượt ERROR không tính nhất quán. |
| Infrastructure Error / RAG Fallback | Lượt ERROR hoặc có cảnh báo fallback theo từng tầng / tổng lượt. Mock không bật Few-shot RAG. |
| Latency / Token / Cost | P50 và P95 theo lượt và từng stage đã đo, thời gian SQL là tổng các query. Token theo callback của provider. Chi phí chỉ tính khi có usage và đủ đơn giá của các model quan sát được. |

## Findings

> **2026-12-27: 30/30 PASS (mock, SQLite).** Hai mục đầu dưới đây đã sửa: câu nhắc lại 1 kỳ không kèm năm không còn bị hỏi lại, và báo cáo so sánh nay liệt kê từng chiến dịch qua 2 kỳ (bộ chấm so từng số). Đáp án có thêm `total`, `group`, `adjustment` theo hợp đồng báo cáo mới nên SHA-256 của oracle đã đổi. pytest chạy cả 30 câu.

- Bốn case `E2E06`, `E2E18`, `E2E21`, `E2E30` có nhãn nghiệp vụ đầy đủ nhưng Planner hỏi lại kỳ trong câu dạng tuần. Các lượt đó dừng trước Gate 1. Báo cáo tổng hợp ghi riêng phân bố trạng thái khi tạo ticket.
- `E2E04` chạy đủ Marketing và Sales, khớp raw data và đối soát, nhưng draft so sánh hai domain chưa có `summary_text`. Runner dừng trước Gate 2 thay vì tự tạo lời diễn giải thay Analyst. Nhánh so sánh một domain hiện publish lời tóm tắt số query và số dòng nguồn. Bảng so sánh chi tiết chưa xuất hiện trong báo cáo một domain.
- `E2E08` và `E2E24` chỉ có một campaign quan sát được. Oracle xác định thiếu đối tượng để lập claim chênh lệch hoặc tỷ trọng so sánh. Insight là SKIPPED và báo cáo nghiệp vụ vẫn đi qua Gate 2.

## Rubric Insight

Oracle tạo kỳ vọng từng case từ raw facts, metric table, trend, comparison và UC03. Scorer ánh xạ claim refs từ API vào các toán hạng của oracle theo loại fact, campaign, metric, kỳ và đơn vị, rồi tính lại số, dấu, ngưỡng, thứ tự, tỷ trọng hoặc đỉnh/đáy. Không lấy verdict của production làm đáp án. Text có cấu trúc được chấm theo trường ngữ nghĩa đã chuẩn hóa; scorer cũng hiểu mẫu tiếng Việt về tỷ trọng. Nhận định nhân quả rõ ràng bị đánh dấu unsupported. Văn xuôi ngoài phạm vi parser được giữ nguyên trong JSON và đánh dấu `human_review_required`. Không dùng LLM judge.

Khi review thủ công, kiểm tra từng mệnh đề của `text` và `next_analysis` theo các claim được tham chiếu. Đối chiếu trị số, mẫu số, kỳ, campaign, chiều hướng, ngưỡng và phạm vi lọc. Phân biệt zero, thiếu quan sát và mẫu số 0. Đánh dấu lỗi nghiêm trọng nếu claim đổi phạm vi, nói sai kết quả hoặc gán nguyên nhân. Ghi riêng độ liên quan, phát hiện quan trọng bị bỏ sót và tính hữu ích của bước kiểm tra đề xuất. Những nhận xét này không đi vào điểm deterministic. Runner dừng trước publish nếu còn Insight chưa kiểm chứng.

Hai scenario lifecycle riêng xác minh bản đầu, tạo revision mới, kiểm tra API từ chối revision cũ và receipt cũ, verify lại rồi đọc bản publish bằng vai trò Manager. Scenario edit/remove kiểm tra nội dung sửa xuất hiện và mục bị loại không quay lại. Scenario regenerate kiểm tra nội dung mới dựa trên cùng snapshot và danh sách ID mới. Hai scenario nằm ngoài mẫu số 30 case.

## Kết quả xác minh

PostgreSQL mock 30 × 2 cho 50 PASS, 10 FAIL, 0 ERROR. SQL và raw data khớp 52/52 lượt thực thi. Insight được kiểm và verify đúng ở 48/48 lượt áp dụng, gồm 92 item. Claim số của báo cáo khớp 98/98. Bộ kiểm thử dùng fixture phản hồi model. Chưa đo chất lượng văn xuôi, độ hữu ích hoặc độ phủ phát hiện của LLM live.
