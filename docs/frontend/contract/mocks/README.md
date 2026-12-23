# Mock data cho frontend (bản 19/11 — ticket + 2 Gate)

Dùng để dựng UI khi backend chưa theo contract mới. Mọi shape tuân theo [../types.ts](../types.ts) (= [api_contract.md](../../../api_contract.md) mục 3–5).
Số liệu là placeholder của contract mục 6.1, **chờ C chốt seed**. Khi đổi sang API thật (`NEXT_PUBLIC_USE_MOCK=0`), component không phải sửa vì vẫn nhận `TicketView`.

## File

| File | Nội dung |
|---|---|
| `users.json` | 3 user giả lập (contract mục 1 › User mock): **mgr_01** (Manager), **ana_all** (Analyst, Marketing + Sales), **ana_mkt** (Analyst, chỉ Marketing) |
| `seed-tickets.json` | 8 ticket có sẵn, đủ mọi `Ticket.status`, để mở app là thấy hàng đợi và danh sách M1 |
| `campaign-months.json` | **Bảng số duy nhất**: campaign × tháng 08–11/2026 (chi phí, doanh thu nền tảng báo, doanh thu đối soát, doanh thu đối soát của đơn từ 500k). Mọi báo cáo tính từ bảng này |
| `scenarios/*.json` | 20 kịch bản (bảng dưới): plan mẫu + lời / checks / lỗi. Số trong đó là bản **tháng 10/2026**, `web/tests/mock-months.test.ts` kiểm là khớp bảng số |

## Kịch bản

| `id` | Kích hoạt bằng câu hỏi chứa (không dấu, lowercase) | Sau `POST /tickets` | Sau Gate 1 approve | Màn test |
|---|---|---|---|---|
| `uc03-happy` | "reported roas cao", "uc03" (**mặc định** nếu không khớp gì) | `awaiting_plan_approval`, plan `awaiting_approval` (2 Mẫu) | `awaiting_report_review` → Gate 2 approve → `published` | M1 → A1 → A2 → M2 |
| `variant-min-order` | "500k", "tro len" | plan `awaiting_variant_approval` (`q_sales_1` Biến thể) | như trên, không có cờ | A1 (MVP3) |
| `compare-period` | "so voi thang 9", hoặc câu ROAS nêu đúng 2 tháng | plan `awaiting_approval`, 4 query Mẫu + `compare_period` | Draft có `comparisons` | A1, A2, M2 |
| `clarify` | "dao nay", "the nao" và câu **chưa nêu tháng** | `needs_clarification` + 2 chip | — | M1 |
| `clarify-missing-period` | "roas bao cao bao nhieu" ("ROAS báo cáo bao nhiêu?") | `needs_clarification` thiếu kỳ (#133), message "Cần làm rõ yêu cầu phân tích.", `proposal = null`, 3 chip chỉ mang giá trị kỳ ("Tháng 11/2026"…), chip → `uc03-happy` | — | M1 |
| `clarify-missing-metric` | "thang 10/2026 the nao" ("Tháng 10/2026 thế nào?") | `needs_clarification` thiếu chỉ số (#133), message "Cần làm rõ yêu cầu phân tích.", `proposal = null`, 5 chip "Dùng …." ; chi phí → `metric-query`, còn lại → `uc03-happy` | — | M1 |
| `unsupported` | "bat dong san", "ton kho" | `unsupported` | — | M1 |
| `write-not-allowed` | "xoa", "delete", "update" | `unsupported`, `error.code = write_not_allowed` | — | M1 |
| `too-broad` | "tu dau nam", "ca nam" | plan `too_broad` + `error.suggestions` | (Approve bị chặn) | A1 |
| `source-error` | `[demo] source` | như `uc03-happy` | `failed` (`source_error`) | A1 |
| `grain-error` | `[demo] grain` | như `uc03-happy` | `failed` (`grain_error`) | A1 |
| `number-check-failed` | `[demo] number` | như `uc03-happy` | Draft `summary_text = null`, `checks.number = fail` | A2 |
| `uc03-insights` | Fixture nhận định dùng tự động cho `uc03-happy` sau Gate 1 | như `uc03-happy` | 4 nhận định gắn với số liệu UC03 tháng 10 (mục 12) | A2, M2 |
| `compare-period-single` | "chi phi quang cao thang 10 so voi thang 9", "so sanh ky chi marketing" | plan chỉ Marketing, 2 query (1 / kỳ) + `compare_period` (PR #52) | Draft `rows = []`, **không** `comparisons`, lời template, `checks.number = skipped` (backend `RawReportBuilder` chưa tính chênh lệch) | A1, A2, M2 |
| `metric-trend` | "xu huong", "3 thang gan nhat" | plan Marketing, op `trend_analysis` 08 → 10/2026, 3 query (1 / kỳ) | Draft `rows = []` + `trend_table` (có kỳ `null`); lời khóa sửa | A1, A2, M2 |
| `metric-rank` | "top 3", "xep hang" | plan 2 domain, op `rank_metric` (top 3 Reconciled ROAS, desc) | Draft `rows = []` + `metric_table` theo hạng; lời khóa sửa | A1, A2, M2 |
| `metric-filter` | "loc chien dich", "chien dich co chi phi" | plan Marketing, op `filter_metric` (`ad_spend` ≥ 250.000.000 VND) | Draft `rows = []` + `metric_table` giảm dần; lời khóa sửa | A1, A2, M2 |
| `metric-query` | "tong chi phi quang cao", "chi phi quang cao thang" | plan Marketing, op `query_metric` (`ad_spend`, scope `total`) | Draft `rows = []` + `metric_table` theo `campaign_id`; lời khóa sửa | A1, A2, M2 |

Từ khóa có "thang 10" khớp mọi tháng: "tháng 9 so với tháng 8" cũng vào `compare-period`.

`compare-period-single` đứng trước `metric-*` khi so khớp (câu "chi phí quảng cáo tháng 10 so với tháng 9" chứa từ khóa của `metric-query`). 4 kịch bản `metric-*` (INT-02, PR #62–#66) đứng trước `variant-min-order` khi so khớp (câu lọc ngưỡng hay có "trở lên"). 2 kịch bản thiếu slot (#133) đứng sau `clarify-proposal`, trước `clarify` (câu "tháng 10/2026 thế nào" chứa "the nao"). Gate 2 trả `422 invalid_request` nếu `edited_summary` khác bản render của `query_metric`, `rank_metric`, `filter_metric` hoặc `trend_analysis`.

**RBAC không phải kịch bản riêng:** đăng nhập `ana_mkt` rồi mở bất kỳ ticket nào có `sales` trong `plan.domains` → `403`.

Để thử #144, duyệt Gate 1 cho “Xu hướng chi phí quảng cáo 3 tháng gần nhất” (`metric-trend`) để thấy đường tổng đứng đầu, nhãn “AI gợi ý”. Với “Tổng chi phí quảng cáo tháng 10/2026” (`metric-query`), Gate 2 hiện thanh theo campaign và nhãn “Theo rule”. Duyệt Gate 2 để Manager thấy cùng biểu đồ chính.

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
  insight_evidence?: {                       // Business Insights: catalog claim đã kiểm, trả ở GET /report/insights/evidence
    evidence_id: string;
    verified_claims: InsightEvidence["verified_claims"];
  };
}

interface PlanPatch {
  status?: PlanStatus;
  params?: Partial<PlanParams>;              // null = xóa field
  summary?: string;
  operations_append?: Operation[];
  operations_remove?: Operation["op"][];
  queries_patch?: Record<string, Partial<PreparedQuery>>;  // theo query_id
  queries_clone_for_period?: ClonePeriod | ClonePeriod[]; // 1 object: compare_period · mảng: trend_analysis (query sắp theo kỳ)
  domains?: DomainId[];                      // INT-02 đơn domain: bỏ luôn query của domain khác
  metrics?: string[];
  operations?: Operation[];                  // thay cả chuỗi op (chạy trước operations_remove / _append)
}

interface ClonePeriod { period: string; id_suffix: string; start: string; end: string } // thay ngày trong SQL của plan gốc

interface DraftPatch {
  report_id?: string;
  summary_text?: string | null;
  checks?: EvidenceBundle["checks"];
  comparisons?: Comparison[];
  rows_patch?: Record<string, Partial<EvidenceRow>>;       // theo campaign_id
  drop_flags?: boolean;                      // bỏ reported_high / reconciled_low / flagged + thresholds
  rows?: EvidenceRow[];                      // INT-02: []
  metric_table?: MetricTable;                // INT-02 query / rank / filter
  trend_table?: TrendTable;                  // INT-02 trend
  domain_results?: DomainResult[];           // thay toàn bộ (trend: 1 kết quả / kỳ)
  domains_keep?: DomainId[];                 // giữ domain_results của các domain này
  business_insights?: { evidence_id: string; insights: DraftInsight[] }; // issue #146
}
```

## Luật của mock engine (`web/lib/mock/engine.ts`)

1. **Header giả lập:** đọc user hiện tại (cookie `demo_user`) → `role`, `domains` từ `users.json`. Không có user → `401`.
2. **Role:** endpoint sai role → `403` (vd `manager` gọi `/plan`). `manager` mở ticket người khác → `404`.
3. **`POST /tickets`** (manager): validate `question` 1–2000 ký tự (sai → `422`). Chọn kịch bản: từ khóa `[demo] …` → khớp `match` → mặc định `uc03-happy`.
   Dựng plan (áp `plan_ref` + `plan_patch`), tạo `Ticket` với status:
   `plan` → `awaiting_plan_approval` · `needs_clarification` → `needs_clarification` · `unsupported` → `unsupported`. Gắn `error` khi có.
   **Tháng trong câu** (`web/lib/mock/run-plan.ts`): plan mẫu là tháng 10/2026. Câu nêu tháng khác ("tháng 9", "T9", "09/2026", "quý 3") → plan, SQL, số và lời đều là tháng đó, số lấy từ `campaign-months.json`. Không nêu tháng → tháng 10. Tháng ngoài 08–11/2026, hoặc báo cáo 1 kỳ mà câu nêu nhiều tháng → `needs_clarification`, không bao giờ trả số của tháng khác.
   Trễ giả `NEXT_PUBLIC_MOCK_LATENCY_MS` (mặc định 800 ms) để thấy spinner.
4. **`POST /tickets/{id}/clarification`** (manager): ticket không ở `needs_clarification` → `409`; `choice` rỗng / > 2000 ký tự / có ký tự ẩn → `422`. `choice` là chip trong `error.suggestions` **hoặc** câu Manager tự gõ.
   Hợp lệ → chạy lại bước 3: chip → kịch bản `next_by_choice[choice]`; câu tự gõ → chọn kịch bản theo `match` như bước 3 (vd "dạo này" → lại `needs_clarification` với chip mới). Tháng đã nêu ở câu trước vẫn được nhớ; câu mới nêu tháng khác thì lấy tháng mới.
5. **RBAC** ở `GET /plan`, `POST /plan/decision`, `POST /report/decision`: `denied = plan.domains − user.domains`.
   Khác rỗng → `403` + `ApiError{code: "forbidden", message: "Bạn chưa được cấp quyền domain …", denied_domains}`, **không đổi** ticket, ghi `audit[]` (mảng trong bộ nhớ).
   `GET /tickets`, `GET /tickets/{id}` với analyst thiếu quyền: vẫn trả `ticket`, nhưng `plan = draft_report = null`.
6. **`POST /plan/decision`**:
   - `revision` ≠ plan hiện tại → `409`. Ticket không ở `awaiting_plan_approval` / `failed` → `409`.
   - `approve`: ticket `failed` → `409`; plan `too_broad` → `409`; plan `awaiting_variant_approval` mà `confirmed_variants` thiếu `query_id` có `kind = variant` → `422`.
     Hợp lệ → plan `approved`, chạy `execution`: `ok` → `awaiting_report_review` + `draft_report` · `source_error` / `grain_error` → `failed` + `error`.
   - `revise` (cần `feedback`, rỗng → `422`). Mô phỏng Planner thật bằng từ khóa (khớp nguyên từ, giữ dấu):
     - có từ ngoài phạm vi (`xóa`, `delete`, `update`, `thời tiết`, `lương`…) → `422` `Error{code: "unsupported", message, suggestions}`;
     - dưới 3 từ và không có chữ số → `422` `Error{code: "needs_clarification", message, suggestions}`;
     - hai trường hợp trên: ticket + plan **không đổi**; `suggestions` = 4 câu mẫu (plan UC03 thêm `low_ratio = 0.8`).
     - còn lại: plan cũ `superseded`, plan mới = plan của `revise_to` (hoặc plan hiện tại) với `revision + 1`, ticket về `awaiting_plan_approval`, xóa `error` + draft. Góp ý nêu tháng → plan mới chạy tháng đó; tháng ngoài vùng dữ liệu → `422`, ticket + plan không đổi.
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
10. **Lưu trữ:** `localStorage` khóa `meshquery_mock_store_v1` = `{version, tickets, audit}`, dùng chung giữa các tab. `version` là dấu vân tay của bảng số + seed + báo cáo mẫu: sửa một trong ba thì lần tải trang sau, ticket trong trình duyệt được tính lại từ câu hỏi. Ticket có số không đổi thì giữ nguyên (lời Analyst đã sửa, nhận định đã duyệt). Làm lại từ đầu: nút reset ở Dev Panel.
11. **Giới hạn đã biết:** chỉ đọc **tháng** trong câu hỏi; kênh, chỉ số, tuần nêu trong câu bị bỏ qua, "tháng này" / "tháng trước" đứng một mình → tháng 10; Revise Gate 1 chỉ áp góp ý về tháng (góp ý khác: tăng revision và thêm "Đã áp dụng góp ý: …" vào `summary`); Revise Gate 2 chỉ đổi lời theo từ khóa, số giữ nguyên. Backend `PLANNER_LLM=stub` khác mock: bỏ qua feedback, revise 2 cổng luôn `200` (Gate 2 giữ nguyên `report_id` + lời, chỉ tăng `revision`).

12. **Business Insights** (issue #146, backend PR #153; logic mock ở `web/lib/mock/insights.ts`). Ticket `uc03-happy` **của tháng 10/2026** nhận fixture `uc03-insights` sau Gate 1 (nhận định mẫu chỉ viết cho tháng 10). Mock bỏ key `business_insights` khi kịch bản thiếu fixture phù hợp hoặc Dev Panel đang giả lập hết lượt AI. Các ticket đã có trong trình duyệt vẫn dùng bản nháp đã lưu, tới khi dữ liệu mock đổi (mục 10).
    - **Dữ liệu:** 4 nhận định (`report_revision = 1`, `content_hash` = sha256 thật của JSON `{claim_refs, next_analysis, text}` sort khóa, không khoảng trắng, giữ Unicode):

      | # | `verdict` | `review_status` | Nội dung (rút gọn) | Claim |
      |---|---|---|---|---|
      | 1 | `supported` | `pending` | TikTok Awareness: Reported 6,5 → Reconciled 2,6, chênh 3,9; dưới ngưỡng 0,7 × 6,5 = 4,55 → bị gắn cờ | roas_gap, threshold lt, cờ = true |
      | 2 | `uncertain` | `pending` | FB Q4 Retarget: Reported 6,0 > trung vị 5,5 nhưng Reconciled 4,5 ≥ 0,7 × 6,0 = 4,2 → không gắn cờ | uc03_condition × 2, cờ = false |
      | 3 | `uncertain` | `pending` | Cân nhắc dời ngân sách TikTok Awareness sang FB Q4 Retarget (Reconciled 4,5 so với 2,6) | roas_gap TikTok, uc03_condition FB |
      | 4 | `unsupported` | `pending` | "Mọi campaign có Reported ROAS trên trung vị 5,5 đều bị gắn cờ" — sai vì FB Q4 Retarget 6,0 không bị gắn cờ | uc03_condition × 2, cờ FB = false |

      `insight_evidence` có 10 claim (`ac1_…`, `evidence_id = ev1_…`), operand `{kind, metric, subject = campaign_id | campaigns_with_spend, subject_kind, periods, unit, measure, numerator?, denominator?, decision?}`, số là chuỗi decimal như backend (`mode="json"`).
    - **`GET /tickets/{id}/report/insights/evidence`** (analyst, RBAC như `/plan`): ticket không ở `awaiting_report_review` hoặc draft không có insight → `409 conflict` "Ticket chưa có Business Insights chờ duyệt."; trả `{report_revision, evidence_id, verified_claims}`.
    - **Draft có `business_insights`:** mọi `POST /report/decision` thiếu `report_revision` → `422 invalid_request` "Business Insights yêu cầu report_revision.".
    - **`insight_review`** (validator Pydantic, `422 validation`, ticket không đổi): chỉ đi với `action = "revise"` + `report_revision`, không kèm `edited_summary`; `regenerate` bắt buộc `feedback`; các action khác **không** cần `feedback`. Field: `text` / `next_analysis` 1–8000 không trắng, `claim_refs` / `evidence_refs` 1–32 (claim_refs không trùng, không trắng), `insight_id` ≤ 80, `content_hash` 64 hex, `reason` 1–2000.
    - Ticket luôn giữ `awaiting_report_review`. `insight_id` lạ → `422` "Business Insight không thuộc bản nháp này.".
      - `verify`: item phải khớp snapshot (`insight_id`, `report_revision`, `content_hash`), `content_hash` + tập `evidence_refs` phải đúng của item, item `unsupported` → `422`. **Không tăng `revision`**; item thành `verified` với biên nhận `{verified_by, verified_at, reason, evidence_id, evidence_refs, report_revision, content_hash}`.
      - `edit` / `remove` (có `insight_id` = bỏ 1, không có = bỏ hết) / `regenerate`: draft `revision + 1`, **mọi** item gắn lại revision mới: hash tính lại, `review_status = pending`, xóa xác minh, giữ `insight_id` và `verdict`. `edit` đổi nội dung thì `verdict` tính lại (UC03 → `uncertain`; chỉ câu "X chiếm N% chi phí … của tập báo cáo" sai số mới thành `unsupported`); `claim_refs` ngoài catalog → `422`.
      - `regenerate` dùng lại bằng chứng hiện tại và giữ nguyên kế hoạch, lời diễn giải. Mock tạo nhận định mới từ fixture. Hết lượt → `429`, không có kết quả → `502`.
    - **Revise trình bày thường** (không `insight_review`) trên draft có insight: như mục 7, đồng thời gắn insight sang revision mới (xóa mọi xác minh).
    - **Approve:** `edited_summary` đi qua bước kiểm tra lời diễn giải theo loại báo cáo. Chỉ xuất bản nhận định đã xác minh đúng snapshot và có verdict hợp lệ, gồm `{insight_id, text, next_analysis, claim_refs, operands}`. Nếu không có nhận định đủ điều kiện thì vẫn duyệt báo cáo và bỏ key `business_insights`.
    - **Quyền xem:** Manager thấy `published_report.business_insights`; Analyst thiếu domain thấy `business_insights = null`.
    - **Lưu trữ:** draft / report nằm trong `localStorage` (`meshquery_mock_store_v1`). Để thử luồng, tạo ticket UC03 bằng câu hỏi về campaign có Reported ROAS cao và Reconciled ROAS thấp **trong tháng 10**, duyệt Gate 1, rồi mở tab Nhận định ở Gate 2.
