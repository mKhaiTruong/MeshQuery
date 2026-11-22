# TC02 — Phân quyền Gate 1

## Mục tiêu kiểm thử

Xác minh Manager không thể phê duyệt QueryPlan.

## Điều kiện ban đầu

Backend thật hoạt động. Manager tạo ticket UC03; Analyst đọc được plan revision `1`.

## Dữ liệu đầu vào

Câu hỏi UC03 tháng 10/2026. Manager gửi `POST /api/v1/tickets/{ticket_id}/plan/decision` với `action=approve`, `revision=1`, `confirmed_variants=[]`.

## Các bước thực hiện

Chụp ticket và plan trước khi gửi với `X-Role: manager`, `X-User: mgr_01`. Đọc lại dưới quyền Analyst và so sánh bộ đếm hai DB.

## Kết quả mong đợi

HTTP 403 `wrong_role`; trạng thái và revision không đổi; không tạo báo cáo.

## Kết quả thực tế

Ticket `718f2b12-0a8b-42a8-ac3c-fa11d60723b3` nhận HTTP 403 `wrong_role`. Hai response trước/sau giống nhau: ticket `awaiting_plan_approval`, plan `awaiting_approval`, revision `1`. Không có draft hoặc báo cáo; bộ đếm đọc không đổi.

## Bằng chứng

[Request, response, trạng thái trước/sau và bộ đếm](actual_output.json)

## Kết luận

**PASS**.

## Giới hạn kiểm thử

Bộ đếm PostgreSQL là thống kê tổng hợp. Kết luận dựa thêm vào response từ chối theo role và trạng thái không đổi.
