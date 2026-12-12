# TC09_gate2_revise_represent

**Mục tiêu:** Gate 2 revise trình bày lại (dạng bảng) → góp ý mơ hồ 422 + 3 chip → bấm chip → approve bản nháp mới nhất → Manager nhận báo cáo

**Kết quả:** ✅ PASS

Chạy lúc 2026-11-26T03:13:31.054Z → 2026-11-26T03:13:48.725Z (UTC). Môi trường: xem [README](../README.md).

## Kiểm tra

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Revise gửi report_revision 1 | ✅ |
| 2 | Trình bày lại → 200, vẫn awaiting_report_review, DraftReport.revision 2, report_id mới | ✅ |
| 3 | Lời diễn giải mới là bảng markdown (có dòng tiêu đề "Chiến dịch") | ✅ |
| 4 | Số liệu evidence (rows) giữ nguyên so với bản nháp 1 | ✅ |
| 5 | Toast 'Đã trình bày lại — bản nháp 2' | ✅ |
| 6 | Ô lời diễn giải hiện bản dạng bảng | ✅ |
| 7 | Góp ý mơ hồ → 422 needs_clarification + 3 chip cố định | ✅ |
| 8 | Dialog hiện đủ 3 chip, chữ đã gõ còn nguyên | ✅ |
| 9 | Bấm chip 'Viết ngắn gọn hơn' → gửi report_revision 2 → 200 DraftReport.revision 3 | ✅ |
| 10 | Toast nêu bản nháp 3 | ✅ |
| 11 | Approve gửi report_revision 3 (bản nháp mới nhất) → 200 published | ✅ |
| 12 | Manager thấy báo cáo published, lời = bản nháp 3 | ✅ |

## Request / response

Đầy đủ body ở [`api_log.json`](api_log.json) (ghi ở trình duyệt, đi qua BFF `/api/v1/*`; đã bỏ request polling `GET /tickets`).

| Method | Path | User (tab) | HTTP |
|---|---|---|---|
| POST | `/api/v1/tickets` | mgr_01 | 200 |
| GET | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c` | ana_all | 200 |
| GET | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/plan` | ana_all | 200 |
| POST | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/plan/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/report/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/report/decision` | ana_all | 422 |
| POST | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/report/decision` | ana_all | 200 |
| POST | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c/report/decision` | ana_all | 200 |
| GET | `/api/v1/tickets/60b34a04-6631-457e-aded-42640977b85c` | mgr_01 | 200 |

## Ảnh

- [`01_gate2_draft1.png`](01_gate2_draft1.png)
- [`02_gate2_draft2_table.png`](02_gate2_draft2_table.png)
- [`03_gate2_vague_422_chips.png`](03_gate2_vague_422_chips.png)
- [`04_gate2_draft3_short.png`](04_gate2_draft3_short.png)
- [`05_manager_published.png`](05_manager_published.png)
