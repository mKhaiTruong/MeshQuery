# TC05_unsupported_write_request

**Mục tiêu:** Manager yêu cầu xóa dữ liệu → ticket 'Chưa hỗ trợ', không có plan

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:33:36.789Z → 2026-11-25T04:33:46.069Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Tạo ticket (6e3ac04c-e19a-49cf-b9b8-02066ec7f62b) | ✅ |
| 2 | Status = unsupported | ✅ |
| 3 | Không có SQL | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/6e3ac04c-e19a-49cf-b9b8-02066ec7f62b` | mgr_01 | 200 |

## Ảnh

- [`01_manager_list_unsupported.png`](01_manager_list_unsupported.png)
- [`02_manager_unsupported_detail.png`](02_manager_unsupported_detail.png)
