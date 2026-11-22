# TC05 — Analyst từ chối tại Gate 1

## Mục tiêu kiểm thử

Xác minh luồng Human-in-the-Loop khi Analyst từ chối QueryPlan.

## Điều kiện ban đầu

FastAPI, Next.js và hai DB hoạt động. Ticket UC03 ở `awaiting_plan_approval`; QueryPlan revision `1`.

## Dữ liệu đầu vào

Câu hỏi UC03 tháng 10/2026. Analyst `ana_all` chọn Reject thủ công trên UI.

## Các bước thực hiện

Chụp ticket, plan và bộ đếm trước Reject. Sau thao tác, đọc lại ticket và plan qua API trực tiếp và proxy, xem UI và đối chiếu bộ đếm.

## Kết quả mong đợi

Ticket và plan `rejected`; revision giữ nguyên; không tạo DomainResult hoặc báo cáo.

## Kết quả thực tế

Ticket `f61025a4-5fe2-494f-9d9a-06f706f50381` và plan đều `rejected`, revision `1`. API và proxy trả HTTP 200 với nội dung tương ứng giống nhau. Phiên UI `ana_all` hiển thị Đã từ chối. Không có DomainResult trong response, draft hoặc published report; bộ đếm đọc không đổi.

## Bằng chứng

[Request, response trước/sau và bộ đếm](actual_output.json) · [Ảnh Analyst](rejected_ui.jpg)

## Kết luận

**PASS**.

## Giới hạn kiểm thử

Không có request Reject gốc, trường `rejected_by` hoặc Executor trace trực tiếp. Danh tính dựa trên xác nhận của người thao tác và phiên UI. Bộ đếm tổng hợp hỗ trợ kết luận cùng trạng thái API và nhánh Reject trong mã.
