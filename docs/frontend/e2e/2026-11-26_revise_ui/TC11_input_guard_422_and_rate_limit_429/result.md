# TC11_input_guard_422_and_rate_limit_429

**Mục tiêu:** Câu hỏi / lý do chứa ký tự ẩn → 422 hiện câu tiếng Việt nêu mã U+200B; hết lượt gọi AI trong ngày → 429 hiện banner, giữ chữ đã gõ, dữ liệu không đổi

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-26T03:13:58.410Z → 2026-11-26T03:14:14.163Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Câu hỏi chứa zero-width (U+200B) → 422 {detail}, không tạo ticket | ✅ |
| 2 | Banner 'Câu hỏi chưa hợp lệ' hiện câu tiếng Việt có mã U+200B (không còn 'Đã có lỗi hệ thống') | ✅ |
| 3 | Câu hỏi đã gõ vẫn còn trong ô | ✅ |
| 4 | Lý do reject chứa U+200B → 422 | ✅ |
| 5 | Dialog Reject vẫn mở, banner 'Lý do chưa hợp lệ' nêu U+200B, chữ còn nguyên | ✅ |
| 6 | Ticket chưa bị từ chối (vẫn awaiting_plan_approval) | ✅ |
| 7 | Backend cap=1: ticket đầu tiên dùng lượt duy nhất → 200 | ✅ |
| 8 | Gate 1 revise khi hết lượt → 429 rate_limited | ✅ |
| 9 | Dialog Revise giữ mở, banner 'Đã hết lượt gọi AI hôm nay' + câu của backend, chữ còn nguyên | ✅ |
| 10 | Hết lượt vẫn Approve được (không gọi LLM): plan vẫn revision 1 → 200 awaiting_report_review | ✅ |
| 11 | Gate 2 revise khi hết lượt → 429, banner trong dialog | ✅ |
| 12 | Manager tạo ticket thứ 2 → 429 | ✅ |
| 13 | Banner dưới form: hết lượt + 'Ticket chưa được tạo', câu hỏi còn nguyên | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 422 |
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/92dc8400-0d17-47b4-ae2e-066fb16d4105` | ana_all | 200 |
| GET | `/api/v1/tickets/92dc8400-0d17-47b4-ae2e-066fb16d4105/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/92dc8400-0d17-47b4-ae2e-066fb16d4105/plan/decision` | ana_all | 422 |
| GET | `/api/v1/tickets/92dc8400-0d17-47b4-ae2e-066fb16d4105` | ana_all | 200 |
| GET | `/api/v1/tickets/92dc8400-0d17-47b4-ae2e-066fb16d4105/plan` | ana_all | 200 |
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/6f60e936-761d-4455-97ed-be160b5d0e7b` | ana_all | 200 |
| GET | `/api/v1/tickets/6f60e936-761d-4455-97ed-be160b5d0e7b/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/6f60e936-761d-4455-97ed-be160b5d0e7b/plan/decision` | ana_all | 429 |
| POST | `/api/v1/tickets/6f60e936-761d-4455-97ed-be160b5d0e7b/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/6f60e936-761d-4455-97ed-be160b5d0e7b/report/decision` | ana_all | 429 |
| POST | `/api/v1/tickets` | mgr_01 | 429 |

## Ảnh

- [`01_manager_question_hidden_char_422.png`](01_manager_question_hidden_char_422.png)
- [`02_reject_hidden_char_422_in_dialog.png`](02_reject_hidden_char_422_in_dialog.png)
- [`03_gate1_revise_429_in_dialog.png`](03_gate1_revise_429_in_dialog.png)
- [`04_gate2_revise_429_in_dialog.png`](04_gate2_revise_429_in_dialog.png)
- [`05_manager_create_ticket_429.png`](05_manager_create_ticket_429.png)
