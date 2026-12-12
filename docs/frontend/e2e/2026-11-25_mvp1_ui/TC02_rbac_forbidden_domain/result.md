# TC02_rbac_forbidden_domain

**Mục tiêu:** Analyst chỉ có quyền Marketing mở ticket cần Marketing + Sales → bị chặn 403

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:33:00.847Z → 2026-11-25T04:33:07.608Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Tạo ticket UC03 (a2590801-e230-44e7-be01-6239288341ab) | ✅ |
| 2 | Thông báo nêu domain Sales bị chặn | ✅ |
| 3 | Không lộ query / SQL | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab` | ana_mkt | 200 |
| GET | `/api/v1/tickets/a2590801-e230-44e7-be01-6239288341ab/plan` | ana_mkt | 403 |

## Ảnh

- [`01_ana_mkt_forbidden.png`](01_ana_mkt_forbidden.png)
