# Scripts

Chạy từ thư mục gốc. Mỗi file ghi cách dùng ở đầu.

| Muốn | Chạy |
|---|---|
| Bật cả app với backend thật, không cần Docker | `python scripts/local_stack.py` |
| Xem app xử lý 1 câu hỏi qua từng bước | `python scripts/trace_question.py "<câu hỏi>" --live` |
| Làm lại 2 shop mẫu của trang `/try` | `python scripts/sample_shops.py` |
| Kiểm số của 2 database với đáp án | `python scripts/run_golden_sql.py` |
| Xem database có dữ liệu tháng nào | `python scripts/report_data_coverage.py` |
| Thêm dữ liệu mẫu tháng 8 đến 11 vào database cũ | `python scripts/seed_demo_months.py` |
| Kiểm tài khoản database chỉ đọc được, không ghi được | `python scripts/check_db_reader_permissions.py` |
| Thử gửi trùng câu hỏi vào app đang chạy | `python scripts/attack_idempotency.py` |
| Đo tốc độ phần lõi | `python scripts/benchmark_uc03_local.py` |
| Quét thư viện có lỗ hổng và secret bị lộ | `python scripts/run_security_scans.py` |

`local_stack.py` và `--live` gọi AI thật, khoảng $0.001 mỗi câu. `local_stack.py --llm-cache replay` thì $0, nhưng chỉ trả lời câu đã ghi.
