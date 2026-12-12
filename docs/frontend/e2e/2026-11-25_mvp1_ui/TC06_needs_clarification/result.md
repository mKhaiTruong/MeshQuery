# TC06_needs_clarification

**Mục tiêu:** Câu hỏi thiếu kỳ → 'Cần bạn trả lời' + lựa chọn cho Manager

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:33:46.070Z → 2026-11-25T04:33:55.679Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Tạo ticket (57d53254-66a8-42bd-af84-487eec6ff527) | ✅ |
| 2 | Status = needs_clarification | ✅ |
| 3 | Có 1 gợi ý | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/57d53254-66a8-42bd-af84-487eec6ff527` | mgr_01 | 200 |

## Ảnh

- [`01_manager_list_clarify.png`](01_manager_list_clarify.png)
- [`02_manager_clarify_detail.png`](02_manager_clarify_detail.png)
