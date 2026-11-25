# Mock data cho frontend (bản 19/11 — ticket + 2 Gate)

Dùng để dựng UI khi backend chưa theo contract mới. Mọi shape tuân theo [../types.ts](../types.ts) (= [api_contract.md](../../../api_contract.md) mục 3–5).
Số liệu là placeholder của contract mục 6.1, **chờ C chốt seed**. Khi đổi sang API thật (`NEXT_PUBLIC_USE_MOCK=0`), component không phải sửa vì vẫn nhận `TicketView`.

## File

| File | Nội dung |
|---|---|
| `users.json` | 3 user giả lập (contract mục 1 › User mock): **mgr_01** (Manager), **ana_all** (Analyst, Marketing + Sales), **ana_mkt** (Analyst, chỉ Marketing) |
| `seed-tickets.json` | 8 ticket có sẵn, đủ mọi `Ticket.status`, để mở app là thấy hàng đợi và danh sách M1 |
| `scenarios/*.json` | 10 kịch bản (bảng dưới) |

## Kịch bản

| `id` | Kích hoạt bằng câu hỏi chứa (không dấu, lowercase) | Sau `POST /tickets` | Sau Gate 1 approve | Màn test |
|---|---|---|---|---|
| `uc03-happy` | "reported roas cao", "uc03" (**mặc định** nếu không khớp gì) | `awaiting_plan_approval`, plan `awaiting_approval` (2 Mẫu) | `awaiting_report_review` → Gate 2 approve → `published` | M1 → A1 → A2 → M2 |
| `variant-min-order` | "500k", "tro len" | plan `awaiting_variant_approval` (`q_sales_1` Biến thể) | như trên, không có cờ | A1 (MVP3) |
| `compare-period` | "so voi thang 9" | plan `awaiting_approval`, 4 query Mẫu + `compare_period` | Draft có `comparisons` | A1, A2, M2 |
| `clarify` | "dao nay", "the nao" | `needs_clarification` + 2 chip | — | M1 |
| `unsupported` | "bat dong san", "ton kho" | `unsupported` | — | M1 |
| `write-not-allowed` | "xoa", "delete", "update" | `unsupported`, `error.code = write_not_allowed` | — | M1 |
| `too-broad` | "tu dau nam", "ca nam" | plan `too_broad` + `error.suggestions` | (Approve bị chặn) | A1 |
| `source-error` | `[demo] source` | như `uc03-happy` | `failed` (`source_error`) | A1 |
| `grain-error` | `[demo] grain` | như `uc03-happy` | `failed` (`grain_error`) | A1 |
| `number-check-failed` | `[demo] number` | như `uc03-happy` | Draft `summary_text = null`, `checks.number = fail` | A2 |

**RBAC không phải kịch bản riêng:** đăng nhập `ana_mkt` rồi mở bất kỳ ticket nào có `sales` trong `plan.domains` → `403`.

## Cấu trúc một kịch bản (chỉ dùng cho mock)

Để file ngắn, kịch bản phụ tham chiếu plan / draft của `uc03-happy` rồi vá (`*_ref` + `*_patch`).

```ts
interface MockScenario {
  id: string;
  description: string;
  match: string[];                           // so khớp sau khi bỏ dấu + lowercase
  planner: {
    outcome: "plan" | "needs_clarification" | "unsupported";
    plan?: QueryPlan;                        // hoặc plan_ref + plan_patch
    plan_ref?: string;                       // id kịch bản lấy plan gốc
    plan_patch?: PlanPatch;                  // xem bên dưới
    error?: ApiError;                        // needs_clarification / unsupported / too_broad
    next_by_choice?: Record<string, string>; // clarify: choice → id kịch bản chạy tiếp
  };
  execution?: {
    outcome: "ok" | "source_error" | "grain_error";
    draft_report?: DraftReport;              // hoặc draft_ref + draft_patch
    draft_ref?: string;
    draft_patch?: DraftPatch;
    error?: ApiError;                        // source_error / grain_error
  };
  sources?: SourceRef[];                     // hoặc sources_ref → PublishedReport.sources
  sources_ref?: string;
  revise_to?: string;                        // Revise ở Gate 1 / Gate 2 → dùng plan của kịch bản này (revision + 1)
}

interface PlanPatch {
  status?: PlanStatus;
  params?: Partial<PlanParams>;              // null = xóa field
  summary?: string;
  operations_append?: Operation[];
  operations_remove?: Operation["op"][];
  queries_patch?: Record<string, Partial<PreparedQuery>>;  // theo query_id
  queries_clone_for_period?: { period: string; id_suffix: string; start: string; end: string }; // compare_period
}

interface DraftPatch {
  report_id?: string;
  summary_text?: string | null;
  checks?: EvidenceBundle["checks"];
  comparisons?: Comparison[];
  rows_patch?: Record<string, Partial<EvidenceRow>>;       // theo campaign_id
  drop_flags?: boolean;                      // bỏ reported_high / reconciled_low / flagged + thresholds
}
```

## Luật của mock engine (`web/lib/mock/engine.ts`)

1. **Header giả lập:** đọc user hiện tại (cookie `demo_user`) → `role`, `domains` từ `users.json`. Không có user → `401`.
2. **Role:** endpoint sai role → `403` (vd `manager` gọi `/plan`). `manager` mở ticket người khác → `404`.
3. **`POST /tickets`** (manager): validate `question` 1–2000 ký tự (sai → `422`). Chọn kịch bản: từ khóa `[demo] …` → khớp `match` → mặc định `uc03-happy`.
   Dựng plan (áp `plan_ref` + `plan_patch`), tạo `Ticket` với status:
   `plan` → `awaiting_plan_approval` · `needs_clarification` → `needs_clarification` · `unsupported` → `unsupported`. Gắn `error` khi có.
   Trễ giả `NEXT_PUBLIC_MOCK_LATENCY_MS` (mặc định 800 ms) để thấy spinner.
4. **`POST /tickets/{id}/clarification`** (manager): ticket không ở `needs_clarification` → `409`; `choice` ngoài `error.suggestions` → `422`.
   Hợp lệ → chạy lại bước 3 với kịch bản `next_by_choice[choice]`.
5. **RBAC** ở `GET /plan`, `POST /plan/decision`, `POST /report/decision`: `denied = plan.domains − user.domains`.
   Khác rỗng → `403` + `ApiError{code: "forbidden", message: "Bạn chưa được cấp quyền domain …", denied_domains}`, **không đổi** ticket, ghi `audit[]` (mảng trong bộ nhớ).
   `GET /tickets`, `GET /tickets/{id}` với analyst thiếu quyền: vẫn trả `ticket`, nhưng `plan = draft_report = null`.
6. **`POST /plan/decision`**:
   - `revision` ≠ plan hiện tại → `409`. Ticket không ở `awaiting_plan_approval` / `failed` → `409`.
   - `approve`: ticket `failed` → `409`; plan `too_broad` → `409`; plan `awaiting_variant_approval` mà `confirmed_variants` thiếu `query_id` có `kind = variant` → `422`.
     Hợp lệ → plan `approved`, chạy `execution`: `ok` → `awaiting_report_review` + `draft_report` · `source_error` / `grain_error` → `failed` + `error`.
   - `revise` (cần `feedback`, rỗng → `422`). Mô phỏng Planner thật bằng từ khóa (khớp nguyên từ, giữ dấu):
     - có từ ngoài phạm vi (`xóa`, `delete`, `update`, `thời tiết`, `lương`…) → `422` `Error{code: "unsupported", message}`;
     - dưới 3 từ → `422` `Error{code: "needs_clarification", message, suggestions}` (3 chip gợi ý thu hẹp);
     - hai trường hợp trên: ticket + plan **không đổi**.
     - còn lại: plan cũ `superseded`, plan mới = plan của `revise_to` (hoặc plan hiện tại) với `revision + 1`, ticket về `awaiting_plan_approval`, xóa `error` + draft.
   - `reject` (cần `feedback`): ticket `rejected`, `ticket.feedback = feedback`, plan `rejected`.
7. **`POST /report/decision`**: ticket không ở `awaiting_report_review` → `409`; `revision` ≠ `evidence.plan_revision` → `409`.
   - `approve`: `summary_text` cuối = `edited_summary ?? draft.summary_text`; rỗng → `422`. Tạo `PublishedReport` (copy `rows`, `comparisons`, `thresholds`, `sources`, `approved_by = X-User`, `published_at = now`), ticket `published`.
   - Draft sau Gate 1 approve có `revision = 1`. `report_revision` có gửi mà ≠ `draft.revision` → `409`.
   - `revise` (mô phỏng `regenerate_report` của B, theo thứ tự):
     - `checks.grain ≠ pass` hoặc `checks.number = fail` → `409` (draft không tạo lại được), ticket không đổi;
     - từ khóa trình bày (`ngắn gọn`, `dễ hiểu`, `thuật ngữ`, `bảng`, `trình bày`, `viết lại`, `tóm tắt`…) → draft mới: cùng `evidence`, `report_id` mới, `revision + 1`, lời đổi theo từ khóa, ticket vẫn `awaiting_report_review`;
     - từ khóa đổi dữ liệu (`tháng`, `quý`, `kỳ`, `kênh`, `campaign`, `thêm`, `bỏ`, `so sánh`, `chỉ số`…) hoặc ngoài phạm vi → chạy `revise` Gate 1 ở trên (`requires_replan`): thành công thì bỏ draft, về `awaiting_plan_approval`; `422` thì draft cũ giữ nguyên;
     - còn lại → `422` `Error{code: "needs_clarification", message, suggestions: REPORT_REVISE_SUGGESTIONS}` (3 chip cố định).
   - `reject`: như Gate 1.
8. **Quyền xem** (contract mục 5): trả cho `manager` chỉ `ticket`, `published_report`, `error` (không có `plan`, `draft_report`).
9. **Seed:** khởi động thì dựng 8 ticket từ `seed-tickets.json` bằng cách chạy đồng bộ (không trễ) kịch bản tới `final_status`.
10. **Lưu trữ:** `Map<ticket_id, MockTicket>` ở module scope. Reload trang là mất, seed dựng lại (giống `SessionStore` in-memory).
11. **Giới hạn đã biết:** số liệu không đổi theo kỳ / kênh trong câu hỏi; Revise Gate 1 không thật sự áp góp ý (chỉ tăng revision và thêm "Đã áp dụng góp ý: …" vào `summary`); Revise Gate 2 chỉ đổi lời theo từ khóa, số giữ nguyên. Backend `PLANNER_LLM=stub` khác mock: bỏ qua feedback, revise 2 cổng luôn `200` (Gate 2 giữ nguyên `report_id` + lời, chỉ tăng `revision`).
