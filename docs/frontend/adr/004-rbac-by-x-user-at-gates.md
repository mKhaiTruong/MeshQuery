# ADR-004: RBAC theo `X-User` ở 2 Gate, thiếu quyền → HTTP 403, ticket ở lại hàng đợi

- **Trạng thái:** Đã chốt (2026-11-19). Thay [ADR-002](002-rbac-precheck-before-plan-review.md).
- **Nguồn:** [api_contract.md](../../api_contract.md) mục 1 #8, #15 · [architecture_diagram.md](../../architecture_diagram.md) mục 9 J, O
- **Liên quan:** [ADR-003](003-ticket-two-gates-analyst.md)

## Bối cảnh

ADR-002 (17/11) kiểm tra quyền của **người hỏi** lúc lập kế hoạch, cho phép "chỉ chạy phần được phép" (câu con ⛔).
Với ADR-003, người duyệt và người chạy là **Analyst**, còn lúc Manager tạo ticket thì **chưa biết Analyst nào sẽ mở**.
Kiểm quyền lúc tạo ticket không còn ý nghĩa.

## Quyết định

| Ở đâu | Kiểm gì | Thiếu quyền |
|---|---|---|
| `GET /tickets/{id}/plan` | `X-User` được cấp **mọi** domain trong `plan.domains` | HTTP `403` + `Error{code: forbidden, message, denied_domains}`, ghi audit |
| `POST /plan/decision` | Như trên (kiểm lại vì revision có thể đổi domain giữa lúc mở và lúc bấm) | Như trên |
| `POST /report/decision` | Như trên (`DraftReport` chứa số mọi domain) | Như trên |
| `GET /tickets`, `GET /tickets/{id}` | — | Vẫn trả `ticket`, nhưng `plan = draft_report = null` |

- Ticket **không đổi trạng thái** khi bị `403`, ở lại hàng đợi cho Analyst khác đủ quyền.
- **Không** có "chạy một phần": plan cần cả 2 domain (`reconciled_roas` là chỉ số liên domain) thì thiếu 1 là không duyệt được.
- Validator (syntax + `EXPLAIN`) chạy trước Gate 1, **không** kiểm RBAC.

## Phương án đã loại

- **Giữ ADR-002 (2b, chạy phần được phép):** UC03 cần cả Marketing và Sales; bỏ 1 domain thì không còn ROAS đối soát. Thêm độ phức tạp (`blocked`, `skipped_domains`, Approve "n/m") không đổi lấy giá trị.
- **Ẩn ticket khỏi hàng đợi của Analyst thiếu quyền:** cần server biết `plan.domains` khi liệt kê; contract chưa có. Để ở câu hỏi mở ([state-machine](../state-machine.md) mục 6).

## Hệ quả cho frontend

- Bỏ `SubQuery.blocked`, `Answer.skipped_domains`, nhãn "Chỉ chạy phần được phép", 🔒 trong dropdown domain (không còn chọn domain).
- A1 / A2 có trạng thái **403**: thay toàn bộ panel Gate bằng banner (`message` + chip `denied_domains`), không hiện plan / số.
- Hàng đợi hiện 🔒 trên ticket đã bị `403` với user hiện tại (nhớ phía client).
- Demo bằng `ana_mkt` (chỉ Marketing) mở ticket UC03 → `403`; `ana_all` duyệt bình thường.
