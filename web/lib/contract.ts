/**
 * MeshQuery AI — kiểu dữ liệu phía frontend (bản 19/11).
 *
 * - Bản TypeScript của docs/api_contract.md (mục 3–5). Contract .md là NGUỒN CHUẨN:
 *   lệch thì sửa file này theo contract, rồi `npm run sync:contract` để copy sang web/lib/contract.ts.
 * - Backend (FastAPI/Pydantic) trả JSON snake_case đúng các shape dưới đây.
 * - Mock trong ./mocks/*.json tuân theo file này.
 * - Luồng và UI: ../state-machine.md, ../../wireframe-ui-flow/wireframe.md.
 */

/* ───────────────────────── Domain & người dùng (contract mục 1) ───────────────────────── */

export type DomainId = "marketing" | "sales";

export const DOMAINS: Record<DomainId, { label: string; tables: string[] }> = {
  marketing: { label: "Marketing", tables: ["marketing.ad_spend", "marketing.campaigns"] },
  sales: { label: "Sales", tables: ["sales.orders", "sales.refunds", "sales.order_attribution"] },
};

export type Role = "manager" | "analyst";

/** User giả lập (MOCK login). Chọn user = gửi header `X-Role` + `X-User`. Không có endpoint /me. */
export interface DemoUser {
  id: string; // = X-User: "mgr_01" | "ana_all" | "ana_mkt"
  role: Role; // = X-Role
  label: string; // "Manager", "Analyst · Marketing, Sales"
  domains: DomainId[]; // domain được cấp (chỉ analyst; manager = [])
}

/* ───────────────────────── Request (contract mục 4) ───────────────────────── */

export type Grain = "week" | "month";
export type Priority = "normal" | "high";

export interface TicketCreate {
  question: string; // 1–2000 ký tự
  grain?: Grain; // mặc định "month"
  period_hint?: string | null; // "2026-10" (month) | "2026-W43" (week)
  priority?: Priority; // mặc định "normal"
}

/**
 * POST /tickets/{id}/clarification — gửi `{choice}` (chip / tự gõ, "Chat thêm") hoặc `{confirm: true}` ([Đúng]).
 * `confirm: true` (contract mục 1 #19): dựng plan từ `error.proposal` đã lưu ở server, không gọi LLM, vẫn tính 1 lượt;
 * ticket không có `error.proposal` → 409; gửi kèm `choice` có giá trị → 422.
 */
export interface ClarificationAnswer {
  choice?: string; // ✅ khi confirm = false: chip trong error.suggestions hoặc câu Manager tự gõ (1–2000 ký tự, không ký tự ẩn → sai 422); bỏ trống khi confirm = true
  confirm?: boolean; // mặc định false; true = Manager bấm [Đúng] cho error.proposal; confirm = true mà choice có giá trị → 422
}

export type DecisionAction = "approve" | "revise" | "reject";

/**
 * Gate 1 — POST /tickets/{id}/plan/decision
 * `revise`: 200 → plan `revision + 1` (cũ `superseded`), ticket về awaiting_plan_approval;
 * 422 → body ApiError{code: needs_clarification | unsupported, suggestions}, plan cũ giữ nguyên.
 */
export interface PlanDecision {
  action: DecisionAction;
  revision: number; // = QueryPlan.revision hiện tại, sai → 409
  confirmed_variants?: string[]; // bắt buộc khi plan awaiting_variant_approval + approve; đủ mọi query_id kind=variant, thiếu → 422
  feedback?: string; // bắt buộc khi revise / reject; ≤ 2000 ký tự (FEEDBACK_MAX)
}

/**
 * Gate 2 — POST /tickets/{id}/report/decision
 * `revise`: 200 + awaiting_report_review → draft trình bày lại (`DraftReport.revision + 1`, cùng evidence);
 * 200 + awaiting_plan_approval → feedback đòi đổi dữ liệu, server đã revise plan (draft_report = null);
 * 422 → ApiError (needs_clarification + REPORT_REVISE_SUGGESTIONS, hoặc lỗi Planner như Gate 1), draft cũ giữ nguyên;
 * 409 → lệch revision / report_revision, hoặc draft không tạo lại được (checks.number = fail / grain ≠ pass).
 */
export interface ReportDecision {
  action: DecisionAction;
  revision: number; // revision của plan đã sinh DraftReport (= evidence.plan_revision)
  report_revision?: number; // = DraftReport.revision; có gửi mà lệch → 409, không gửi thì bỏ qua. Chỉ gửi khi draft có `revision`
  feedback?: string; // bắt buộc khi revise / reject; ≤ 2000 ký tự (FEEDBACK_MAX)
  edited_summary?: string; // sửa lời diễn giải; không sửa được số; 1–8000 ký tự (EDITED_SUMMARY_MAX)
  insight_review?: InsightReview;
}

export type InsightReview =
  | { action: "edit"; insight_id: string; text: string; next_analysis: string | null; claim_refs: string[] }
  | { action: "verify"; insight_id: string; reason?: string | null; content_hash: string; evidence_refs: string[] }
  | { action: "remove"; insight_id?: string | null }
  | { action: "regenerate" };

export interface PublishedInsight {
  insight_id: string;
  text: string;
  next_analysis?: string | null;
  claim_refs: string[];
  operands?: { claim_ref: string; subject: string; metric: string; periods: string[] }[];
}

export interface DraftInsight extends PublishedInsight {
  verdict: "supported" | "uncertain" | "unsupported";
  content_hash: string;
  report_revision: number;
  review_status: "pending" | "verified";
  /**
   * Biên nhận xác minh. PR #153 chỉ xuất bản nhận định có biên nhận khớp bản nháp.
   * Các trường snapshot có thể vắng trong dữ liệu frontend cũ.
   */
  verification?: {
    verified_by: string;
    verified_at: string;
    reason?: string | null;
    evidence_id?: string;
    evidence_refs?: string[];
    report_revision?: number;
    content_hash?: string;
  } | null;
}

export interface InsightEvidence {
  report_revision: number;
  evidence_id: string;
  verified_claims: Record<string, {
    operation: string;
    relation: string;
    expected?: { value?: string; state: string };
    result_unit?: string;
    operands: Array<{ subject: string; metric: string; periods: string[]; measure?: { value?: string; state: string }; unit: string }>;
  }>;
}

/* ───────────────────────── Trạng thái (contract mục 3) ───────────────────────── */

export type TicketStatus =
  | "needs_clarification"
  | "unsupported"
  | "awaiting_plan_approval"
  | "awaiting_report_review"
  | "published"
  | "rejected"
  | "failed";

export type PlanStatus =
  | "awaiting_approval"
  | "awaiting_variant_approval"
  | "too_broad"
  | "approved"
  | "rejected"
  | "superseded";

/* ───────────────────────── Response (contract mục 5) ───────────────────────── */

/** Response chung của /tickets* và 2 decision. Field theo quyền xem (contract mục 5). */
export interface TicketView {
  ticket: Ticket;
  plan?: QueryPlan | null; // chỉ analyst (đủ quyền domain)
  draft_report?: DraftReport | null; // chỉ analyst (đủ quyền), khi awaiting_report_review
  published_report?: PublishedReport | null; // khi published
  error?: ApiError | null;
  clarifications?: string[]; // câu Manager đã trả lời ở /clarification, theo thứ tự (gõ tay đúng ý 1 nút thì ghi chữ của nút); mọi role (backend luôn gửi, [] nếu chưa có)
  insight_gate?: InsightGate | null; // chỉ analyst khi draft có business_insights; blocking > 0 → approve 422
  report_context?: ReportContext | null; // khi có báo cáo (nháp hoặc đã gửi)
  previous_report?: PublishedReport | null; // chỉ analyst ở Gate 2: câu đã được duyệt trước đó nhưng số đã đổi
}

/** Phần Analyst đã đổi so với kế hoạch đầu tiên. threshold = ngưỡng cờ ROAS hoặc mức lọc; ranking = lấy mấy cái, từ đầu nào. */
export type AnalystChange = "channels" | "period" | "metric" | "grain" | "threshold" | "ranking";

/** Báo cáo nói về phạm vi nào và vì sao (backend src/models/report_context.py). */
/** Khoảng đã hỏi dài hơn 1 báo cáo chứa được: chỉ lấy `kept` kỳ trọn gần nhất trong `periods` kỳ. `end` = ngày đầu tiên không tính. */
export interface AskedRange {
  start: string;
  end: string;
  grain: "week" | "month";
  periods: number;
  kept: number;
}

export interface ReportContext {
  channels: string[] | null; // chỉ tính các kênh này; null = mọi kênh
  exclude_channels: string[] | null;
  changed_by_analyst: AnalystChange[];
  asked_channels?: string[] | null; // như channels, nhưng của kế hoạch đầu tiên (trước khi Analyst sửa)
  asked_exclude_channels?: string[] | null;
  asked_range?: AskedRange | null; // có = báo cáo chỉ có các kỳ gần nhất của khoảng đã hỏi
  rechecked_at: string | null; // câu đã duyệt trước đó: lúc app chạy lại SQL và ra đúng số cũ
}

/** Gate 2: đếm nhận định; còn `blocking` (chưa xác minh / unsupported) thì không publish được. */
export interface InsightGate {
  total: number;
  publishable: number;
  blocking: number;
}

export interface Ticket {
  ticket_id: string; // uuid = LangGraph thread_id
  created_by: string; // X-User của manager
  question: string;
  status: TicketStatus;
  priority?: Priority; // ⚠ chưa có trong contract mục 5 › Ticket, cần A bổ sung để sắp hàng đợi (state-machine.md mục 5)
  assigned_analyst?: string | null; // demo: null
  feedback?: string | null; // chỉ khi status = rejected
  created_at: string; // ISO-8601
  updated_at: string;
}

export interface QueryPlan {
  status: PlanStatus;
  revision: number; // ≥ 1, tăng mỗi lần revise
  domains: DomainId[];
  metrics: string[];
  operations: Operation[];
  params: PlanParams;
  summary: string;
  queries: PreparedQuery[]; // 1 phần tử / domain × kỳ
  asked_range?: AskedRange | null; // vắng = lấy đủ khoảng đã hỏi
}

/** Số tiền Manager đưa vào, KHÔNG có trong dữ liệu. `note` = chữ Manager gọi số đó ("ngân sách dự phòng"). */
export interface ManagerAmount {
  op: "add" | "subtract";
  amount: DecimalString;
  note?: string | null;
}

export type Operation =
  | { op: "aggregate"; args: { by: string[] } }
  | { op: "join"; args: { on: string[]; how: "left" } }
  | { op: "ratio"; args: { name: string; num: string; den: string } }
  | { op: "flag_roas_gap"; args: Record<string, never> }
  | { op: "compare_period"; args: { base: string; target: string; metrics: string[]; scope?: "channel" } }
  // INT-02 (PR #55–#66): op cuối của plan; số do code backend tính, `summary_text` render tất định.
  // `scope: "channel"` ở 4 op kia: mỗi dòng báo cáo là 1 kênh ("kênh nào tốn nhất", "so từng kênh"); vắng = từng campaign.
  // `adjustment`: số tiền Manager tự cộng / trừ vào số tổng ("trừ đi 20 triệu dự phòng"), code đọc từ câu hỏi; chỉ khi scope = "total", chỉ số tiền
  | { op: "query_metric"; args: { metric: MetricName; scope: "total" | "campaign" | "channel"; adjustment?: ManagerAmount } }
  | { op: "rank_metric"; args: { metric: MetricName; limit: number; direction: "desc" | "asc"; scope?: "channel" } } // limit 1–100
  | { op: "filter_metric"; args: { metric: MetricName; operator: FilterOperator; value: DecimalString; unit: MetricUnit; scope?: "channel" } }
  | { op: "trend_analysis"; args: { metric: MetricName; periods: string[]; scope?: "channel" } }; // 2–12 kỳ tăng dần, khớp query.period

/** Op cuối của 4 capability INT-02: báo cáo dùng `metric_table` / `trend_table`, `evidence.rows = []`. */
export type MetricOp = "query_metric" | "rank_metric" | "filter_metric" | "trend_analysis";
export const METRIC_OPS: readonly MetricOp[] = ["query_metric", "rank_metric", "filter_metric", "trend_analysis"];

export type MetricName = "ad_spend" | "attributed_revenue" | "reconciled_revenue" | "reported_roas" | "reconciled_roas";
export type MetricUnit = "VND" | "ratio"; // ratio = ROAS ("lần")
export type FilterOperator = "gt" | "gte" | "lt" | "lte" | "eq";
/**
 * Số thập phân dạng chuỗi (Python `Decimal` → JSON), vd "300000000", "4.50". Giữ đúng chữ số để khớp
 * `summary_text`; FE parse bằng `Number()` chỉ để hiển thị / vẽ, không tính lại số.
 */
export type DecimalString = string;

export interface PlanParams {
  grain: Grain;
  period_start: string; // YYYY-MM-DD, nửa mở [start, end)
  period_end: string;
  compare_start?: string; // chỉ khi có compare_period
  compare_end?: string;
  channels?: string[] | null; // null = mọi kênh
  // PR #40: kênh lấy = `channels` (null = mọi kênh) TRỪ `exclude_channels`. null = không loại kênh nào.
  // Vd "bỏ qua facebook" → channels: null, exclude_channels: ["facebook"].
  exclude_channels?: string[] | null;
  attribution: "linear";
  low_ratio?: number; // (0, 1], chỉ khi có flag_roas_gap; mặc định 0.7
  currency: string; // "VND"
}

export type QueryKind = "template" | "variant";

export interface PreparedQuery {
  query_id: string; // "q_mkt_1"
  domain: DomainId;
  period: string; // "2026-10" | "2026-W43"
  source: "postgres";
  template_id: string;
  template_version: number;
  kind: QueryKind;
  sql: string; // SQL cuối cùng sẽ chạy, Analyst xem được
  diff_from_template: string | null; // unified diff, bắt buộc khi variant
  variant_reason: string | null; // bắt buộc khi variant
  est_cost: { rows_scanned: number };
}

export interface DomainResult {
  query_id: string;
  domain: DomainId;
  status: "ok" | "source_error";
  columns: string[];
  rows: unknown[][]; // rows[i][j] ứng với columns[j]
  elapsed_ms: number;
}

export interface EvidenceRow {
  period: string;
  campaign_id: string;
  campaign_name: string;
  channel: string;
  ad_spend: number;
  attributed_revenue: number;
  reconciled_revenue: number; // COALESCE 0 khi không có đơn
  reported_roas: number | null; // null chỉ khi ad_spend = 0
  reconciled_roas: number | null;
  reported_high?: boolean; // chỉ khi plan có flag_roas_gap
  reconciled_low?: boolean;
  flagged?: boolean;
  currency: string;
}

export interface Comparison {
  campaign_id: string;
  metric: string; // "reconciled_roas"
  base_period: string;
  target_period: string;
  base_value: number | null;
  target_value: number | null;
  diff: number | null; // target − base, tính bằng code
}

export interface Threshold {
  reported_roas_median: number;
  low_ratio: number;
  campaigns_with_spend: number;
}

export type CheckResult = "pass" | "fail";

export interface EvidenceBundle {
  plan_revision: number;
  domain_results: DomainResult[];
  rows: EvidenceRow[]; // [] khi grain_error
  comparisons?: Comparison[];
  thresholds?: Record<string, Threshold>; // key = period
  checks: { grain: CheckResult; number: CheckResult | "skipped" };
  metric_table?: MetricTable | null; // query_metric / rank_metric / filter_metric (PR #63–#65); null / vắng với plan khác + ticket cũ
  trend_table?: TrendTable | null; // trend_analysis (PR #66)
}

/** 1 dòng = 1 campaign. `value` null khi ROAS có spend = 0. `campaign_name` / `channel` null khi metric chỉ Sales. */
export interface MetricRow {
  campaign_id: string;
  campaign_name?: string | null;
  channel?: string | null;
  value: DecimalString | null;
}

/**
 * Bảng 1 metric theo campaign của 1 kỳ. Thứ tự `rows` do backend quyết định, FE giữ nguyên:
 * query_metric theo `campaign_id` · rank_metric theo hạng · filter_metric `value` giảm dần.
 */
export interface MetricTable {
  metric: MetricName;
  period: string;
  unit: MetricUnit;
  rows: MetricRow[];
  group?: "campaign" | "channel"; // vắng = campaign. "channel" (hỏi "từng kênh"): 1 dòng = 1 kênh, campaign_id = mã kênh, campaign_name = tên kênh
  total?: DecimalString | null; // số chung của cả bảng khi hỏi 1 con số (query_metric scope "total"); ROAS không cộng từ rows được
  adjustment?: (ManagerAmount & { result: DecimalString }) | null; // số tiền Manager đưa vào; result = total ± amount, là câu trả lời
}

/** `values[i]` ứng với `TrendTable.periods[i]`; null = campaign không có dòng kỳ đó (không nội suy). */
export interface TrendRow {
  campaign_id: string;
  campaign_name?: string | null;
  channel?: string | null;
  values: (DecimalString | null)[];
}

export interface TrendTable {
  metric: MetricName;
  unit: MetricUnit;
  periods: string[]; // tăng dần
  rows: TrendRow[]; // theo campaign_id
  group?: "campaign" | "channel"; // như MetricTable.group
  totals: (DecimalString | null)[]; // tổng mỗi kỳ (ROAS = Σ doanh thu / Σ spend); kỳ rỗng → null
}

/** #144/#148: metadata only; chart IDs/kinds come from the backend allowlist. */
export type ChartKind = "kpi" | "hbar" | "hbar_grouped" | "column" | "column_grouped" | "diverging_bar" | "line" | "donut" | "histogram" | "table";
export type ChartIntent = "single_value" | "ranking" | "comparison" | "change_over_time" | "part_to_whole" | "distribution" | "correlation" | "deviation" | "lookup";
export interface ChartChoice {
  id: string;
  kind: ChartKind;
  intent: ChartIntent;
  source: "llm" | "fallback";
}

export interface DraftReport {
  report_id: string; // đổi mỗi lần Gate 2 revise trình bày lại (stub giữ nguyên)
  revision?: number; // ≥ 1, tách khỏi plan_revision: draft mới sau Gate 1 = 1, mỗi lần Gate 2 revise + 1. Vắng ở backend trước PR #31 → FE không gửi report_revision (backend cũ trả 422 extra_forbidden)
  summary_text: string | null; // null khi checks.number = fail
  evidence: EvidenceBundle;
  chart_choice?: ChartChoice | null; // ticket cũ / DASHBOARD_LLM=false → null hoặc vắng
  business_insights?: { evidence_id: string; insights: DraftInsight[] } | null;
}

export interface SourceRef {
  domain: DomainId;
  tables: string[];
  metric_definition: string;
  template_id: string;
}

export interface PublishedReport {
  report_id: string;
  summary_text: string;
  rows: EvidenceRow[]; // đóng băng
  comparisons?: Comparison[];
  thresholds?: Record<string, Threshold>;
  metric_table?: MetricTable | null; // đóng băng từ evidence; report publish trước PR #63 → null / vắng
  trend_table?: TrendTable | null; // đóng băng từ evidence (PR #66)
  chart_choice?: ChartChoice | null; // đóng băng từ draft đã duyệt ở Gate 2, không gọi LLM khi Manager đọc
  sources: SourceRef[]; // không có sql
  approved_by: string;
  published_at: string;
  business_insights?: PublishedInsight[] | null;
}

/* ───────────────────────── Lỗi (contract mục 5 › Error) ───────────────────────── */

export type ErrorCode =
  | "needs_clarification"
  | "unsupported"
  | "write_not_allowed"
  | "forbidden"
  | "too_broad"
  | "source_error"
  | "grain_error";

/** `Error` trong contract (đổi tên để không trùng `Error` của JS). Vừa nằm trong TicketView.error, vừa là body HTTP 403. */
export interface ApiError {
  code: ErrorCode | string; // string: FastAPI có thể trả mã khác cho 401/404/409/422/500
  message: string; // tiếng Việt, hiện thẳng lên UI
  suggestions?: string[]; // needs_clarification, too_broad; body 422 khi revise Gate 1: cả needs_clarification lẫn unsupported
  proposal?: Proposal | null; // chỉ needs_clarification khi LLM điền đủ slot nhưng guard không kiểm được (mục 1 #19); có thì message = proposal.interpretation; thiếu slot / chặn cứng → null. Body 422 revise 2 cổng không bao giờ mang proposal
  denied_domains?: DomainId[]; // chỉ forbidden (HTTP 403)
}

/**
 * Cách hiểu đề xuất cho Manager bấm [Đúng] / [Chat thêm] (contract mục 1 #19, issue #120).
 * Có `proposal` vẫn kèm `suggestions`; UI ưu tiên 2 nút [Đúng] (gửi `{confirm: true}`) / [Chat thêm] (gửi `{choice}`).
 */
export interface Proposal {
  /**
   * Câu tiếng Việt code sinh từ `slots` theo template (không lấy lời LLM) → luôn khớp plan sẽ dựng.
   * Template: "Ý bạn là: <nhãn metric> <kỳ>, <phạm vi kênh>?", vd "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?"
   */
  interpretation: string;
  slots: ProposalSlots;
}

/** Cùng nghĩa với field cùng tên ở QueryPlan / PlanParams. Server lưu proposal theo ticket; `confirm: true` dựng plan từ bản đã lưu này. */
export interface ProposalSlots {
  metric: string; // vd "reconciled_roas"
  period: string; // theo grain: "2026-10" | "2026-W43" | "Q3/2026"
  channels: string[] | null; // null = mọi kênh
  exclude_channels: string[] | null; // null = không loại kênh nào
}

/** Chip cố định backend trả trong 422 `needs_clarification` khi Gate 2 revise với feedback mơ hồ. */
export const REPORT_REVISE_SUGGESTIONS = [
  "Viết ngắn gọn hơn",
  "Dùng ngôn ngữ dễ hiểu, ít thuật ngữ",
  "Trình bày dạng bảng",
] as const;

export interface HealthResponse {
  status: "ok";
}

/* ───────────────────────── Hằng số dùng chung ───────────────────────── */

export const QUESTION_MAX = 2000;
/** Trần backend (LLM10): `feedback` / `choice` ≤ 2000, `edited_summary` ≤ 8000; vượt → 422 Pydantic. */
export const FEEDBACK_MAX = 2000;
export const EDITED_SUMMARY_MAX = 8000;
export const DEFAULT_GRAIN: Grain = "month";
export const DEFAULT_LOW_RATIO = 0.7;

/** Màn Analyst mở theo Ticket.status (ui-flow mục 1). */
export const GATE_BY_STATUS: Partial<Record<TicketStatus, "A1" | "A2">> = {
  awaiting_plan_approval: "A1",
  failed: "A1",
  awaiting_report_review: "A2",
};
