B04 — Đặc tả UC03 (DATA-08 / MeshQuery AI)
Trạng thái: Bản nháp chờ nhóm rà soát.
Căn cứ: docs/api_contract.md v2.2 (19/11/2026), catalog/{marketing,sales}_contract.md, catalog/template_manifest.yaml v1 và golden/uc03_cases.yaml v2 trong repository được cung cấp.
1. Mục tiêu và các tác nhân
UC03: “Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?”

Manager gửi Ticket; Planner (B02) phân tích yêu cầu; B03 tạo QueryPlan có thể kiểm tra, truy vết và chỉ sử dụng SQL template; Analyst xem xét tại Gate 1; sau khi được duyệt, Executor mới truy vấn dữ liệu từ các domain; hệ thống tổng hợp, join và đánh dấu campaign theo bằng chứng; Analyst duyệt tại Gate 2; cuối cùng Manager nhận báo cáo đã công bố.

UC03 minh họa hỏi đáp dữ liệu xuyên domain theo mô hình Data Mesh, trong đó Marketing và Sales là hai data product độc lập, không phải cơ chế cho phép viết SQL tùy ý xuyên nhiều cơ sở dữ liệu.

Phạm vi: Đặc tả hành vi và kỳ vọng đánh giá; không bao gồm việc triển khai Database Executor, Gate 1/2 hoặc Aggregator.
2. Đầu vào và hợp đồng dữ liệu nguồn
- Đầu vào: Câu hỏi (TicketCreate.question), grain (mặc định month, hoặc week), period_hint (không bắt buộc). Planner có thể trích xuất channels và low_ratio từ câu hỏi.
- Khoảng thời gian: Kỳ phân tích áp dụng khoảng nửa mở [period_start, period_end), bao gồm ngày bắt đầu và không bao gồm ngày kết thúc. Tháng 10/2026 = [2026-10-01, 2026-11-01); period=2026-10.
- Data product Marketing (marketing, PostgreSQL): Bảng campaigns và ad_spend; trả về period, campaign_id, campaign_name, channel, ad_spend, attributed_revenue; mức tổng hợp (grain) là period × campaign_id.
- Data product Sales (sales, PostgreSQL): Bảng orders, refunds và order_attribution; trả về period, campaign_id, reconciled_revenue ở cùng grain. Chỉ tính các đơn hàng đã hoàn tất. net_sales = gross_amount − discount_amount − refund_30d. Khoảng hoàn tiền là [order_date, order_date+30d), với dữ liệu được ghi nhận không muộn hơn as_of_date. Doanh thu phân bổ là SUM(net_sales × credit_weight) theo cơ chế phân bổ Linear. Phải tổng hợp hoàn tiền theo đơn hàng trước khi áp dụng trọng số phân bổ; tổng trọng số phân bổ bằng 1.
- Đơn vị tiền tệ: Cả hai data product sử dụng VND. Không tính tỷ lệ ROAS xuyên domain nếu đơn vị tiền tệ hoặc grain không tương thích.
- SQL templates: mkt_spend_by_campaign v1 và sales_net_sales_by_campaign_linear v1 (kind=template, source=postgres). Trong manifest, trạng thái hiện tại là proposed_for_team_approval, nên nhóm vẫn cần phê duyệt chính thức.
- Tham số SQL: Marketing sử dụng grain, period_start, period_end, channels; Sales sử dụng grain, period_start, period_end, as_of_date. low_ratio không phải tham số SQL mà là tham số của Aggregator. File golden seed sử dụng as_of_date=2026-12-05.
3. Luồng xử lý và quy tắc nghiệp vụ
1. Planner: Nếu kỳ phân tích bị thiếu hoặc không rõ ràng, trả needs_clarification. Nếu intent hoặc template không được hỗ trợ, trả unsupported. Cả hai trường hợp đều không được tạo QueryPlan giả.
2. QueryPlan Builder (B03): Khi phân tích ở trạng thái ready, tạo QueryPlan với revision >= 1, domains=[marketing,sales], các metrics liên quan, attribution=linear, currency=VND, PreparedQuery theo template cho từng domain (thông thường là 2 query) và chuỗi operations theo thứ tự aggregate → join → ratio → flag_roas_gap.
3. Kiểm tra trước Gate 1: Kiểm tra cú pháp/AST (chỉ cho phép SELECT đọc dữ liệu), sau đó chạy EXPLAIN với tham số đã bind cho từng PreparedQuery. Ngưỡng rows_scanned được caller truyền vào và nhóm chưa thống nhất giá trị. Nếu một query vượt ngưỡng, QueryPlan phải có trạng thái too_broad, không được thực thi hoặc phê duyệt. Các bài test dùng validator giả không chứng minh đã kiểm tra thành công trên DB thật.
4. Thực thi và join sau phê duyệt: Executor chỉ chạy revision và bindings đã được lưu, kiểm tra và phê duyệt, không tạo lại SQL. Join theo (period, campaign_id) bằng Marketing LEFT JOIN Sales. Campaign chỉ xuất hiện ở Marketing có reconciled_revenue=0; campaign chỉ xuất hiện ở Sales không được đưa vào kết quả ROAS. campaign_name và channel lấy từ Marketing, không dùng làm khóa join.
5. Tính ROAS: Khi ad_spend > 0, reported_roas = attributed_revenue / ad_spend và reconciled_roas = reconciled_revenue / ad_spend. Khi ad_spend = 0, cả hai ROAS bằng null, đồng thời loại campaign đó khỏi tập tính trung vị.
6. Quy tắc đánh dấu campaign: Với mỗi kỳ, reported_roas_median là trung vị của các campaign có ad_spend > 0; reported_high = reported_roas >= median; reconciled_low = reconciled_roas < low_ratio × reported_roas (dấu < là nhỏ hơn nghiêm ngặt); flagged = reported_high AND reconciled_low. Giá trị mặc định của low_ratio là 0.7, miền hợp lệ (0,1]. EvidenceBundle.thresholds[period] cần có reported_roas_median, low_ratio, campaigns_with_spend.
7. So sánh các kỳ: Sử dụng cùng các SQL template cho kỳ mục tiêu và kỳ gốc (2 domain × 2 kỳ = 4 queries), đồng thời bổ sung operation compare_period. Không tạo SQL variant chỉ vì thay đổi kỳ, kênh hoặc ngưỡng.
8. Nguồn gốc dữ liệu và phê duyệt: Câu trả lời công bố phải kèm metadata nguồn và lineage của cả hai data product. Chỉ công bố sau khi được duyệt ở Gate 2. Analyst phải có quyền tại các bước đọc plan, quyết định duyệt plan và quyết định duyệt báo cáo. Revision không còn hiệu lực trả HTTP 409; không có quyền domain trả HTTP 403. Hai trường hợp này không được làm thay đổi trạng thái Ticket.
4. Kết quả kỳ vọng với bộ golden seed tháng 10/2026
Nguồn dữ liệu chuẩn: golden/uc03_cases.yaml trong repository được cung cấp. Các con số dưới đây được tính từ dữ liệu seed, không phải các ID hoặc số liệu minh họa độc lập trong mục §6.1 của API Contract.
campaign_id	reported_roas	reconciled_roas	reported_high (median = 5.5)	reconciled_low (< 0.7 × reported)	flagged
fb_prospect	5.0	0.0	false	true	false
fb_ret	6.0	4.6666667	true	false	false
gg_brand	3.5	2.975	false	false	false
tt_awareness	6.5	2.6	true	true	true


Tập campaign được đánh dấu kỳ vọng: [tt_awareness].

email_organic chỉ xuất hiện ở Sales, do đó phải bị loại khỏi kết quả lấy Marketing làm bảng gốc (có thể xuất hiện ở phần bằng chứng Sales không khớp). Không được đếm trùng doanh thu do join bảng hoàn tiền hoặc phân bổ đơn hàng.

Với bộ lọc channels=[facebook], Marketing chỉ còn fb_prospect và fb_ret. Trung vị trên tập campaign đã lọc là (5+6)/2 = 5.5, vì vậy không có campaign nào bị đánh dấu. SQL của Sales không lọc theo channel; các campaign Sales không liên quan sẽ bị loại sau bước join lấy Marketing làm gốc.

Điểm cần nhóm xác nhận: Contract quy định tính trung vị trên các campaign có spend trong từng kỳ. Đặc tả này hiểu rằng bộ lọc channels được áp dụng trước khi tính trung vị, phù hợp với SQL Marketing đã lọc. Cần xác nhận nếu nhóm muốn dùng trung vị toàn cục thay vì trung vị trên tập đã lọc.
5. Ánh xạ trạng thái và lỗi
Điều kiện	Kết quả kỳ vọng
Thiếu kỳ hoặc kỳ không rõ ràng, không có period_hint dùng được	Planner trả needs_clarification, có gợi ý làm rõ và không tạo QueryPlan
Intent không được hỗ trợ hoặc bộ lọc không có trong template	Trả unsupported, không tự sinh SQL tùy ý
Vi phạm quy tắc AST chỉ đọc	Ticket unsupported, lỗi write_not_allowed
Bản thân SQL template không parse được	Lỗi cấu hình server (HTTP 500), không biến thành yêu cầu làm rõ nghiệp vụ
EXPLAIN với bindings cho thấy số hàng ước lượng vượt ngưỡng cấu hình của một query	QueryPlan too_broad; chỉ cho phép sửa lại hoặc từ chối
QueryPlan dùng template hợp lệ	QueryPlan awaiting_approval, Ticket awaiting_plan_approval
Analyst sai quyền domain hoặc sử dụng revision cũ	HTTP 403 hoặc 409 tương ứng; không đổi trạng thái
Executor lỗi nguồn dữ liệu hoặc grain không tương thích sau phê duyệt	Ticket failed, lỗi tương ứng source_error / grain_error


6. Bộ đánh giá và tiêu chí nghiệm thu
Dữ liệu đánh giá: golden/b04_uc03_evaluation_cases.yaml, gồm 10 trường hợp. Các case phân biệt rõ:
- golden_sql: Cần cơ sở dữ liệu seed thật.
- planner_plan: Chạy offline B02–B03 với validator giả lập.
- business_logic: Cần Aggregator hoặc bộ tính toán độc lập làm chuẩn đối chiếu.
- validation_integration: Cần tích hợp kiểm tra AST/EXPLAIN trên PostgreSQL thật với quyền chỉ đọc.
Một case không được coi là PASS chỉ vì đã có mô tả.

Tiêu chí nghiệm thu: Đủ 10/10 mô tả test case với input và assertion khách quan; các phần có thể kiểm thử offline phải có assertion chạy được trong integration suite khi tích hợp; kết quả golden SQL phải trùng seed khi cả hai DB hoạt động; AST/EXPLAIN thật, Gate 1 và cơ chế lưu revision là các mốc kiểm thử tích hợp riêng. Sau khi chạy, mỗi case phải ghi pass/fail/not_run, bằng chứng và môi trường kiểm thử.
7. Phụ thuộc và phạm vi không thực hiện
- C: Xác nhận domain contract, phê duyệt SQL templates, chuẩn bị seed/DB và thông tin kết nối chỉ đọc.
- A (API): Lưu snapshot plan và bindings theo revision; kiểm tra RBAC và revision hiện tại khi duyệt tại Gate 1.
- B: Duy trì bộ kỳ vọng B04 và tests; phối hợp về interface QueryValidator; mặc định không phụ trách triển khai API/Executor.
- Executor/Aggregator: Thực thi các template đã duyệt, tạo bằng chứng theo domain, thực hiện join, tính trung vị và gắn cờ bằng code.
- Chỉ thuộc MVP3: SQL variants, cảnh báo dữ liệu tạm thời và kiểm tra chất lượng dữ liệu runtime nâng cao.