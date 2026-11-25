# TC04_conflict_409_and_edited_summary

**Mục tiêu:** Người khác vừa duyệt → 409 + banner Tải lại; Gate 2 sửa lời → Manager nhận lời đã sửa

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:33:14.983Z → 2026-11-25T04:33:36.781Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Tạo ticket UC03 (0ab52ed3-1594-4111-9dd2-6c247a0e908d) | ✅ |
| 2 | Analyst khác reject trước qua API (HTTP 200) | ✅ |
| 3 | UI hiện banner 'Kế hoạch đã có bản mới hoặc ticket đã được người khác xử lý' + nút Tải lại (409) | ✅ |
| 4 | Sau Tải lại: ticket chuyển sang chỉ đọc (đã bị xử lý) | ✅ |
| 5 | Tạo ticket UC03 thứ 2 (6677b812-0a5d-4477-8713-1471e0bb3bb9) | ✅ |
| 6 | Request Gate 2 có edited_summary đúng lời đã sửa | ✅ |
| 7 | POST /report/decision → 200 | ✅ |
| 8 | Manager nhận đúng lời diễn giải đã sửa | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d` | ana_all | 200 |
| GET | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d/plan` | ana_all | 200 |
| GET | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d/plan/decision` | ana_all | 409 |
| GET | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d` | ana_all | 200 |
| GET | `/api/v1/tickets/0ab52ed3-1594-4111-9dd2-6c247a0e908d/plan` | ana_all | 200 |
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/6677b812-0a5d-4477-8713-1471e0bb3bb9` | ana_all | 200 |
| GET | `/api/v1/tickets/6677b812-0a5d-4477-8713-1471e0bb3bb9/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/6677b812-0a5d-4477-8713-1471e0bb3bb9/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/6677b812-0a5d-4477-8713-1471e0bb3bb9/report/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/6677b812-0a5d-4477-8713-1471e0bb3bb9` | mgr_01 | 200 |

## Ảnh

- [`01_conflict_409_banner.png`](01_conflict_409_banner.png)
- [`02_after_reload_readonly.png`](02_after_reload_readonly.png)
- [`03_gate2_edited_summary.png`](03_gate2_edited_summary.png)
- [`04_manager_edited_summary.png`](04_manager_edited_summary.png)
