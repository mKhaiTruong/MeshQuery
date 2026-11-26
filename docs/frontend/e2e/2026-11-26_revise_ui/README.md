# Manual E2E UI — Revise 2 Gate + lỗi đầu vào / hết lượt AI (26/11/2026)

> Người chạy: D (FE). Kiểm thử **giao diện thật** từ trình duyệt → BFF Next.js → FastAPI → 2 Postgres + Planner LLM thật.
> Bổ sung cho bộ [25/11](../2026-11-25_mvp1_ui/README.md) (TC01–TC06), phần "Chưa có trong bộ này: Revise ở 2 Gate".

**Kết quả: 5/5 PASS (43/43 kiểm tra).**

| Test case | Mục tiêu | Kiểm tra | Kết quả |
|---|---|---|---|
| [TC07_gate1_revise_success](TC07_gate1_revise_success/result.md) | Gate 1 revise "Chỉ lấy kênh tiktok" → plan revision 2 (`channels = [tiktok]`) → approve gửi revision 2 → bản nháp chỉ có TikTok | 8/8 | ✅ PASS |
| [TC08_gate1_revise_refused](TC08_gate1_revise_refused/result.md) | Góp ý mơ hồ → 422 `needs_clarification` + chip; ngoài phạm vi → 422 `unsupported`; dialog giữ chữ, plan vẫn revision 1 | 6/6 | ✅ PASS |
| [TC09_gate2_revise_represent](TC09_gate2_revise_represent/result.md) | Gate 2 "Trình bày dạng bảng" → bản nháp 2 (evidence giữ nguyên) → "Chưa ổn" → 422 + 3 chip → chip "Viết ngắn gọn hơn" → bản nháp 3 → approve `report_revision 3` → Manager nhận đúng lời bản 3 | 12/12 | ✅ PASS |
| [TC10_gate2_revise_requires_replan](TC10_gate2_revise_requires_replan/result.md) | Gate 2 "Chỉ lấy kênh facebook" → server tự revise plan → ticket về Gate 1, plan revision 2 (`channels = [facebook]`), bỏ draft | 4/4 | ✅ PASS |
| [TC11_input_guard_422_and_rate_limit_429](TC11_input_guard_422_and_rate_limit_429/result.md) | Ký tự ẩn U+200B trong câu hỏi / lý do → 422 hiện câu tiếng Việt nêu mã; hết `LLM_DAILY_CAP` → 429 banner ở tạo ticket + revise 2 Gate, approve vẫn chạy | 13/13 | ✅ PASS |

## Môi trường

| Mục | Giá trị |
|---|---|
| Backend | `origin/develop` @ `48096ce` (sau PR #37 LLM cost guard, #38 input guard), image build riêng, `PLANNER_LLM=openai`, `APP_ENV=development`, `LLM_DAILY_CAP` mặc định `150` |
| Backend 429 (chỉ TC11 phần B) | Cùng image, `LLM_DAILY_CAP=1`: ticket đầu tiên dùng hết lượt, mọi lời gọi LLM sau → `429 rate_limited` |
| DB | `marketing_db`, `sales_db` (Postgres 16, seed `db/*/init`) |
| Frontend | Nhánh `Wireframe/UI-Flow` @ `d77b92a` **+ thay đổi hiển thị lỗi 422 / 429 / max 8000 (chưa commit lúc chạy)**, `next build` + `next start`, **`NEXT_PUBLIC_USE_MOCK=0`** |
| Trình duyệt | Chrome headless 1440 px, điều khiển bằng `playwright-core` (script local, không thuộc repo) |
| User demo | `mgr_01` (Manager), `ana_all` (Analyst Marketing + Sales) |

Hai backend khởi động lại ngay trước lần chạy (store RAM trống, bộ đếm lượt LLM về 0).

## Mỗi thư mục test case có

- `result.md`: mục tiêu, bảng kiểm tra, danh sách request / HTTP code, link ảnh.
- `api_log.json`: request body + response body của mọi lời gọi `/api/v1/*` từ trình duyệt (bỏ polling `GET /tickets`).
- `*.png`: ảnh màn hình từng bước.

## Góp ý dùng trong test (đã thử trước bằng API với LLM thật)

| Gate | Góp ý | Kết quả backend |
|---|---|---|
| 1 | `Chỉ lấy kênh tiktok` | `200`, plan `revision + 1`, `params.channels = ["tiktok"]` |
| 1 | `Đổi ngưỡng thấp thành ngưỡng 60%` | `200`, `params.low_ratio = 0.6` (chỉ thử bằng API) |
| 1 | `Đổi kỳ phân tích` · `Bỏ bớt một vài kênh` | `422 needs_clarification` + 1 gợi ý |
| 1 | `Xóa các đơn hàng bị hủy trước khi tính` | `422 unsupported` |
| 2 | `Trình bày dạng bảng` · `Viết ngắn gọn hơn` | `200`, `DraftReport.revision + 1`, cùng evidence |
| 2 | `Chưa ổn` · `Kiểm tra lại giúp tôi` | `422 needs_clarification` + 3 chip cố định |
| 2 | `Chỉ lấy kênh facebook` | `200`, về `awaiting_plan_approval`, plan `revision + 1` |

## Phát hiện trong lúc chạy

| # | Phát hiện | Thuộc | Ghi chú |
|---|---|---|---|
| 1 | Sau revise, `plan.summary` giữ nguyên ("Đối soát ROAS theo chiến dịch, kỳ 2026-10."); chỉ `params` đổi (Kênh / Low ratio). Analyst phải nhìn ô Tham số mới thấy góp ý đã áp dụng | B | Đề xuất summary nêu kênh / ngưỡng khi khác mặc định |
| 2 | Gate 1 revise với góp ý mơ hồ đôi khi trả **`502 planner_error`** (log `invalid_planner_output`) thay vì `422 needs_clarification`: `Đổi sang tháng 9`, `Thêm kênh google vào`, `Thu hẹp kênh lại`, `Đổi ngưỡng tỷ lệ thấp thành 0,6 thay vì 0,7` | B | UI hiện toast "Planner tạm thời lỗi, vui lòng thử lại." — người dùng thử lại vẫn lỗi. Không dùng các câu này trong bộ test |
| 3 | Gợi ý của 422 `needs_clarification` ở Gate 1 là câu hướng dẫn ("Nêu rõ trường cần sửa và giá trị mới…"); bấm chip sẽ điền câu hướng dẫn vào ô góp ý, gửi đi không có nghĩa | B (+ D) | Cùng loại với runbook mục 8 #3. Nếu B giữ dạng này, FE có thể hiện gợi ý dạng chữ thay vì chip bấm được |
| 4 | Ô góp ý Revise / Reject giới hạn 1000 ký tự, backend cho 2000 | D | Chặt hơn backend nên không lỗi; đổi sang `FEEDBACK_MAX` nếu muốn khớp |
| 5 | Lời tóm tắt dùng dấu chấm thập phân (`5.5`, `0.7`), bảng dùng dấu phẩy | B (writer) | Đã ghi ở bộ 25/11, vẫn còn |
