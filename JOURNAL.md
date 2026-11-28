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
