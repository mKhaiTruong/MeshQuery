# State machine của một lượt hỏi (Turn)

> Xương sống của trang hội thoại `/chat/[id]`. Màn 02, 02b, 03 và 04 trong wireframe **không phải 4 trang**,
> mà là cách hiển thị của một `Turn` theo `status`. Kiểu dữ liệu: [contract/types.ts](contract/types.ts).
> Quyết định nền: [ADR-001](adr/001-hitl-plan-review.md) (HITL duyệt kế hoạch), [ADR-002](adr/002-rbac-precheck-before-plan-review.md) (RBAC pre-check).

## 1. Sơ đồ trạng thái

```mermaid
stateDiagram-v2
    [*] --> processing: Gửi câu hỏi (POST /chat)

    processing --> awaiting_approval: Kế hoạch sẵn sàng + qua pre-check (có thể có câu con ⛔)
    processing --> error: unsafe_request · clarify · out_of_scope · too_broad · forbidden (mọi domain bị chặn)
    processing --> done: Cache hit (bỏ qua HITL)

    awaiting_approval --> running: Approve
    awaiting_approval --> processing: Sửa + góp ý (≤ 3 lần)
    awaiting_approval --> cancelled: Reject

    running --> done: Thành công
    running --> error: forbidden (Validator) · source_unavailable · grain_check_failed · too_broad (retry hết budget) · number_check_failed

    done --> [*]
    cancelled --> [*]
    error --> [*]
```

| `status` | Màn wireframe | UI hiển thị | Ô nhập câu hỏi |
|---|---|---|---|
| `processing` | 02 (giai đoạn 1) | Bubble câu hỏi + stepper bước 1–4 | Khóa |
| `awaiting_approval` | 02b | Stepper (1–4 xong) + card kế hoạch + Approve / Sửa / Reject. Có câu con ⛔ → Approve đổi nhãn "Chỉ chạy phần được phép (n/m)" | **Khóa**, hint "Duyệt hoặc hủy kế hoạch trước" |
| `running` | 02 (giai đoạn 2) | Kế hoạch thu gọn (đã duyệt) + stepper bước 5–7 | Khóa |
| `done` | 03 | Câu trả lời, biểu đồ, bảng, nguồn, định nghĩa, SQL, 👍/👎, CSV | Mở |
| `cancelled` | — | "Đã hủy — không truy vấn nào được chạy" | Mở |
| `error` | 04 | Card lỗi theo `error.kind` (mục 4) | Mở |

`done`, `cancelled` và `error` là trạng thái **kết thúc**: lượt hỏi đó đóng lại. Hỏi tiếp sẽ tạo `Turn` mới trong cùng session
(giữ ngữ cảnh hội thoại).

## 2. Stepper: 7 bước, 2 giai đoạn

Bản cũ có "6 bước" nhưng thiếu bước chạy truy vấn, Number check và kiểm tra quyền. Bản chốt:

| # | `StepId` | Nhãn hiển thị | Giai đoạn | Gồm các node backend |
|---|---|---|---|---|
| 1 | `intent` | Phân tích câu hỏi | Trước duyệt | Guardrail, phân tích ý định, cache lookup |
| 2 | `catalog` | Tra cứu danh mục dữ liệu | Trước duyệt | Catalog search (metadata, định nghĩa chỉ số) |
| 3 | `plan` | Lập kế hoạch truy vấn | Trước duyệt | Planner (+ sinh SQL nếu backend sinh trước HITL) |
| 4 | `precheck` | Kiểm tra quyền & ngân sách | Trước duyệt | Query budget, RBAC pre-check |
| ⏸ | | **Chờ bạn duyệt kế hoạch** | HITL | `interrupt()` |
| 5 | `execute` | Chạy truy vấn | Sau duyệt | (Sinh SQL), Validator, Executor song song |
| 6 | `merge` | Kiểm tra & ghép dữ liệu | Sau duyệt | Grain check (≤ k lần), Aggregator DuckDB |
| 7 | `write` | Viết & đối chiếu câu trả lời | Sau duyệt | Writer, Number check (viết lại tối đa 1 lần) |

Mỗi bước có `status`: `pending` · `running` · `done` · `failed` · `skipped`. Khi lỗi, bước gây lỗi là `failed`, các bước sau là `skipped`.
Cache hit: bước 1 `done`, các bước còn lại `skipped`, `answer.from_cache = true`.

## 3. Các quyết định mặc định (đề xuất, nhóm có thể đổi)

| # | Câu hỏi | Mặc định |
|---|---|---|
| D1 | Gửi câu mới khi đang `awaiting_approval`? | **Không.** Khóa ô nhập. Muốn hỏi khác thì Reject trước |
| D2 | Rời trang khi đang `awaiting_approval`? | State giữ ở backend (checkpointer). Mở lại hội thoại → 02b hiện lại. Sidebar "Gần đây" có badge **Chờ duyệt** |
| D3 | Backend mất state khi đang chờ duyệt? | `POST /chat/resume` trả **409 `plan_stale`** → UI thay card 02b bằng "Kế hoạch không còn hiệu lực" + nút **Hỏi lại** (gửi lại đúng câu hỏi) |
| D4 | Số lần Sửa tối đa? | **3 lần / lượt** (`plan.version` tối đa 4). Hết lượt → nút Sửa disabled, tooltip "Đã sửa tối đa 3 lần — hãy Reject và hỏi lại" |
| D5 | Sửa cần nhập gì? | Ô góp ý tự do, **bắt buộc**, tối đa 500 ký tự. Không sửa trực tiếp SQL/bộ lọc (MVP) |
| D6 | Approve 2 lần / 2 tab cùng duyệt? | Request gửi kèm `plan_id` + `plan_version`. Backend thấy không khớp → 409 `plan_stale`. Nút bị disable ngay khi bấm |
| D7 | Chọn 1 domain ở dropdown nhưng câu hỏi cần domain còn lại? | Domain đó **được cấp quyền** → `clarify` với chip "Mở rộng sang …". **Chưa được cấp** → 02b với câu con ⛔ (ADR-002, 2b) |
| D11 | Kế hoạch có câu con ⛔ (thiếu quyền một phần)? | Hiện 02b, câu con ⛔ ẩn SQL/bảng, hiện owner + mã audit. Approve = chỉ chạy câu con còn lại. Còn 1 domain → không ghép, 03 có banner `skipped_domains`. **Mọi** câu con ⛔ → 04 `forbidden` |
| D8 | "Tất cả nguồn dữ liệu" | = tất cả domain user **được cấp**. Domain chưa cấp hiện 🔒 trong dropdown, không chọn được |
| D9 | Chip ở `clarify` / `too_broad` / `out_of_scope` | Bấm chip = gửi `chip.prompt` như một câu hỏi mới (Turn mới) |
| D10 | Hiển thị SQL ở 02b | `sub_query.sql` là **optional**. Có thì hiện SQL thu gọn + badge READ-ONLY, không có thì chỉ hiện chỉ số + bộ lọc (xem mục 5) |

## 4. Hiển thị lỗi (04) theo `error.kind`

| `kind` | Thời điểm | Bước `failed` | Nội dung riêng của card |
|---|---|---|---|
| `unsafe_request` | Trước duyệt | 1 | "Chỉ hỗ trợ truy vấn đọc" |
| `clarify` | Trước duyệt | 1 | Câu hỏi làm rõ + chip lựa chọn (không phải lỗi, style trung tính) |
| `out_of_scope` | Trước duyệt | 2 | Danh sách domain đang hỗ trợ + chip gợi ý |
| `too_broad` | Trước duyệt (bước 4) **hoặc** sau duyệt (bước 6, retry Grain check làm hết budget) | 4 hoặc 6 | Số câu con / budget + chip thu hẹp (thời gian, khu vực, chỉ số) |
| `forbidden` | Trước duyệt (bước 4, khi **mọi** câu con bị chặn) **hoặc** sau duyệt (bước 5, Validator) | 4 hoặc 5 | Domain bị chặn, "Đã ghi audit log (#id)", Domain Owner để liên hệ |
| `source_unavailable` | Sau duyệt | 5 | Banner domain lỗi + bảng thô của domain còn chạy được (nếu có) |
| `grain_check_failed` | Sau duyệt | 6 | Cảnh báo + bảng thô **riêng từng domain**, SQL, nguồn, CSV |
| `number_check_failed` | Sau duyệt | 7 | Cảnh báo + bảng thô, SQL, nguồn, CSV. Không có câu trả lời bằng lời |
| `internal` | Bất kỳ | Bất kỳ | "Đã có lỗi hệ thống" + mã `trace_id` + nút Thử lại |

## 5. Câu hỏi mở cho backend (chốt khi tích hợp)

1. **SQL sinh trước hay sau HITL?** Wireframe 02b hiện SQL, nhưng [architecture](../architecture_diagram.md) sinh SQL **sau** Approve.
   Frontend chịu được cả hai (D10). Khuyến nghị sinh trước để người dùng thấy đúng cái sẽ chạy.
2. Giá trị **N** (budget câu con), **k** (retry Validator / Grain check), **TTL** cache.
3. **Chạy lại** ở 06 khi cache hit trả số liệu cũ: có cần tùy chọn "Bỏ qua cache" không? (ngoài MVP hôm nay)
4. Metadata domain chưa được cấp có hiện ở màn 05 Data Catalog không?
