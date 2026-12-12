# TC08_gate1_revise_refused

**Mục tiêu:** Góp ý mơ hồ / ngoài phạm vi ở Gate 1 → 422, dialog giữ chữ + hiện lý do và chip, plan cũ giữ nguyên

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-26T03:13:22.816Z → 2026-11-26T03:13:31.050Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Góp ý mơ hồ → 422 needs_clarification kèm suggestions | ✅ |
| 2 | Dialog vẫn mở, banner 'Góp ý chưa đủ rõ', chữ đã gõ còn nguyên | ✅ |
| 3 | Bấm chip gợi ý → điền vào ô góp ý | ✅ |
| 4 | Góp ý ngoài phạm vi (xóa dữ liệu) → 422 unsupported | ✅ |
| 5 | Banner đổi sang 'Góp ý nằm ngoài phạm vi hỗ trợ' | ✅ |
| 6 | Sau 2 lần 422, plan vẫn revision 1, ticket vẫn chờ Gate 1 | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967` | ana_all | 200 |
| GET | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967/plan/decision` | ana_all | 422 |
| POST | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967/plan/decision` | ana_all | 422 |
| GET | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967` | ana_all | 200 |
| GET | `/api/v1/tickets/81136858-40e2-480b-8e9b-ab06a7e3a967/plan` | ana_all | 200 |

## Ảnh

- [`01_needs_clarification_in_dialog.png`](01_needs_clarification_in_dialog.png)
- [`02_unsupported_in_dialog.png`](02_unsupported_in_dialog.png)
- [`03_plan_unchanged_revision1.png`](03_plan_unchanged_revision1.png)
