# TC01 — Happy Path UC03

## Mục tiêu kiểm thử

Xác minh luồng ROAS xuyên Marketing và Sales, hai Gate thủ công và quyền xem của Manager.

## Điều kiện ban đầu

FastAPI, Next.js và hai PostgreSQL test hoạt động. Planner dùng OpenAI; Manager dùng `mgr_01`, Analyst dùng `ana_all`.

## Dữ liệu đầu vào

Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?

## Các bước thực hiện

Manager tạo ticket; Analyst đọc QueryPlan revision `1`, duyệt Gate 1 và xem draft. Đối chiếu hai nguồn bằng SELECT độc lập. Analyst duyệt Gate 2; Manager đọc cùng ticket qua API trực tiếp, proxy và UI.

## Kết quả mong đợi

Plan dùng cả hai domain; dữ liệu đối soát khớp nguồn; báo cáo được xuất bản và Manager xem được.

## Kết quả thực tế

Ticket `b461519c-5076-4875-aac0-860ce550844c` chuyển từ `awaiting_plan_approval` qua `awaiting_report_review` tới `published`. QueryPlan revision `1` vẫn `approved` sau Gate 2. Draft và báo cáo cùng ID `rp_6f8a6021700b`, do `ana_all` duyệt. API trực tiếp và proxy cùng trả HTTP 200. Manager xem được báo cáo trên UI. `tt_awareness` là campaign duy nhất được gắn cờ: chi phí 200.000.000 VND, doanh thu Marketing 1.300.000.000 VND, doanh thu đối soát 520.000.000 VND, Reported ROAS 6,5 và Reconciled ROAS 2,6. Cả bốn dòng đối soát khớp kết quả tính độc lập.

## Bằng chứng

[Request](request.json) · [QueryPlan](query_plan.json) · [Evidence tổng hợp](actual_output.json) · [SELECT và đối chiếu nguồn](source_comparison.json) · [Script đối chiếu](verify_sources.py) · [Ảnh Manager](manager_published_ui.jpg)

## Kết luận

**PASS**.

## Giới hạn kiểm thử

Hai Gate được xác minh qua response đọc lại và metadata xuất bản; không có POST quyết định gốc. Kiểm tra số trong draft báo `number=skipped`; phép đối chiếu độc lập xác minh số liệu.
