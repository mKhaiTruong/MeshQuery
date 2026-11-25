# TC03_gate1_reject

**Mục tiêu:** Analyst reject plan ở Gate 1 → Manager thấy lý do từ chối

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:33:07.611Z → 2026-11-25T04:33:14.981Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Toast 'Đã từ chối ticket' | ✅ |
| 2 | Manager thấy trạng thái bị từ chối | ✅ |
| 3 | Manager thấy đúng lý do | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| GET | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab` | ana_all | 200 |
| GET | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab/plan/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab` | mgr_01 | 200 |

## Ảnh

- [`01_reject_dialog.png`](01_reject_dialog.png)
- [`02_manager_rejected.png`](02_manager_rejected.png)
