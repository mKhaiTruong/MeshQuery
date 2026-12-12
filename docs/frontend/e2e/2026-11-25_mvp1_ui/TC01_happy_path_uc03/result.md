# TC01_happy_path_uc03

**Mục tiêu:** Manager tạo ticket UC03 → Gate 1 approve → Gate 2 approve → Manager xem báo cáo

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-25T04:32:46.565Z → 2026-11-25T04:33:00.837Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | POST /tickets trả ticket_id (68c4b91d-6c4f-4a65-b70f-54bb0d67dd72) | ✅ |
| 2 | Manager thấy trạng thái 'Chờ duyệt kế hoạch' | ✅ |
| 3 | A1 có 2 query q_mkt_1 + q_sales_1 | ✅ |
| 4 | Plan không có nhãn [MOCK PLANNER] (Planner LLM thật) | ✅ |
| 5 | A2 có campaign TikTok Awareness | ✅ |
| 6 | A2 có ô lời diễn giải | ✅ |
| 7 | Toast 'Đã gửi Manager' | ✅ |
| 8 | POST /report/decision → 200 | ✅ |
| 9 | report_revision chỉ gửi khi draft có revision (draft có revision: false, request có: false) | ✅ |
| 10 | Manager thấy báo cáo có TikTok Awareness | ✅ |
| 11 | Manager không thấy SQL | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi qua Chrome DevTools Protocol ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/68c4b91d-6c4f-4a65-b70f-54bb0d67dd72` | ana_all | 200 |
| GET | `/api/v1/tickets/68c4b91d-6c4f-4a65-b70f-54bb0d67dd72/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/68c4b91d-6c4f-4a65-b70f-54bb0d67dd72/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/68c4b91d-6c4f-4a65-b70f-54bb0d67dd72/report/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/68c4b91d-6c4f-4a65-b70f-54bb0d67dd72` | mgr_01 | 200 |

## Ảnh

- [`01_manager_ticket_created.png`](01_manager_ticket_created.png)
- [`02_analyst_gate1_plan.png`](02_analyst_gate1_plan.png)
- [`03_analyst_gate2_draft.png`](03_analyst_gate2_draft.png)
- [`04_manager_published_report.png`](04_manager_published_report.png)
