# TC10_gate2_revise_requires_replan

**Mục tiêu:** Gate 2 góp ý đòi đổi dữ liệu → server tự revise plan → ticket quay về Gate 1 với plan revision 2

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-26T03:13:48.727Z → 2026-11-26T03:13:56.657Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | 200, ticket về awaiting_plan_approval, plan revision 2, bỏ draft | ✅ |
| 2 | Plan mới: params.channels = [facebook] | ✅ |
| 3 | Toast 'ticket quay lại Gate 1' | ✅ |
| 4 | Màn chuyển sang Gate 1: Revision 2, Kênh facebook | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/9e5acd28-d79a-4ef4-b8d8-fc1fc9c26802` | ana_all | 200 |
| GET | `/api/v1/tickets/9e5acd28-d79a-4ef4-b8d8-fc1fc9c26802/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/9e5acd28-d79a-4ef4-b8d8-fc1fc9c26802/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/9e5acd28-d79a-4ef4-b8d8-fc1fc9c26802/report/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/9e5acd28-d79a-4ef4-b8d8-fc1fc9c26802/plan` | ana_all | 200 |

## Ảnh

- [`01_gate2_revise_data_change.png`](01_gate2_revise_data_change.png)
- [`02_back_to_gate1_revision2.png`](02_back_to_gate1_revision2.png)
