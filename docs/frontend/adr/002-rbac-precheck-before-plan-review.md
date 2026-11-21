# ADR-002: Kiểm tra quyền domain (RBAC) trước khi hiện kế hoạch

> ⚠️ **Đã bị thay thế (2026-11-19) bởi [ADR-004](004-rbac-by-x-user-at-gates.md).** Giữ lại để biết lịch sử quyết định, **không** dùng để code.

- **Trạng thái:** ~~Đã chốt (2026-11-17)~~ → **Superseded** bởi ADR-004
- **Liên quan:** [ADR-001](001-hitl-plan-review.md), [ui-flow.md mục 4](../../wireframe-ui-flow/ui-flow.md#4-luồng-rẽ-nhánh--ngoại-lệ)

## Bối cảnh

Bản ui-flow và architecture trước đó kiểm tra RBAC trong Validator, tức là **sau** khi người dùng bấm Approve.
Hậu quả: người dùng đọc và duyệt một kế hoạch mà ngay từ đầu đã không thể chạy, rồi mới bị báo "không có quyền".

Vì vậy cần kiểm tra quyền **trước** khi hiện 02b (pre-check). Câu hỏi còn lại là: kế hoạch có **một phần** domain
chưa được cấp thì làm gì? Ví dụ Lan (chỉ được cấp Sales) hỏi "Tháng 10, so sánh chi phí quảng cáo (Marketing) với doanh thu (Sales) theo campaign".

Các phương án:
- **2a, chặn luôn:** kế hoạch chứa domain chưa được cấp → báo lỗi 04 "Không có quyền", không hiện 02b.
- **2b, hiện nhưng đánh dấu:** hiện 02b, đánh dấu ⛔ câu con bị chặn, cho phép "Chỉ chạy phần được phép".

Với 2a, Lan không nhận được gì, kể cả phần dữ liệu Sales mà Lan có quyền xem, và phải tự đoán cách hỏi lại.
Với 2b, Lan thấy rõ phần nào bị chặn, vì sao, ai là owner, và vẫn lấy được phần được phép chỉ bằng một cú bấm.

## Quyết định

Chọn **2b**, cùng nguyên tắc **kiểm tra 2 lần** (defence-in-depth):

| Lần | Ở đâu | Mục đích | Fail thì |
|---|---|---|---|
| 1. Pre-check | Sau Planner + query budget, **trước** interrupt 02b | Đánh dấu câu con bị chặn để người dùng thấy trước khi duyệt | Xem bảng dưới |
| 2. Validator | Ngay trước khi chạy SQL (như architecture cũ) | An toàn: không tin hoàn toàn bước trước | 04 `forbidden`, ghi audit log, không chạy SQL |

Kết quả pre-check:

| Trường hợp | Kết quả |
|---|---|
| Có quyền **mọi** domain trong plan | 02b bình thường |
| Có quyền **một phần** | 02b, câu con bị chặn có nhãn ⛔ (`sub_query.blocked`), ghi audit log ngay lúc pre-check |
| **Không** có quyền domain nào trong plan | 04 `forbidden`, không hiện 02b (không còn gì để chạy) |

Quy tắc khi 02b có câu con bị chặn:

- **Câu con bị chặn** hiện mô tả, domain, owner để liên hệ và mã audit. **Không** hiện SQL, bảng và bộ lọc chi tiết của câu con đó.
- Nút Approve đổi nhãn thành **"Chỉ chạy phần được phép (1/2)"**. Hành động gửi lên vẫn là `approve`: backend chỉ chạy câu con không bị chặn.
- **Ngân sách** chỉ tính câu con được chạy (`budget.used` không tính câu con bị chặn).
- **Khóa join:** còn < 2 domain chạy được thì không ghép. Dòng "Ghép theo" hiện "Không ghép: chỉ còn 1 domain được phép".
  Câu trả lời ở 03 chỉ có domain được phép, kèm banner "Đã bỏ qua domain … do chưa được cấp quyền" (`answer.skipped_domains`).
- **Sửa** và **Reject** giữ nguyên như ADR-001. Người dùng có thể dùng Sửa để bỏ hẳn phần bị chặn khỏi câu hỏi.

Ngoài ra, ở **màn 01**, dropdown nguồn dữ liệu hiển thị domain chưa được cấp ở trạng thái **khóa** (🔒, tooltip
"Bạn chưa được cấp quyền domain này"), để người dùng biết trước khi hỏi.
Mục "Tất cả nguồn" nghĩa là **tất cả domain được cấp**.

## Phương án đã loại

**2a (chặn luôn):** đơn giản hơn, nhưng bỏ đi phần dữ liệu người dùng có quyền xem. Người dùng phải tự đoán cách
hỏi lại cho đúng domain. Với đề Data Mesh, việc "thấy domain nào bị rào, ai là owner" cũng là một phần giá trị governance cần thể hiện.

## Hệ quả

- Planner vẫn được thấy **metadata** của mọi domain để nhận ra câu hỏi cần domain bị cấm (nhờ vậy mới đánh dấu và ghi
  audit được). Dữ liệu thật thì không chạm tới. Người dùng thấy mô tả câu con bị chặn, nhưng không thấy SQL và tên bảng.
- Hợp đồng ([types.ts](../contract/types.ts)) thêm `SubQuery.blocked` và `Answer.skipped_domains`. `PlanAction` không đổi.
- Câu trả lời phải có dạng **1 domain** (không join). Writer và Number check phải chạy được khi `join = null`.
- Mỗi câu con bị chặn sinh **1 bản ghi audit "bị từ chối"** lúc pre-check, kể cả khi sau đó người dùng Reject.
  Màn 07 Audit log của Domain Owner sẽ thấy các bản ghi này.
- Lỗi `forbidden` (04) còn ở 2 thời điểm: pre-check khi **mọi** domain bị chặn (bước 4), hoặc Validator (bước 5).
- Stepper giai đoạn 1 có bước "Kiểm tra quyền & ngân sách truy vấn" (xem [state-machine.md](../state-machine.md)).
- [architecture_diagram.md](../../architecture_diagram.md) **giữ nguyên** (flowchart mục 2 vẫn chỉ kiểm tra RBAC trong Validator).
  Khi hai tài liệu mâu thuẫn về vị trí kiểm tra quyền, **ADR này là quyết định mới hơn**.
