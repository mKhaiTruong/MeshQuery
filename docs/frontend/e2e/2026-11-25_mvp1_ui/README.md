# Manual E2E UI — MVP1 (25/11/2026)

> Người chạy: D (FE). Kiểm thử **giao diện thật** từ trình duyệt → BFF Next.js → FastAPI → 2 Postgres + Planner LLM thật.
> Bổ sung cho bộ evidence mức API của B ở [`eval/evidences/`](../../../../eval/evidences/README.md) (không thay thế).

**Kết quả: 6/6 PASS.**

| Test case | Mục tiêu | Kiểm tra | Kết quả |
|---|---|---|---|
| [TC01_happy_path_uc03](TC01_happy_path_uc03/result.md) | Manager tạo ticket UC03 → Gate 1 approve → Gate 2 approve → Manager xem báo cáo | 11/11 | ✅ PASS |
| [TC02_rbac_forbidden_domain](TC02_rbac_forbidden_domain/result.md) | Analyst chỉ có quyền Marketing mở ticket cần Marketing + Sales → bị chặn 403 | 3/3 | ✅ PASS |
| [TC03_gate1_reject](TC03_gate1_reject/result.md) | Analyst reject plan ở Gate 1 → Manager thấy lý do từ chối | 3/3 | ✅ PASS |
| [TC04_conflict_409_and_edited_summary](TC04_conflict_409_and_edited_summary/result.md) | Người khác vừa duyệt → 409 + banner Tải lại; Gate 2 sửa lời → Manager nhận lời đã sửa | 8/8 | ✅ PASS |
| [TC05_unsupported_write_request](TC05_unsupported_write_request/result.md) | Manager yêu cầu xóa dữ liệu → ticket "Chưa hỗ trợ", không có plan | 3/3 | ✅ PASS |
| [TC06_needs_clarification](TC06_needs_clarification/result.md) | Câu hỏi thiếu kỳ → "Cần bạn trả lời" + lựa chọn cho Manager | 3/3 | ✅ PASS |

## Môi trường

| Mục | Giá trị |
|---|---|
| Backend | `origin/develop` @ `5675d7c` (sau PR #29), build image riêng, `PLANNER_LLM=openai`, `APP_ENV=development` |
| DB | `marketing_db`, `sales_db` (Postgres 16, seed `db/*/init`) |
| Frontend | Nhánh `Wireframe/UI-Flow` + thay đổi UI Revise (chưa commit lúc chạy), `next build` + `next start`, **`NEXT_PUBLIC_USE_MOCK=0`** |
| Trình duyệt | Chrome headless, 1440 px, điều khiển qua Chrome DevTools Protocol (script local, không thuộc repo) |
| User demo | `mgr_01` (Manager), `ana_all` (Analyst Marketing + Sales), `ana_mkt` (Analyst chỉ Marketing) |

Backend khởi động lại ngay trước lần chạy (store RAM trống) để danh sách ticket trong ảnh chỉ gồm ticket của bộ test này.

## Đối chiếu số liệu TC01 với golden (runbook mục 4.2)

| campaign_id | ad_spend | attributed_revenue | reconciled_revenue | Reported ROAS | Reconciled ROAS | Cờ |
|---|---:|---:|---:|---:|---:|:---:|
| fb_prospect | 100.000.000 | 500.000.000 | 0 | 5,0 | 0,0 | — |
| fb_ret | 300.000.000 | 1.800.000.000 | 1.400.000.000 | 6,0 | 4,67 | — |
| gg_brand | 400.000.000 | 1.400.000.000 | 1.190.000.000 | 3,5 | 2,98 | — |
| tt_awareness | 200.000.000 | 1.300.000.000 | 520.000.000 | 6,5 | 2,6 | ⚑ |

Ngưỡng `2026-10`: trung vị 5,5 · low ratio 0,7 · 4 campaign có spend. Grain check `pass`, Number check `skipped`.
**Khớp golden** (runbook làm tròn 1 chữ số: 4,7 / 3,0).

## Mỗi thư mục test case có

- `result.md`: mục tiêu, bảng kiểm tra, danh sách request / HTTP code, link ảnh.
- `api_log.json`: request body + response body của mọi lời gọi `/api/v1/*` từ trình duyệt (bỏ polling `GET /tickets`).
- `*.png`: ảnh màn hình từng bước.

## Phát hiện trong lúc chạy

| # | Phát hiện | Thuộc | Xử lý |
|---|---|---|---|
| 1 | FE gửi `report_revision` (field mới của PR #31) lên backend `develop` → `422 extra_forbidden`, Gate 2 approve hỏng | D (FE) | **Đã sửa**: chỉ gửi khi `draft_report.revision` có trong response. TC01/TC04 xác nhận approve `200` với backend `develop` |
| 2 | Nhãn "trung vị 5,5" của biểu đồ ROAS (M2) bị cắt mép trên | D (FE) | **Đã sửa**: tăng `margin.top` của biểu đồ |
| 3 | Ticket `unsupported` / `needs_clarification` không có trang chi tiết; `/tickets/{id}` quay về danh sách (thông tin hiện ngay trong danh sách) | — | Đúng thiết kế ui-flow, ghi chú để hiểu ảnh `02_*` của TC05 / TC06 |
| 4 | Gợi ý của `needs_clarification` là câu hướng dẫn ("Cung cấp kỳ chính, kèm năm.") chứ không phải lựa chọn kỳ cụ thể | B | Đã biết (runbook mục 8 #3) |
| 5 | Lời tóm tắt dùng dấu chấm thập phân (`5.5`, `0.7`), bảng dùng dấu phẩy (`5,5`) | B (writer) | Báo B nếu muốn đồng nhất |

## Chưa có trong bộ này

- **Revise ở 2 Gate**: ~~chờ PR #30 / #31 merge vào `develop` rồi chạy bổ sung~~ → đã chạy ở bộ [26/11](../2026-11-26_revise_ui/README.md) (TC07–TC11).
