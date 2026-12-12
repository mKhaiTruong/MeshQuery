# Issue #76 — kiểm chứng seed và coverage trên local

Ngày chạy: **03/12/2026**, branch `feat/data-seed-coverage`, base `8228bd6`.
Dữ liệu tổng hợp xác định, hai PostgreSQL local; không gọi LLM/API trả phí.

| Kiểm tra | Kết quả |
|---|---|
| Golden SQL tháng 10 gốc | 3/3 PASS trước và sau nạp thêm |
| Golden SQL mở rộng | 6/6 PASS, gồm snapshot refund và bỏ Facebook |
| Linear attribution | Không có đơn sai tổng trọng số hoặc chia không đều |
| Integration PostgreSQL + coverage unit | 12 passed: 9 ca DB thật + 3 ca empty/gap/year-boundary |
| Toàn bộ suite, `P168_SEED_INTEGRATION=1` | 1090 passed, 6 skipped |
| Nạp lại extension vào DB đã có, hai lần | Không đổi số dòng của cả 5 bảng |
| Schema + seed gốc + extension, trên hai DB tạm mới | Khớp DB hiện có; chạy extension lần hai không lỗi |
| DB tạm kiểm chứng | Đã xóa sau kiểm tra |
| Ruff trên 4 file Python mới | PASS |

Artifacts:

- [golden_sql_2026-12-03.json](golden_sql_2026-12-03.json): kết quả query,
  join và unmatched rows của cả 9 case, cùng query IDs và timing.
- [coverage_2026-12-03.json](coverage_2026-12-03.json): vùng dữ liệu theo
  tháng của từng nguồn; ngày Sales dựa trên completed orders có attribution.
- [load_validation_2026-12-03.json](load_validation_2026-12-03.json): số dòng
  trước/sau nạp lại và đối chiếu DB mới.

Ruff toàn repo còn **9 lỗi có sẵn** ở `scripts/log_*.py`, `scripts/submit_log.py`
và `eval/evidences/TC01_happy_path/verify_sources.py`, ngoài phạm vi thay đổi.
Các file Python mới đã qua Ruff; không sửa các lỗi cũ ngoài phạm vi.

Xem [hướng dẫn và đáp án tính tay](../../../docs/data_seed_coverage.md) để tái lập,
hiểu snapshot 05/12 và phần A/D cần làm tiếp. Coverage không xác nhận dữ liệu
đã nạp đầy đủ; không có kết quả production trong hồ sơ này.
