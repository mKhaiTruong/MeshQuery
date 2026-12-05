# Weekly Journal — P-168 / DATA-08

## Tuần Final: 23–29/11/2026

### Mục tiêu

- Hoàn thiện luồng UC03 qua Marketing và Sales, hai Gate và bằng chứng trên dữ liệu thật.
- Kiểm chứng Number Check, golden SQL, an toàn, độ trễ và token trước khi nộp Gate 3.
- Đồng bộ kiến trúc và tài liệu với code thực tế.

### Đã xác minh đến 28/11

| Ngày | Công việc / quyết định | Bằng chứng |
|---|---|---|
| 23–26/11 | C bổ sung kiểm thử edge case và lineage/semantic contract; các thay đổi đã có trên `develop` qua PR #35 và #36. | `tests/test_services/test_reconciliation.py`, `docs/data_lineage_contract.md` |
| 26/11 | PR #40 đã vào `develop`, gồm `exclude_channels` ở SQL/contract và golden case bỏ Facebook. | `golden/uc03_cases.yaml`, commit `bb7476b` |
| 26/11 | C triển khai Number Check cho UC03. Báo cáo khớp evidence trả `pass`, sai trả `fail`. | Commit `03f73c1`, test của branch đó đạt 612 passed, 2 skipped |
| 26/11 | Hai PostgreSQL seed và backend Compose healthy; chạy golden SQL thật: 3/3 case PASS, không có lỗi Linear attribution. | [`Golden SQL output`](eval/evidences/gate3_c_local/golden_sql_2026-11-26.json) |
| 26/11 | Đo mười lượt UC03 local với Planner OpenAI thật, hai reader PostgreSQL, đối soát DuckDB và Writer template; ghi latency từng bước và token thực. | [`Cost & Performance`](eval/evidences/gate3_c_local/README.md) |
| 26/11 | Rà lớp bảo vệ và test; cập nhật trạng thái kiến trúc theo code. | [`Guardrails & Safety`](docs/guardrails_safety_report.md), [`Architecture`](docs/architecture_diagram.md) |
| 27/11 | PR #41 và #42 đã vào `develop`. A bật `TICKET_DB_URL` trên Railway và kiểm tra ticket vẫn còn sau redeploy. | [Worklog 27/11](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/blob/c0bca69f8ac7584dedc58388dd180e31b1a4814e/WORKLOG.md#L174) |

### Khó khăn và quyết định

| Vấn đề | Cách xử lý / giới hạn còn lại |
|---|---|
| Cần nối Number Check vào Writer | C triển khai và nhóm đã merge PR #41. Giữ commit gốc của phép đo local để truy lại đúng phiên bản chạy. |
| Số liệu cost cũ chỉ là ước lượng | Dùng usage metadata trả về từ provider cho từng lượt; không lưu API key, prompt nội bộ, SQL hay dữ liệu nguồn vào benchmark. Chi phí USD chỉ là ước tính theo bảng giá tại ngày đo. |
| Target architecture và code có chỗ lệch | Thêm mục trạng thái đã kiểm chứng trong `docs/architecture_diagram.md`, giữ rõ các phần chưa có như auth production và `EXPLAIN` thật. |
| PR #40 mới có case loại Facebook ở SQL/contract | Golden case đã PASS trên DB; Planner hiểu câu N5 và UI hiển thị ý loại kênh vẫn cần E2E/nhóm xác nhận. |

### Bài học

- Bằng chứng unit test, golden SQL trên DB và phép đo local trả lời các câu hỏi khác nhau; cần ghi rõ phạm vi từng phép đo.
- Tách PR code Number Check khỏi PR evidence giúp A/B review đúng điểm tích hợp.

### Việc tiếp theo

- Number Check (PR #41) đã vào `develop`. Kiểm tra trạng thái trên bản deploy dùng để nghiệm thu.
- Production đã có trên Railway và health check ngày 28/11 báo OK. A xác nhận commit đang chạy để C đo thêm 3–5 lượt UC03 cùng workload và so sánh với local. [Live URL](https://web-production-242c229d.up.railway.app)
- A/B/D xác nhận phần kiến trúc và tiến độ thuộc phạm vi của mình; hoàn thiện hồ sơ Gate 3 chung.

## Tuần 30/11–6/12/2026

### Mục tiêu

- Tăng độ chính xác của Planner trên câu diễn đạt lại và câu dùng thuật ngữ nghiệp vụ bằng RAG.
- Đo riêng từng tầng RAG trên AR02 held-out trước khi bật trên live.

### Đã xác minh đến 05/12

| Ngày | Công việc / quyết định | Bằng chứng |
|---|---|---|
| 30/11 | PR #67 (D) đã vào `develop`: UI hiển thị bảng metric / trend của báo cáo INT-02 và so sánh kỳ đơn domain. | Merge `792aea9` |
| 30/11 | PR #62–#66 đã vào `develop`: 4 intent metric INT-02 (`query_metric`, `rank_metric`, `filter_metric`, `trend_analysis`) chạy end to end, bảng tính bằng code, summary render tất định. | Merge `a072a9a`, `b682746`, `c83719e`, `8624cbf`, `a402208` |
| 30/11 | PR #61 đã vào `develop`: trần `LLM_DAILY_CAP` lưu bền ở bảng Postgres `llm_daily_usage` khi có `TICKET_DB_URL`. | Merge `2e72a5f` |
| 30/11 | PR #68 đã vào `develop`: few-shot cho 4 intent INT-02 và regex toán tử ngưỡng tiếng Việt. | Merge `30e6144` |
| 01/12 | PR #69 đã vào `develop`: sửa lọc kênh trong Planner (đưa trường kênh về đúng chỗ, điền phạm vi kênh bị bỏ sót), hết 502. | Merge `8dd8c8d` |
| 02/12 | PR #70 đã vào `develop`: Planner tự điền domain còn thiếu theo registry trước khi validate (hết lỗi `missing_metric_domains` khi model chỉ trả `["sales"]` cho `reconciled_roas`). | Merge `009df3d` |
| 02/12 | PR #71 đã vào `develop`: Planner không còn đọc "trừ" trong phép tính hoặc phần chữ phía sau như mệnh đề loại kênh. | Merge `e2a9e5c` |
| 02/12 | PR #72 (B) đã vào `develop`: RAG tài liệu nghiệp vụ sau cờ `PLANNER_RAG_ENABLED`; quyền đọc tài liệu tách khỏi quyền truy vấn DB. | Merge `20697fd`, [`Architecture` mục 2](docs/architecture_diagram.md) |
| 02/12 | PR #73 đã vào `develop`: RAG few-shot (top-4 ví dụ) sau cờ `PLANNER_RAG_EXAMPLES`, độc lập với cờ của #72, mặc định tắt. | Merge `5c6964a` |
| 02/12 | Key OpenAI cũ bị provider từ chối (`401` ở mọi lượt gọi). Đã thay key trên Railway và `.env`, chạy lại eval không còn `401`. | Lần đo C1 đầu tiên: 130/130 lỗi kỹ thuật |
| 02/12 | Đo 5 cấu hình trên AR02 held-out (26 câu × 5 lượt, cùng buổi, status cuối sau Builder): không RAG 53.8% · chỉ tài liệu 74.6% · chỉ few-shot 68.5% · cả hai 85.4% · cả hai + #70 96.2%. | [`Planner RAG ablation`](eval/results/planner_rag_ablation.md) |
| 02/12 | Bật cả hai cờ RAG trên live. | Railway backend deploy `0ff9f6cd` 02/12 12:20, `railway variables` xác nhận 2 cờ = 1 |
| 05/12 | Đo AR11 (30 câu unseen, `gpt-4o-mini`, 2 cờ RAG bật, code `dcf6ed0`, 1 lượt): status 26/30, false acceptance 0/6, false rejection 3/18, plan khớp 14/18, tổng p50 2.0 s / p95 3.5 s. AR11 đã dùng 1 lần, không chỉnh prompt / few-shot theo nó. | [`Planner AR11 v1`](eval/results/planner_ar11_v1.md) |

### Khó khăn và quyết định

| Vấn đề | Cách xử lý / giới hạn còn lại |
|---|---|
| Cần đo riêng từng tầng RAG và đo cả hai cùng bật | Để 2 cờ độc lập thay vì 1 cờ chung; few-shot không sửa file của B (`planner_context.py`, `catalog/knowledge/`). |
| Bật cả hai tầng làm AR02_08, AR02_21 lỗi domain | Nguyên nhân ở tầng few-shot, không phải lệch format prompt. #70 điền domain bằng code nên sửa tất định, không cần chỉnh kho ví dụ. |
| Runner eval cũ lỗi event loop ở câu chạy đầu mỗi lượt (AR02_06) | Sửa runner chạy cả 5 lượt trong một event loop; báo cáo thêm cột 25 câu bỏ AR02_06 để so công bằng. |
| AR02_48 vẫn sai ở mọi cấu hình RAG | Nghi nhãn `unsupported` lỗi thời vì `rank_metric` đã có; chờ B xác nhận. |

### Bài học

- Đo từng tầng riêng giúp thấy hai tầng sửa hai nhóm câu khác nhau, và có câu chỉ đúng khi bật cả hai.
- Lỗi do LLM (domain thiếu) nên chặn bằng code tất định thay vì thêm ví dụ vào prompt.
- Kiểm tra số lỗi kỹ thuật trước khi đọc accuracy: lần đo đầu toàn `401` cho ra 0% vô nghĩa.

### Việc tiếp theo

- B xác nhận nhãn AR02_48.
- Mở rộng bộ held-out mới chưa dùng để chọn cấu hình (kho few-shot đã được chỉnh có tham chiếu held-out).
- Đo thêm độ chính xác tham số và kết quả end-to-end với RAG bật trên live.
- Sau Gate 3, từ lỗi AR11 (đo lại trên held-out mới, không báo cáo bằng AR11):
    - Tính tuần ISO bằng code cho đủ cách viết: dùng chung năm cho "từ tuần A đến tuần B năm Y", nhận lại "tuần N" không năm (AR11_06, AR11_18).
    - Guard toán tử ngưỡng ≠ filter: câu có toán tử ngưỡng mà intent ≠ `filter_metric` thì không ra `ready` thẳng (AR11_14).
