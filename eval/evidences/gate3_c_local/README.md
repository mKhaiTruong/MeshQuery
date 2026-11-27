# C — Golden SQL và Cost & Performance local (26/11/2026)

**Code được đo:** `develop` commit `bb7476b` (gồm PR #36 và #40). Docker Compose dựng backend, Marketing PostgreSQL và Sales PostgreSQL; cả ba container healthy. `.env` dùng `PLANNER_LLM=openai` (mặc định) và key thật cục bộ; key và mật khẩu DB không nằm trong các file evidence.

## Golden SQL trên hai PostgreSQL có seed

Lệnh: `.\.venv\Scripts\python.exe scripts\run_golden_sql.py --json`

| Case | Kết quả |
|---|---|
| `UC03_OCT_2026` | PASS |
| `UC03_OCT_2026_FACEBOOK` | PASS |
| `UC03_OCT_2026_EXCLUDE_FACEBOOK` | PASS |

Kiểm tra Linear attribution: **0 vấn đề**. [Output JSON đầy đủ](golden_sql_2026-11-26.json) có kết quả từng domain, bảng join, Sales không khớp và thời gian query. Reader chạy SELECT trên DB thật; không dùng fixture in-memory cho phép kiểm này.

## Benchmark local: 10 lượt UC03

Lệnh: `.\.venv\Scripts\python.exe scripts\benchmark_uc03_local.py --tickets 10 --output eval\evidences\gate3_c_local\benchmark_2026-11-26.json`

Workload lặp **cùng câu hỏi UC03 tháng 10/2026** mười lần để so sánh độ trễ ổn định; mỗi lượt gọi Planner OpenAI thật, chạy SQL trên hai Postgres, đối soát bằng DuckDB và dựng báo cáo theo Writer template. Kết quả **10/10 PASS**, 4 dòng đối soát và 1 campaign có cờ mỗi lượt. [Số đo từng lượt và token từng lượt](benchmark_2026-11-26.json).

| Bước | Trung vị local |
|---|---:|
| Planner (LLM + chọn/bind SQL mẫu) | 1.529 s |
| Query hai domain | 9.864 ms |
| Reconcile | 54.321 ms |
| Report template | 0.707 ms |
| **Tổng core pipeline** | **1.599 s** |

Provider trả usage metadata cho model `gpt-4o-mini-2024-07-18`: **15.330 input + 690 output = 16.020 token** cho 10 lượt, trung bình 1.602 token/lượt. Token chỉ phát sinh ở Planner; query, reconcile và Writer template không gọi LLM trong phép đo này. Theo [bảng giá công bố cho GPT-4o mini](https://developers.openai.com/api/docs/models/gpt-4o-mini) ($0.15/1M input, $0.60/1M output), **ước tính tối đa $0.002714** cho 10 lượt nếu toàn bộ input tính giá thường. Đây là ước tính từ usage metadata, không phải hóa đơn; cache/điều chỉnh giá có thể làm số thực khác.

**Phạm vi:** Script đo trực tiếp các thành phần production trong Python local; không đo HTTP, UI, lưu ticket, thời gian Analyst chờ và bấm hai Gate, hoặc tốc độ production. Lượt thử một lần trước benchmark nằm trong [`benchmark_trial.json`](benchmark_trial.json), không tính vào mẫu 10. Lượt đầu trong mẫu có khởi tạo connection pool nên chậm hơn; trung vị giúp giảm ảnh hưởng khởi động. Các số đo không tự chứng minh SLA/độ ổn định production.

## Đo trên production

Production đã chạy trên Railway. Health check ngày 28/11 trả `status=ok` và `env=production`. Hồ sơ này đang lưu kết quả local. [Live URL](https://web-production-242c229d.up.railway.app) · [Health check](https://web-production-242c229d.up.railway.app/api/health)

Sau khi A xác nhận commit đang chạy, C đo thêm **3–5 lượt cùng câu hỏi UC03**. Ghi commit, model, thời gian xử lý từng bước và token thực nếu log hoặc trace có usage metadata từ provider. Báo riêng thời gian HTTP, UI và thao tác hai Gate để so sánh trung vị với local trên cùng phạm vi đo.
