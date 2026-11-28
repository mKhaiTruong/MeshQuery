# INT02.1 — Bàn giao tích hợp capability DATA-08

Các hợp đồng dưới đây là đề xuất chờ A, C, D và domain owner thống nhất. Shared schema, API contract, executor và hai Analyst Approval Gate tiếp tục dùng hợp đồng trước INT02.

| Capability | Planner | Kết quả hiện tại |
| --- | --- | --- |
| UC03 | Phân tích và chuẩn hóa | QueryPlan hiện có, runtime được hỗ trợ |
| compare_period hai domain | Phân tích và chuẩn hóa | QueryPlan hiện có, runtime được hỗ trợ |
| compare_period đơn domain | Phân tích và chuẩn hóa | QueryPlan hiện có, chạy sau Gate 1. Evidence/report hiện chỉ giữ bảng nguồn theo kỳ, chưa tính chênh lệch |
| query_metric, rank_metric, filter_metric, trend_analysis | Phân tích và chuẩn hóa | Chờ tích hợp |

PlannerAnalysis có status ready khi thông tin đủ. Với yêu cầu chờ tích hợp, PlanBuildResult có proposal, plan rỗng và không có bindings. B dừng trước selector và SQL validator. API hiện dùng unsupported kèm lý do chờ tích hợp theo contract cũ.

Checkpoint cục bộ trong data/checkpoints/int02-before-int02.1.zip lưu patch tracked, bản sao 29 file INT02 và manifest tại base 0330ed9. Git bỏ qua thư mục checkpoint. Ba file untracked có trước INT02 được giữ tại chỗ.

## A — Backend và workflow

- **Mục tiêu.** Chuyển proposal đã đủ dependency thành QueryPlan có thể duyệt, lưu plan và bindings theo revision, thực thi và công bố qua hai gate hiện có.
- **Input đề xuất.** CapabilityProposal chứa capability, metric, domains, grain, danh sách kỳ nửa mở, cột nguồn cần đọc, bộ lọc kênh, phạm vi kết quả và tham số rank/threshold nếu có. A kiểm trạng thái tích hợp, template/version, RBAC, số kỳ và ngân sách của cả plan.
- **Output đề xuất.** QueryPlan có operation và args đã kiểm tra kiểu, query theo domain × kỳ, revision và bindings lưu riêng. Nếu cần công khai proposal, thêm kiểu phản hồi phân biệt proposal pending với plan chờ duyệt. Giữ khả năng đọc API client và snapshot cũ.
- **Ví dụ.** Input query_metric với ad_spend, marketing, tháng 2024-05, cột period/campaign_id/ad_spend, scope total và loại Facebook. Sau khi tích hợp, output là plan awaiting_approval với mkt_spend_by_campaign@1 và bindings gồm ngày bắt đầu 2024-05-01, ngày kết thúc loại trừ 2024-06-01 và exclude_channels gồm facebook.
- **Dependency và file.** C chốt evidence, D đọc payload. Điểm tích hợp là src/models/schemas.py, src/api/routes.py, src/services/ticket_service.py, src/services/ticket_repository.py, src/services/report_builder_adapter.py, docs/api_contract.md và tests/test_api/test_ticket_gates.py.
- **Acceptance.** Pending không thể approve. Connector không chạy trước Gate 1. Manager không thấy report trước Gate 2. Thiếu quyền domain hoặc stale revision không đổi ticket. Thay đổi dữ liệu tạo revision mới và duyệt lại từ Gate 1. Plan compare đơn domain cũ và mới dùng cùng workflow. Test đọc plan cũ và test toàn luồng riêng cho capability được bật.

## C — Metric calculation, SQL và evidence

**Mục tiêu.** Tính kết quả từ DomainResult thuộc plan đã duyệt, với phạm vi và provenance tái lập được.

| Capability | Input và output đề xuất | Acceptance và quyết định cần xác nhận |
| --- | --- | --- |
| Query metric | Cột per campaign → giá trị theo campaign hoặc total, đơn vị VND/lần, coverage, số campaign và query IDs. | Sales total chỉ trên đơn hoàn tất đã phân bổ theo campaign. Phạm vi đơn chưa phân bổ cần hợp đồng riêng. Tổng ROAS là tỷ lệ tổng tử số trên tổng chi phí của cùng tập. Kỳ rỗng và chi phí bằng 0 phải phân biệt trong evidence. |
| Compare | Giá trị metric cùng filter theo base/target → base, target, diff. | Chênh lệch thiếu một kỳ là null. Bổ sung kết quả đơn domain; giữ kết quả hai domain hiện tại. |
| Rank | Tập candidate đầy đủ, metric, chiều, limit → rank, campaign, value và coverage. | Chốt quy tắc đồng hạng, null và tie-break. Kết quả bị cắt ở row limit không đủ để xác nhận top-N. |
| Filter | Metric theo campaign và predicate gt/gte/lt/lte/eq có đơn vị → campaign đạt điều kiện, số đo và predicate. | Lọc sau tổng hợp và tính đúng đơn vị. Ngưỡng giá trị từng đơn thuộc contract và template riêng. |
| Trend | 3–12 bucket đầy đủ, cùng grain/filter → series theo campaign và kỳ. | Kỳ thiếu có null, không nội suy. Chi phí của toàn plan cần được A chấp nhận trước khi đọc một query cho mỗi bucket. |

- **Ví dụ.** Evidence query metric có metric reconciled_roas, period 2024-05, scope total, coverage marketing_left_join_sales, giá trị 2,5 lần, 2 campaign và query IDs q_mkt_1/q_sales_1. Ví dụ compare có base 100 VND, target 120 VND và diff 20 VND. Ví dụ rank có hạng 1, campaign c1 và 120 VND. Ví dụ filter có predicate gte 100 VND và c1 đạt ngưỡng. Ví dụ trend có ba kỳ với [100, null, 120].
- **Dependency và file.** Owner duyệt coverage và null/zero. Rà catalog/data_products.yaml, catalog/template_manifest.yaml, golden/sql/, src/services/reconciliation.py và src/services/reconciled_report_builder.py. Thống nhất shared evidence schema với A. Chỉ bổ sung SQL mẫu mới có provenance, phiên bản, validator và golden fixture nếu template hiện tại không đáp ứng số liệu hoặc chi phí.

## D — Giao diện plan, draft và published report

- **Mục tiêu.** Analyst thấy đúng tham số và evidence để duyệt. Manager hiểu rõ phạm vi giá trị công bố.
- **Input đề xuất.** Payload từ A, evidence từ C và diễn giải từ B. Plan có metric/domain, kỳ, grain, scope, kênh, rank/threshold nếu có. Payload pending mang trạng thái riêng nếu A phê duyệt schema.
- **Output đề xuất.** Plan hiển thị tham số; proposal pending không có nút duyệt. Draft hiển thị provenance và Number Check. PublishedReport hiển thị metric card hoặc breakdown, bảng comparison, bảng ranking, bảng kết quả lọc hoặc trend chart. Giữ đúng đơn vị VND/lần và nhãn thiếu dữ liệu.
- **Ví dụ.** Metric card hiển thị “Chi phí quảng cáo kỳ 2024-05 — 120 VND” với nhãn “Tổng trên tập chiến dịch Marketing theo bộ lọc”. Series [100, null, 120] để trống điểm thứ hai.
- **Dependency và file.** Sau khi A/C chốt payload. Rà web/lib/contract.ts, PlanParts.tsx, ReportApprovalScreen.tsx, ResultSection.tsx, PublishedReportScreen.tsx.
- **Acceptance.** Fixture đủ loại hiển thị tương ứng capability đã bật, gồm pending, null, empty và lỗi. Revision đổi dữ liệu trở về Gate 1. Báo cáo cũ vẫn xem được. Manager chỉ thấy dữ liệu đã công bố sau Gate 2.

## Điều kiện trước khi mở lại AR04 runtime

A/C/D chốt contract, null/zero, phạm vi tổng, đồng hạng, ngân sách nhiều kỳ và xử lý snapshot đang chờ duyệt. Sau khi có evidence và test hai gate, B đo riêng Planner và end-to-end. AR02 v1 cùng artifact live được giữ làm mốc, không dùng held-out để tuning. AR03 tiếp tục pending_review cho nội dung mới hoặc sửa. Retrieval chỉ gợi ý metadata và không thay điều kiện runtime.
