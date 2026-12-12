# TC07_gate1_revise_success

**Mục tiêu:** Analyst revise plan ở Gate 1 bằng góp ý cụ thể → plan revision 2 đúng góp ý → approve revision mới → có bản nháp

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-26T03:13:13.624Z → 2026-11-26T03:13:22.812Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Manager tạo ticket UC03 → 200 awaiting_plan_approval | ✅ |
| 2 | Gate 1 hiện plan revision 1, kênh Tất cả | ✅ |
| 3 | POST revise → 200, plan revision 2, ticket về awaiting_plan_approval | ✅ |
| 4 | Plan mới áp dụng góp ý: params.channels = [tiktok] | ✅ |
| 5 | Toast 'Đã tạo revision 2' | ✅ |
| 6 | Dialog đóng, màn Gate 1 hiện Revision 2 + Kênh tiktok | ✅ |
| 7 | Approve gửi revision 2 (không phải revision cũ) | ✅ |
| 8 | Approve → 200 awaiting_report_review, bản nháp chỉ có campaign TikTok | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/b429edde-2472-448d-a535-6da6e669e1ec` | ana_all | 200 |
| GET | `/api/v1/tickets/b429edde-2472-448d-a535-6da6e669e1ec/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/b429edde-2472-448d-a535-6da6e669e1ec/plan/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/b429edde-2472-448d-a535-6da6e669e1ec/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/b429edde-2472-448d-a535-6da6e669e1ec/plan/decision` | ana_all | 200 |

## Ảnh

- [`01_gate1_plan_revision1.png`](01_gate1_plan_revision1.png)
- [`02_revise_dialog.png`](02_revise_dialog.png)
- [`03_gate1_plan_revision2.png`](03_gate1_plan_revision2.png)
- [`04_gate2_draft_from_revision2.png`](04_gate2_draft_from_revision2.png)
