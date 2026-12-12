# Pilot usage log — MeshQuery AI (DATA-08)

- Khung pilot: 06/12/2026 (giờ VN), 06/12 11:53 → 06/12 21:53, **52 ticket**.
- Bản chạy: Railway deploy 87d7b0a0 (backend `3e3e25d`, deploy 05/12 19:28). Không đổi code trong suốt pilot.
- Nguồn: danh sách ticket qua API (`GET /api/v1/tickets`) + log sự kiện backend (`railway logs`, logger `ai20k.*`).
- Danh tính là user demo (`mgr_01` gửi, `ana_all` duyệt); log không tách được từng người tham gia → ghép với phiếu pilot.
- Không tính 4 ticket kiểm tra sau deploy ngày 05/12 (vẫn còn trong backend_events.txt, các dòng ngày 05/12).

## Kết quả cuối

| Trạng thái | Số ticket |
|---|---|
| `published` | 18 |
| `unsupported` | 11 |
| `awaiting_report_review` | 7 |
| `needs_clarification` | 7 |
| `awaiting_plan_approval` | 5 |
| `rejected` | 4 |

- Ra được plan (qua Gate 1 hoặc đang chờ): **34/52 (65%)**
- Published tới Manager: **18/52 (35%)**
- Cần làm rõ ít nhất 1 lần: 13/52 (25%) · tổng 24 lượt
- Thời gian tạo → published (gồm thời gian người duyệt): p50 2.2 phút · max 7.4 phút

## Hành động ở 2 cổng

| | Approve | Revise | Reject |
|---|---|---|---|
| Gate 1 (plan) | 29 | 6 | 2 |
| Gate 2 (báo cáo) | 18 | 4 | 2 |

- Revise bị từ chối (422, app không hiểu góp ý): 4
- Phản hồi lỗi API (4xx là app chặn có chủ đích, không phải sự cố): 403 forbidden × 8 · 422 invalid_request × 6 · 409 conflict × 3 · 422 needs_clarification × 3 · 422 unsupported × 1 · **5xx: 0**

## Loại câu hỏi (operation của plan)

- `aggregate,join,ratio,ratio,flag_roas_gap`: 22
- `aggregate,query_metric`: 4
- `aggregate,rank_metric`: 3
- `aggregate,trend_analysis`: 2
- `aggregate,filter_metric`: 1
- `aggregate,join,ratio,filter_metric`: 1
- `aggregate,join,ratio,trend_analysis`: 1

## Lý do unsupported

- 9 × "Yêu cầu nằm ngoài phạm vi phân tích hiện tại."
- 2 × "Mỗi khoảng ngày phải nằm trong một kỳ riêng theo grain đã chọn."

## Phân bố theo giờ

- 11h: 1 · 14h: 5 · 16h: 2 · 18h: 12 · 19h: 19 · 20h: 12 · 21h: 1

## Cảnh báo trong log (10)

- `ai20k.planner planner_rag_retrieval_timeout after 1.5s; using base prompt`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.guardrails injection marker source=planner types=vi_ignore_instructions length=94`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`
- `ai20k.tickets rbac forbidden ticket=<id> user=ana_mkt denied=[<Domain.SALES: 'sales'>]`

Chi tiết từng ticket: `pilot_tickets.csv`. Log sự kiện (chỉ logger `ai20k.*`, đã bỏ access log HTTP và `httpx2`): `backend_events.txt`.
