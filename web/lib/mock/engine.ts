/**
 * Mock engine — luật trong docs/frontend/contract/mocks/README.md.
 * Mô phỏng FastAPI /api/v1/tickets* (state ở "server" = Map trong module).
 */
import type {
  ApiError,
  ClarificationAnswer,
  DemoUser,
  DomainId,
  DraftReport,
  EvidenceRow,
  InsightEvidence,
  Operation,
  PlanDecision,
  PreparedQuery,
  PublishedInsight,
  PublishedReport,
  QueryPlan,
  ReportDecision,
  SourceRef,
  Ticket,
  TicketCreate,
  TicketStatus,
  TicketView,
} from "../contract";
import { DOMAINS, EDITED_SUMMARY_MAX, FEEDBACK_MAX, QUESTION_MAX, REPORT_REVISE_SUGGESTIONS } from "../contract";
import { ApiRequestError, RATE_LIMITED_MESSAGE, VALIDATION_CODE, formatValidationDetail } from "../api-error";
import { normalizeVi } from "../format";
import {
  type InsightCatalog,
  type MockInsight,
  type MockInsights,
  bindInsights,
  checkInsight,
  insightContentHash,
  insightVerdict,
  publishInsights,
  validateInsightReview,
} from "./insights";
import seedJson from "./data/seed-tickets.json";
import uc03 from "./data/scenarios/uc03-happy.json";
import variant from "./data/scenarios/variant-min-order.json";
import compare from "./data/scenarios/compare-period.json";
import clarify from "./data/scenarios/clarify.json";
import clarifyProposal from "./data/scenarios/clarify-proposal.json";
import clarifyMissingPeriod from "./data/scenarios/clarify-missing-period.json";
import clarifyMissingMetric from "./data/scenarios/clarify-missing-metric.json";
import unsupported from "./data/scenarios/unsupported.json";
import writeNotAllowed from "./data/scenarios/write-not-allowed.json";
import tooBroad from "./data/scenarios/too-broad.json";
import sourceError from "./data/scenarios/source-error.json";
import grainError from "./data/scenarios/grain-error.json";
import numberFail from "./data/scenarios/number-check-failed.json";
import metricNoSummary from "./data/scenarios/metric-no-summary.json";
import metricQuery from "./data/scenarios/metric-query.json";
import metricRank from "./data/scenarios/metric-rank.json";
import metricFilter from "./data/scenarios/metric-filter.json";
import metricTrend from "./data/scenarios/metric-trend.json";
import compareSingle from "./data/scenarios/compare-period-single.json";
import uc03Insights from "./data/scenarios/uc03-insights.json";

/* ───────────── Kịch bản ───────────── */

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any;
interface Scenario {
  id: string;
  match: string[];
  planner: {
    outcome: "plan" | "needs_clarification" | "unsupported";
    plan?: Json;
    plan_ref?: string;
    plan_patch?: Json;
    error?: ApiError;
    next_by_choice?: Record<string, string>;
    /** needs_clarification có `error.proposal`: kịch bản plan khi Manager bấm [Đúng] (`{confirm: true}`); params vá theo `proposal.slots`. */
    confirm_to?: string;
  };
  execution?: {
    outcome: "ok" | "source_error" | "grain_error";
    draft_report?: Json;
    draft_ref?: string;
    draft_patch?: Json;
    error?: ApiError;
  };
  sources?: SourceRef[];
  sources_ref?: string;
  revise_to?: string;
  /** Business Insights (issue #146): catalog claim đã kiểm cho draft của kịch bản → GET /report/insights/evidence. */
  insight_evidence?: InsightCatalog;
}

/** Thứ tự = độ ưu tiên khi so khớp từ khóa. */
const ORDERED: Scenario[] = [
  writeNotAllowed,
  sourceError,
  grainError,
  numberFail,
  // Giữ id cho các ticket mock cũ; nhận định UC03 mới được sinh sau Gate 1.
  uc03Insights,
  // Trước INT-02: câu demo có thể chứa từ khóa của metric-query (issue #77).
  metricNoSummary,
  // So sánh kỳ đơn domain (PR #52) trước INT-02: "chi phí quảng cáo tháng 10 so với tháng 9" chứa từ khóa của metric-query.
  compareSingle,
  // INT-02 trước variant: câu lọc ngưỡng có thể chứa "trở lên" (từ khóa của variant-min-order).
  metricTrend,
  metricRank,
  metricFilter,
  metricQuery,
  variant,
  compare,
  tooBroad,
  // Có proposal (mục 1 #19) trước clarify thường.
  clarifyProposal,
  // Thiếu slot (issue #133) trước clarify thường: "tháng 10/2026 thế nào" chứa "the nao" (từ khóa của clarify).
  clarifyMissingPeriod,
  clarifyMissingMetric,
  clarify,
  unsupported,
  uc03,
] as Scenario[];
const SCENARIOS = new Map(ORDERED.map((s) => [s.id, s]));
export const SCENARIO_IDS = ORDERED.map((s) => s.id);
const DEFAULT_SCENARIO = "uc03-happy";
const insightScenario = (id: string) => sc(id === DEFAULT_SCENARIO ? uc03Insights.id : id);

const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));

function sc(id: string): Scenario {
  const s = SCENARIOS.get(id);
  if (!s) throw new Error(`Kịch bản mock không tồn tại: ${id}`);
  return s;
}

export function pickScenario(question: string): string {
  const q = normalizeVi(question);
  for (const s of ORDERED) {
    if (s.match.some((m) => q.includes(normalizeVi(m)))) return s.id;
  }
  return DEFAULT_SCENARIO;
}

function buildPlan(id: string): QueryPlan {
  const s = sc(id);
  const base: QueryPlan = s.planner.plan ? clone(s.planner.plan) : buildPlan(s.planner.plan_ref!);
  const p = s.planner.plan_patch;
  if (!p) return base;
  // Kỳ của plan gốc trước khi vá params: clone kỳ phía dưới thay đúng ngày trong SQL gốc.
  const origStart = base.params.period_start;
  const origEnd = base.params.period_end;
  if (p.status) base.status = p.status;
  if (p.summary) base.summary = p.summary;
  if (p.params) {
    for (const [k, v] of Object.entries(p.params)) {
      if (v === null) delete (base.params as Json)[k];
      else (base.params as Json)[k] = v;
    }
  }
  // INT-02: plan đơn domain / thay cả chuỗi op (query_metric, rank_metric…) → query của domain bị bỏ cũng bỏ.
  if (p.domains) {
    base.domains = p.domains;
    base.queries = base.queries.filter((q) => p.domains.includes(q.domain));
  }
  if (p.metrics) base.metrics = p.metrics;
  if (p.operations) base.operations = clone(p.operations as Operation[]);
  if (p.operations_remove) base.operations = base.operations.filter((o) => !p.operations_remove.includes(o.op));
  if (p.operations_append) base.operations = [...base.operations, ...(p.operations_append as Operation[])];
  if (p.queries_patch) {
    base.queries = base.queries.map((q) => (p.queries_patch[q.query_id] ? { ...q, ...p.queries_patch[q.query_id] } : q));
  }
  if (p.queries_clone_for_period) {
    // 1 object (compare_period) hoặc mảng (trend_analysis: nhiều kỳ).
    const list: { period: string; id_suffix: string; start: string; end: string }[] = [p.queries_clone_for_period].flat();
    const originals = base.queries;
    const clones: PreparedQuery[] = list.flatMap((c) =>
      originals.map((q) => ({
        ...q,
        query_id: q.query_id.replace(/_\d+$/, c.id_suffix),
        period: c.period,
        sql: q.sql.replaceAll(origStart, c.start).replaceAll(origEnd, c.end),
      })),
    );
    base.queries = [...originals, ...clones];
    if (Array.isArray(p.queries_clone_for_period)) {
      base.queries.sort((a, b) => a.period.localeCompare(b.period) || a.domain.localeCompare(b.domain));
    }
  }
  return base;
}

function buildDraft(id: string): DraftReport {
  const ex = sc(id).execution!;
  const base: DraftReport = ex.draft_report ? clone(ex.draft_report) : buildDraft(ex.draft_ref!);
  const p = ex.draft_patch;
  if (!p) return base;
  if (p.report_id) base.report_id = p.report_id;
  if ("chart_choice" in p) base.chart_choice = p.chart_choice;
  if ("summary_text" in p) base.summary_text = p.summary_text;
  if (p.checks) base.evidence.checks = p.checks;
  if (p.comparisons) base.evidence.comparisons = p.comparisons;
  // INT-02: bảng metric / trend thay rows ROAS (rows = []), domain_results theo plan.
  if (p.rows) base.evidence.rows = p.rows;
  if (p.metric_table) base.evidence.metric_table = p.metric_table;
  if (p.trend_table) base.evidence.trend_table = p.trend_table;
  if (p.domain_results) base.evidence.domain_results = p.domain_results;
  if (p.domains_keep) base.evidence.domain_results = base.evidence.domain_results.filter((d) => p.domains_keep.includes(d.domain));
  if (p.rows_patch) {
    base.evidence.rows = base.evidence.rows.map((r: EvidenceRow) =>
      p.rows_patch[r.campaign_id] ? { ...r, ...p.rows_patch[r.campaign_id] } : r,
    );
  }
  if (p.drop_flags) {
    base.evidence.rows = base.evidence.rows.map(({ reported_high, reconciled_low, flagged, ...r }: EvidenceRow) => {
      void reported_high;
      void reconciled_low;
      void flagged;
      return r;
    });
    delete base.evidence.thresholds;
  }
  return base;
}

function buildSources(id: string): SourceRef[] {
  const s = sc(id);
  return s.sources ? clone(s.sources) : buildSources(s.sources_ref ?? DEFAULT_SCENARIO);
}

/* ───────────── Store ───────────── */

interface MockTicket {
  ticket: Ticket;
  scenario: string;
  plan: QueryPlan | null;
  draft: DraftReport | null;
  published: PublishedReport | null;
  error: ApiError | null;
  /** Câu Manager đã gửi ở /clarification, theo thứ tự. Optional: store cũ trong localStorage chưa có field này. */
  clarifications?: string[];
}

export interface AuditEntry {
  at: string;
  user: string;
  ticket_id: string;
  action: string;
  detail?: string;
}

const store = new Map<string, MockTicket>();
export const audit: AuditEntry[] = [];
let now = () => new Date().toISOString();
export function setClock(fn: () => string) {
  now = fn;
}

const uuid = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `t-${Date.now()}-${Math.random().toString(16).slice(2)}`;

/** Như backend (`MAX_CLARIFICATIONS`): lượt /clarification thứ 4 → 409, không gọi LLM. */
const MAX_CLARIFICATIONS = 3;
const CLARIFICATION_LIMIT_MESSAGE = `Đã làm rõ ${MAX_CLARIFICATIONS} lần, hãy tạo ticket mới với câu hỏi đầy đủ`;

function err(status: number, code: string, message: string, extra?: Partial<ApiError>): never {
  throw new ApiRequestError(status, { code, message, ...extra });
}

/**
 * Như Pydantic của backend (LLM10 + LLM01): quá dài hoặc có ký tự ẩn / điều khiển (Unicode Cf/Cc trừ tab,
 * xuống dòng) → 422 trước mọi bước khác. Message dựng bằng chính formatter của httpApi để 2 chế độ hiện giống nhau.
 */
const HIDDEN_CHAR = /[\p{Cc}\p{Cf}]/u;
const ALLOWED_CONTROL = new Set(["\t", "\n", "\r"]);

function validateText(field: string, value: string | null | undefined, max: number) {
  if (value == null) return;
  if (value.length > max) {
    err(422, VALIDATION_CODE, formatValidationDetail([{ type: "string_too_long", loc: ["body", field], ctx: { max_length: max } }])!);
  }
  const bad = [...value].find((c) => !ALLOWED_CONTROL.has(c) && HIDDEN_CHAR.test(c));
  if (bad) {
    const code = bad.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0");
    const msg = `Value error, Văn bản chứa ký tự ẩn / điều khiển không được phép (U+${code})`;
    err(422, VALIDATION_CODE, formatValidationDetail([{ type: "value_error", loc: ["body", field], msg }])!);
  }
}

/** Dev panel: giả lập hết `LLM_DAILY_CAP` → mọi bước gọi LLM (tạo ticket, clarification, revise 2 cổng) trả 429. */
let llmExhausted = false;
function spendLlmCall() {
  if (llmExhausted) err(429, "rate_limited", RATE_LIMITED_MESSAGE);
}

function setStatus(mt: MockTicket, status: TicketStatus) {
  mt.ticket.status = status;
  mt.ticket.updated_at = now();
}

/** Chạy Planner của kịch bản → gắn plan / error, đặt Ticket.status. */
function runPlanner(mt: MockTicket, scenarioId: string, revision = 1) {
  const s = sc(scenarioId);
  mt.scenario = scenarioId;
  mt.draft = null;
  mt.error = s.planner.error ? clone(s.planner.error) : null;
  if (s.planner.outcome === "plan") {
    mt.plan = { ...buildPlan(scenarioId), revision };
    setStatus(mt, "awaiting_plan_approval");
  } else {
    mt.plan = null;
    setStatus(mt, s.planner.outcome);
  }
}

/** Gate 1 approve → chạy execution của kịch bản. */
function runExecution(mt: MockTicket, generateInsights = true) {
  const ex = sc(mt.scenario).execution;
  const plan = mt.plan!;
  plan.status = "approved";
  if (!ex || ex.outcome === "ok") {
    const draft = buildDraft(ex ? mt.scenario : DEFAULT_SCENARIO);
    draft.evidence.plan_revision = plan.revision;
    draft.revision = 1; // draft mới sau Gate 1 approve; Gate 2 revise trình bày lại → + 1
    const scenario = insightScenario(mt.scenario);
    const insights = scenario.execution?.draft_patch?.business_insights as MockInsights | undefined;
    // Claim mẫu của UC03 áp dụng cho tập campaign đầy đủ, gồm cả Facebook và TikTok.
    const { channels, exclude_channels } = plan.params;
    if (generateInsights && !llmExhausted && insights && scenario.insight_evidence && !channels?.length && !exclude_channels?.length) {
      draft.business_insights = bindInsights(insights, draft.report_id, draft.revision, scenario.insight_evidence);
    }
    mt.draft = draft;
    mt.error = null;
    setStatus(mt, "awaiting_report_review");
  } else {
    mt.draft = null;
    mt.error = clone(ex.error!);
    setStatus(mt, "failed");
  }
}

/* ── Revise (mô phỏng API thật của A: PR #30 Gate 1, PR #31 Gate 2) ──
 * Backend thật dùng LLM để hiểu feedback; mock phân loại bằng từ khóa (luật ở mocks/README.md mục 6–7). */

/** Khớp nguyên từ / cụm từ, GIỮ dấu (bỏ dấu thì "kỳ" ≡ "kỹ", "bỏ" khớp cả "bob"). */
const words = (s: string) => ` ${s.toLowerCase().normalize("NFC").replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;
const has = (fb: string, list: string[]) => {
  const n = words(fb);
  return list.some((w) => n.includes(words(w)));
};
/** Feedback ngoài phạm vi (ghi dữ liệu / chủ đề không có trong 2 domain) → Planner trả `unsupported`. */
const OUT_OF_SCOPE = ["xóa", "xoá", "delete", "update", "insert", "drop", "ghi đè", "thời tiết", "nhân sự", "lương"];
/** Gate 2: feedback về cách trình bày → trình bày lại draft. */
const PRESENTATION = ["ngắn gọn", "dễ hiểu", "thuật ngữ", "bảng", "trình bày", "viết lại", "diễn đạt", "giọng văn", "tóm tắt"];
/** Gate 2: feedback đòi đổi dữ liệu → `requires_replan` (server tự revise plan như Gate 1). */
const DATA_CHANGE = ["tháng", "quý", "tuần", "năm", "kỳ", "kênh", "campaign", "thêm", "bỏ", "so sánh", "ngưỡng", "chỉ số", "dữ liệu", "doanh thu"];
/** Chip của 422 khi revise Gate 1, khớp `PLAN_REVISE_EXAMPLES` / `UC03_REVISE_EXAMPLES` của backend. */
const PLAN_REVISE_SUGGESTIONS = ["Chỉ lấy TikTok", "Loại thêm Facebook", "Không loại Facebook nữa", "Đổi kỳ sang 2026-09"];
const UC03_REVISE_SUGGESTIONS = ["low_ratio = 0.8"];

/**
 * Gate 1 revise (cũng dùng cho Gate 2 `requires_replan`). Feedback mơ hồ / ngoài phạm vi → 422 body `Error`,
 * ticket + plan cũ KHÔNG đổi; chỉ Gate 1 kèm chip mẫu. Hợp lệ → plan `revision + 1`, về awaiting_plan_approval, xóa error / draft.
 */
function revise(mt: MockTicket, feedback: string, gate: 1 | 2) {
  spendLlmCall();
  const old = mt.plan!;
  const uc03 = old.operations.some((o) => o.op === "flag_roas_gap");
  const extra = gate === 1 ? { suggestions: [...PLAN_REVISE_SUGGESTIONS, ...(uc03 ? UC03_REVISE_SUGGESTIONS : [])] } : undefined;
  if (has(feedback, OUT_OF_SCOPE))
    err(422, "unsupported", "Góp ý yêu cầu thao tác hoặc dữ liệu ngoài phạm vi hỗ trợ (chỉ đọc Marketing + Sales).", extra);
  // Có số thì đủ rõ dù ngắn, vd "Ngưỡng 80%".
  if (feedback.split(/\s+/).filter(Boolean).length < 3 && !/\d/.test(feedback))
    err(422, "needs_clarification", "Góp ý chưa đủ rõ để sửa kế hoạch. Hãy nêu kỳ, kênh hoặc chỉ số cần đổi.", extra);
  const next = sc(mt.scenario).revise_to ?? mt.scenario;
  runPlanner(mt, next, old.revision + 1);
  if (mt.plan) mt.plan.summary = `${mt.plan.summary} (Đã áp dụng góp ý: "${feedback}")`;
}

/** Mock "trình bày lại": đổi lời theo từ khóa, số liệu (evidence) giữ nguyên. */
function representSummary(d: DraftReport, feedback: string): string {
  const base = d.summary_text ?? "";
  if (has(feedback, ["dạng bảng", "bảng"])) {
    const lines = d.evidence.rows.map(
      (r) => `${r.campaign_name} (${r.channel}) | ${r.reported_roas ?? "—"} | ${r.reconciled_roas ?? "—"}${r.flagged ? " ⚑" : ""}`,
    );
    return ["Campaign | Reported ROAS | Reconciled ROAS", ...lines].join("\n");
  }
  if (has(feedback, ["ngắn gọn", "tóm tắt"])) return base.split(/(?<=\.)\s/)[0] ?? base;
  if (has(feedback, ["dễ hiểu", "thuật ngữ"]))
    return base.replaceAll("Reconciled ROAS", "ROAS sau đối soát").replaceAll("Reported ROAS", "ROAS nền tảng tự báo");
  return `${base} (Đã trình bày lại theo góp ý: "${feedback}")`;
}

/** Plan INT-02: lời tóm tắt phải đúng bản render tất định → không sửa tay được (backend `LOCKED_SUMMARY_OPS`, PR #81). */
const LOCKED_SUMMARY_OPS = new Set(["query_metric", "rank_metric", "filter_metric", "trend_analysis"]);

/** Message 409 khi draft không tạo lại được, khớp backend develop (PR #81): INT-02 chỉ gợi ý từ chối. */
function cannotRegenerateMessage(plan: QueryPlan | null): string {
  const lastOp = plan?.operations.at(-1)?.op;
  return lastOp && LOCKED_SUMMARY_OPS.has(lastOp)
    ? "Báo cáo này không tạo lại được và lời tóm tắt cố định theo số liệu; hãy từ chối báo cáo"
    : "Báo cáo này không tạo lại được; hãy sửa lời qua edited_summary hoặc từ chối báo cáo";
}

/** Gate 2 revise: trình bày lại (draft revision + 1) · đổi dữ liệu → revise plan · mơ hồ → 422 + 3 chip cố định. */
function reviseReport(mt: MockTicket, feedback: string) {
  const d = mt.draft!;
  const { grain, number } = d.evidence.checks;
  if (grain !== "pass" || number === "fail") err(409, "conflict", cannotRegenerateMessage(mt.plan));
  spendLlmCall();
  if (has(feedback, PRESENTATION)) {
    // Bằng chứng giữ nguyên: gắn insight sang revision mới và xóa các biên nhận cũ.
    const insights = draftInsights(d);
    const next: DraftReport = { ...clone(d), report_id: `rp_${uuid().slice(0, 8)}`, revision: (d.revision ?? 1) + 1, summary_text: representSummary(d, feedback) };
    const catalog = insightScenario(mt.scenario).insight_evidence;
    if (insights) {
      if (catalog) next.business_insights = bindInsights(insights, next.report_id, next.revision!, catalog);
      else delete next.business_insights;
    }
    mt.draft = next;
    mt.ticket.updated_at = now();
    return;
  }
  if (has(feedback, DATA_CHANGE) || has(feedback, OUT_OF_SCOPE)) {
    revise(mt, feedback, 2); // 422 thì ticket + draft cũ giữ nguyên (revise ném lỗi trước khi đổi gì)
    return;
  }
  err(422, "needs_clarification", "Nêu rõ cách trình bày hoặc nội dung diễn giải cần chỉnh.", {
    suggestions: [...REPORT_REVISE_SUGGESTIONS],
  });
}

/* ── Business Insights (issue #146) — mô phỏng `_review_insights` / `_publish_insights` / `insight_evidence` của backend ── */

const draftInsights = (d: DraftReport) => (d.business_insights ?? null) as MockInsights | null;
const planPeriods = (mt: MockTicket) => [...new Set((mt.plan?.queries ?? []).map((q) => q.period))].sort();

/** `_insight_catalog`: catalog của kịch bản phải khớp bản nháp. */
function insightCatalog(mt: MockTicket, d: DraftReport): InsightCatalog {
  const catalog = insightScenario(mt.scenario).insight_evidence;
  if (!catalog) err(422, "invalid_request", "Bằng chứng Business Insights không còn hợp lệ.");
  if (d.business_insights && d.business_insights.evidence_id !== catalog.evidence_id)
    err(422, "invalid_request", "Evidence ID của Business Insights không khớp bản nháp.");
  return catalog;
}

/** PR #153 tạo lại nhận định trên cùng bản dữ liệu, giữ nguyên lời diễn giải và kế hoạch. */
function regenerateInsights(mt: MockTicket, catalog: InsightCatalog): MockInsight[] {
  spendLlmCall();
  const fresh = insightScenario(mt.scenario).execution?.draft_patch?.business_insights as MockInsights | undefined;
  if (!fresh?.insights.length)
    err(502, "report_regeneration_error", "Không tạo lại được báo cáo, vui lòng thử lại.");
  if (fresh.evidence_id !== catalog.evidence_id) err(422, "invalid_request", "Evidence ID của insight tạo lại không khớp bản nháp.");
  return fresh.insights.map(({ text, next_analysis, claim_refs }): MockInsight => ({
    insight_id: "", // bind cấp id mới theo report_id / revision / index
    text,
    next_analysis: next_analysis ?? null,
    claim_refs,
    verdict: insightVerdict({ text, next_analysis, claim_refs }, catalog, planPeriods(mt)),
    content_hash: "",
    report_revision: 0,
    review_status: "pending",
    verification: null,
  }));
}

/**
 * Gate 2 revise + `insight_review`. Ticket giữ `awaiting_report_review`.
 * verify: KHÔNG tăng revision, chỉ gắn biên nhận cho 1 item. edit / remove / regenerate: draft `revision + 1`,
 * mọi item gắn lại revision mới (hash tính lại, review_status = pending, xóa xác minh). Lỗi → 422, draft không đổi.
 */
function reviewInsights(mt: MockTicket, user: DemoUser, body: ReportDecision) {
  const action = body.insight_review!;
  const d = mt.draft!;
  const insights = draftInsights(d);
  if (!insights) err(422, "invalid_request", "Bản nháp không có Business Insights.");
  const rev = d.revision ?? 1;
  const items = [...insights.insights];
  const targetId = "insight_id" in action ? (action.insight_id ?? undefined) : undefined;
  const catalog = insightCatalog(mt, d);
  const target = items.find((i) => i.insight_id === targetId);
  if (targetId != null && !target) err(422, "invalid_request", "Business Insight không thuộc bản nháp này.");
  const periods = planPeriods(mt);

  if (action.action === "verify") {
    checkInsight(target!, rev, catalog);
    const refs = new Set(action.evidence_refs);
    if (
      target!.content_hash !== action.content_hash ||
      refs.size !== new Set(target!.claim_refs).size ||
      !target!.claim_refs.every((r) => refs.has(r)) ||
      action.evidence_refs.length !== target!.claim_refs.length
    )
      err(422, "invalid_request", "Xác minh phải dùng đúng nội dung và claim refs của insight.");
    if (target!.verdict === "unsupported" || insightVerdict(target!, catalog, periods) === "unsupported")
      err(422, "invalid_request", "Không thể xác minh insight có mâu thuẫn đã xác định.");
    items[items.indexOf(target!)] = {
      ...target!,
      review_status: "verified",
      verification: {
        verified_by: user.id,
        verified_at: now(),
        reason: action.reason != null ? action.reason.trim() : null,
        evidence_id: catalog.evidence_id,
        evidence_refs: [...action.evidence_refs],
        report_revision: rev,
        content_hash: action.content_hash,
      },
    };
    mt.draft = { ...d, business_insights: { ...insights, insights: items } };
    mt.ticket.updated_at = now();
    return;
  }

  const nextRev = rev + 1;
  let next = items;
  if (action.action === "remove") {
    next = target ? items.filter((i) => i !== target) : [];
  } else if (action.action === "edit") {
    if (action.claim_refs.some((ref) => !(ref in catalog.verified_claims)))
      err(422, "invalid_request", "Claim refs của Business Insight không khớp bằng chứng.");
    const content = { text: action.text, next_analysis: action.next_analysis ?? null, claim_refs: [...action.claim_refs] };
    // Giữ verdict máy khi nội dung không đổi; đổi nội dung → tính lại (UC03 không có claim tỷ trọng → luôn "uncertain").
    const verdict = insightContentHash(content) === target!.content_hash ? target!.verdict : insightVerdict(content, catalog, periods);
    next = items.map((i) => (i === target ? { ...i, ...content, verdict } : i));
  } else {
    next = regenerateInsights(mt, catalog);
  }
  const bound = bindInsights({ evidence_id: catalog.evidence_id, insights: next }, d.report_id, nextRev, catalog);
  mt.draft = { ...d, revision: nextRev, business_insights: bound };
  mt.ticket.updated_at = now();
}

function reject(mt: MockTicket, feedback: string) {
  if (mt.plan) mt.plan.status = "rejected";
  mt.ticket.feedback = feedback;
  mt.error = null;
  setStatus(mt, "rejected");
}

/** Chuẩn hóa số trong lời: "2,6" / "2.60" / "1.234.000" (VND) → "2.6" / "1234000". */
function numbersIn(text: string): string[] {
  return (text.match(/\d+(?:[.,]\d+)*/g) ?? []).map((raw) => {
    const thousands = /^\d{1,3}([.,]\d{3})+$/.test(raw) && (raw.match(/[.,]/g) ?? []).length > 1;
    const n = Number(thousands ? raw.replace(/[.,]/g, "") : raw.replace(",", "."));
    return Number.isFinite(n) ? String(n) : raw;
  });
}

/**
 * Bản rút gọn của grounding Gate 2 (backend PR #48 / #50): mọi số trong `edited_summary` phải có trong lời gốc,
 * kỳ, hoặc một ô số của evidence (kể cả làm tròn 1–2 chữ số). Lệch → 422 `invalid_request`, ticket không đổi.
 * Backend kiểm chặt hơn (theo campaign / metric / kỳ); mock chỉ đủ để demo luồng lỗi trên UI.
 */
function checkEditedSummaryGrounding(d: DraftReport, edited: string) {
  // INT-02 (PR #58, #64–#66): lời render tất định → chỉ nhận đúng y bản render (bỏ khoảng trắng 2 đầu).
  if (d.evidence.metric_table || d.evidence.trend_table) {
    if (edited.trim() !== (d.summary_text ?? "").trim())
      err(422, "invalid_request", "Lời tóm tắt đã sửa phải đúng bản lời hệ thống render từ bảng số");
    return;
  }
  const allowed = new Set<string>(numbersIn(d.summary_text ?? ""));
  const addNum = (v: unknown) => {
    if (typeof v !== "number" || !Number.isFinite(v)) return;
    for (const s of [String(v), v.toFixed(1), v.toFixed(2), String(Math.round(v))]) allowed.add(String(Number(s)));
  };
  for (const r of d.evidence.rows) {
    numbersIn(r.period).forEach((s) => allowed.add(s));
    Object.values(r).forEach(addNum);
  }
  for (const c of d.evidence.comparisons ?? []) Object.values(c).forEach(addNum);
  for (const [period, t] of Object.entries(d.evidence.thresholds ?? {})) {
    numbersIn(period).forEach((s) => allowed.add(s));
    Object.values(t).forEach(addNum);
  }
  for (const res of d.evidence.domain_results) res.rows.flat().forEach(addNum);
  const bad = numbersIn(edited).filter((s) => !allowed.has(s));
  if (bad.length)
    err(422, "invalid_request", `Số ${[...new Set(bad)].join(", ")} trong lời tóm tắt đã sửa không có trong số liệu báo cáo`);
}

function publish(mt: MockTicket, user: DemoUser, summary: string, insights?: PublishedInsight[]) {
  const d = mt.draft!;
  mt.published = {
    report_id: d.report_id,
    summary_text: summary,
    rows: clone(d.evidence.rows),
    ...(d.evidence.comparisons ? { comparisons: clone(d.evidence.comparisons) } : {}),
    ...(d.evidence.thresholds ? { thresholds: clone(d.evidence.thresholds) } : {}),
    ...(d.evidence.metric_table ? { metric_table: clone(d.evidence.metric_table) } : {}),
    ...(d.evidence.trend_table ? { trend_table: clone(d.evidence.trend_table) } : {}),
    ...(d.chart_choice !== undefined ? { chart_choice: d.chart_choice } : {}),
    sources: buildSources(mt.scenario),
    approved_by: user.id,
    published_at: now(),
    // PR #153 bỏ key khi không có nhận định được xuất bản.
    ...(insights !== undefined ? { business_insights: insights } : {}),
  };
  setStatus(mt, "published");
}

/* ───────────── Seed ───────────── */

interface Seed {
  ticket_id: string;
  created_by: string;
  question: string;
  scenario: string;
  final_status: TicketStatus;
  priority?: "normal" | "high";
  created_at: string;
  approved_by?: string;
  feedback?: string;
}

/* Store dùng chung giữa các tab qua localStorage (demo Manager tab 1 + Analyst tab 2). */
const LS_KEY = "meshquery_mock_store_v1";
let lastRaw: string | null = null;

function persist() {
  if (typeof window === "undefined") return;
  try {
    lastRaw = JSON.stringify({ tickets: [...store.values()], audit });
    localStorage.setItem(LS_KEY, lastRaw);
  } catch {}
}

/** Đọc lại store nếu tab khác vừa ghi. Gọi đầu mỗi endpoint. */
function sync() {
  if (typeof window === "undefined") return;
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw || raw === lastRaw) return;
    const data = JSON.parse(raw) as { tickets: MockTicket[]; audit: AuditEntry[] };
    store.clear();
    for (const mt of data.tickets) store.set(mt.ticket.ticket_id, mt);
    audit.length = 0;
    audit.push(...data.audit);
    lastRaw = raw;
  } catch {}
}

export function resetStore() {
  seedStore();
  persist();
}

function seedStore() {
  store.clear();
  audit.length = 0;
  for (const s of seedJson as Seed[]) {
    const mt: MockTicket = {
      ticket: {
        ticket_id: s.ticket_id,
        created_by: s.created_by,
        question: s.question,
        status: "awaiting_plan_approval",
        priority: s.priority ?? "normal",
        assigned_analyst: null,
        feedback: null,
        created_at: s.created_at,
        updated_at: s.created_at,
      },
      scenario: s.scenario,
      plan: null,
      draft: null,
      published: null,
      error: null,
    };
    runPlanner(mt, s.scenario);
    if (s.final_status === "awaiting_report_review" || s.final_status === "failed" || s.final_status === "published") {
      runExecution(mt, false);
    }
    if (s.final_status === "published") {
      publish(mt, { id: s.approved_by ?? "ana_all", role: "analyst", label: "", domains: [] }, mt.draft!.summary_text ?? "");
      mt.published!.published_at = s.created_at;
    }
    if (s.final_status === "rejected") reject(mt, s.feedback ?? "");
    mt.ticket.updated_at = s.created_at;
    store.set(s.ticket_id, mt);
  }
}

// Khởi động: có store của tab khác thì dùng, không thì dựng seed.
seedStore();
if (typeof window !== "undefined") {
  try {
    if (localStorage.getItem(LS_KEY)) sync();
    else persist();
  } catch {}
}

/* ───────────── Quyền ───────────── */

function requireUser(user: DemoUser | null): DemoUser {
  if (!user) err(401, "unauthorized", "Thiếu hoặc sai X-Role / X-User. Hãy chọn user giả lập.");
  return user;
}

function requireRole(user: DemoUser, role: DemoUser["role"]) {
  if (user.role !== role) err(403, "wrong_role", "Bạn không có quyền thực hiện thao tác này.");
}

function getOwned(user: DemoUser, id: string): MockTicket {
  const mt = store.get(id);
  if (!mt) err(404, "not_found", "Không tìm thấy ticket.");
  if (user.role === "manager" && mt.ticket.created_by !== user.id) err(404, "not_found", "Không tìm thấy ticket.");
  return mt;
}

function deniedDomains(user: DemoUser, mt: MockTicket): DomainId[] {
  const domains = mt.plan?.domains ?? [];
  return domains.filter((d) => !user.domains.includes(d));
}

/** RBAC theo X-User (contract #15). Thiếu quyền → 403, ticket không đổi, ghi audit. */
function checkRbac(user: DemoUser, mt: MockTicket, action: string) {
  const denied = deniedDomains(user, mt);
  if (denied.length) {
    audit.push({ at: now(), user: user.id, ticket_id: mt.ticket.ticket_id, action: "403", detail: `${action}: thiếu ${denied.join(", ")}` });
    const labels = denied.map((d) => DOMAINS[d].label).join(", ");
    err(403, "forbidden", `Bạn chưa được cấp quyền domain ${labels}. Ticket vẫn trong hàng đợi cho Analyst khác.`, {
      denied_domains: denied,
    });
  }
}

/** Chỗ DUY NHẤT lọc field theo quyền xem (contract mục 5). */
function viewFor(user: DemoUser, mt: MockTicket): TicketView {
  const ticket = clone(mt.ticket);
  // Chữ Manager gõ, không lộ SQL / số → mọi role đều thấy (kể cả Analyst thiếu domain).
  const clarifications = [...(mt.clarifications ?? [])];
  if (user.role === "manager") {
    const showError = ticket.status === "needs_clarification" || ticket.status === "unsupported";
    return {
      ticket,
      plan: null,
      draft_report: null,
      published_report: mt.published ? clone(mt.published) : null,
      error: showError && mt.error ? clone(mt.error) : null,
      clarifications,
    };
  }
  const allowed = deniedDomains(user, mt).length === 0;
  const published = mt.published ? clone(mt.published) : null;
  // Như backend `view`: Analyst thiếu domain thấy báo cáo đã publish nhưng không thấy Business Insights.
  if (published && !allowed && published.business_insights) published.business_insights = null;
  return {
    ticket,
    plan: allowed && mt.plan ? clone(mt.plan) : null,
    draft_report: allowed && mt.draft && ticket.status === "awaiting_report_review" ? clone(mt.draft) : null,
    published_report: published,
    error: mt.error ? clone(mt.error) : null,
    clarifications,
  };
}

/* ── Xác nhận đề xuất (contract mục 1 #19) ── */

/** Lượt làm rõ cuối (đã đủ MAX_CLARIFICATIONS) không bao giờ trả proposal: [Đúng] lúc đó luôn 409 → chỉ hỏi lại chung. */
function dropProposalOnLastRound(mt: MockTicket) {
  if (mt.ticket.status !== "needs_clarification" || !mt.error?.proposal) return;
  if ((mt.clarifications ?? []).length < MAX_CLARIFICATIONS) return;
  mt.error = {
    ...mt.error,
    proposal: null,
    message: "Câu hỏi vẫn chưa đủ rõ. Hãy nêu chỉ số, kỳ và kênh cần xem.",
  };
}

/**
 * `{confirm: true}`: dựng plan từ proposal đã lưu (không lấy slot từ body), KHÔNG gọi LLM (không tốn lượt AI, không 429),
 * vẫn tính 1 lượt, ghi "Xác nhận: <interpretation>". Không có proposal → 409; câu ghép quá dài → 422, ticket không đổi.
 */
function confirmProposal(user: DemoUser, mt: MockTicket): TicketView {
  const proposal = mt.error?.proposal;
  if (!proposal) err(409, "conflict", "Ticket không có đề xuất để xác nhận.");
  const line = `Xác nhận: ${proposal.interpretation}`;
  const joined = [mt.ticket.question, ...(mt.clarifications ?? []), line].join("\n");
  if (joined.length > QUESTION_MAX) err(422, "invalid_request", "Câu hỏi sau khi ghép các lượt làm rõ quá dài, hãy tạo ticket mới với câu hỏi gọn hơn.");
  const target = sc(mt.scenario).planner.confirm_to ?? DEFAULT_SCENARIO;
  runPlanner(mt, target);
  // Vá params theo slot (mock: chỉ kênh; số liệu draft vẫn của kịch bản đích).
  if (mt.plan) {
    const { channels, exclude_channels } = proposal.slots;
    mt.plan.params = { ...mt.plan.params, channels, exclude_channels };
    mt.plan.summary = `${mt.plan.summary} (Theo đề xuất đã xác nhận: ${proposal.interpretation.replace(/^Ý bạn là:\s*/, "").replace(/\?$/, "")})`;
  }
  mt.clarifications = [...(mt.clarifications ?? []), line];
  audit.push({ at: now(), user: user.id, ticket_id: mt.ticket.ticket_id, action: "clarify_confirm", detail: proposal.interpretation });
  return viewFor(user, mt);
}

/* ───────────── Endpoint ───────────── */

const rawEngine = {
  createTicket(u: DemoUser | null, body: TicketCreate, forceScenario?: string): TicketView {
    validateText("question", body.question, QUESTION_MAX);
    const user = requireUser(u);
    requireRole(user, "manager");
    const q = (body.question ?? "").trim();
    if (q.length < 1) err(422, "validation", "Câu hỏi không được để trống.");
    spendLlmCall();
    const t = now();
    const mt: MockTicket = {
      ticket: {
        ticket_id: uuid(),
        created_by: user.id,
        question: q,
        status: "awaiting_plan_approval",
        priority: body.priority ?? "normal",
        assigned_analyst: null,
        feedback: null,
        created_at: t,
        updated_at: t,
      },
      scenario: DEFAULT_SCENARIO,
      plan: null,
      draft: null,
      published: null,
      error: null,
    };
    runPlanner(mt, forceScenario ?? pickScenario(q));
    store.set(mt.ticket.ticket_id, mt);
    return viewFor(user, mt);
  },

  listTickets(u: DemoUser | null, status?: TicketStatus): TicketView[] {
    const user = requireUser(u);
    return [...store.values()]
      .filter((mt) => user.role === "analyst" || mt.ticket.created_by === user.id)
      .filter((mt) => !status || mt.ticket.status === status)
      .map((mt) => viewFor(user, mt));
  },

  getTicket(u: DemoUser | null, id: string): TicketView {
    const user = requireUser(u);
    return viewFor(user, getOwned(user, id));
  },

  clarify(u: DemoUser | null, id: string, body: ClarificationAnswer): TicketView {
    validateText("choice", body.choice, FEEDBACK_MAX);
    // Như `_check_choice_or_confirm` của backend (schema, trước mọi bước khác): confirm=true kèm choice → 422;
    // confirm=false mà thiếu choice → 422. Không đổi ticket, không tính lượt.
    const choice = body.choice;
    if (body.confirm && choice) {
      const msg = "Value error, choice phải bỏ trống khi confirm=true";
      err(422, VALIDATION_CODE, formatValidationDetail([{ type: "value_error", loc: ["body"], msg }])!);
    }
    if (!body.confirm && choice == null) {
      const msg = "Value error, choice bắt buộc khi confirm=false";
      err(422, VALIDATION_CODE, formatValidationDetail([{ type: "value_error", loc: ["body"], msg }])!);
    }
    const user = requireUser(u);
    requireRole(user, "manager");
    const mt = getOwned(user, id);
    if (mt.ticket.status !== "needs_clarification") err(409, "wrong_status", "Ticket không còn chờ trả lời.");
    // Kiểm trước spendLlmCall() / proposal: lượt 4 không tốn LLM, ticket không đổi.
    if ((mt.clarifications ?? []).length >= MAX_CLARIFICATIONS) err(409, "conflict", CLARIFICATION_LIMIT_MESSAGE);
    if (body.confirm) return confirmProposal(user, mt);
    if (choice == null) return viewFor(user, mt); // không tới được (đã 422 ở trên), để TS thu hẹp kiểu
    // `choice` = chip gợi ý hoặc câu Manager tự gõ (không bắt buộc thuộc error.suggestions).
    spendLlmCall();
    // Chip → kịch bản `next_by_choice`; câu tự gõ → chọn kịch bản theo từ khóa như POST /tickets
    // (vẫn mơ hồ, vd "dạo này" → lại needs_clarification với chip mới; không khớp → mặc định).
    const next = sc(mt.scenario).planner.next_by_choice?.[choice] ?? pickScenario(choice);
    runPlanner(mt, next);
    mt.clarifications = [...(mt.clarifications ?? []), choice];
    dropProposalOnLastRound(mt);
    return viewFor(user, mt);
  },

  getPlan(u: DemoUser | null, id: string): QueryPlan {
    const user = requireUser(u);
    requireRole(user, "analyst");
    const mt = getOwned(user, id);
    if (!mt.plan) err(404, "no_plan", "Ticket chưa có kế hoạch truy vấn.");
    checkRbac(user, mt, "GET /plan");
    return clone(mt.plan);
  },

  planDecision(u: DemoUser | null, id: string, body: PlanDecision): TicketView {
    validateText("feedback", body.feedback, FEEDBACK_MAX);
    const user = requireUser(u);
    requireRole(user, "analyst");
    const mt = getOwned(user, id);
    if (!mt.plan) err(409, "wrong_status", "Ticket chưa có kế hoạch truy vấn.");
    checkRbac(user, mt, "POST /plan/decision");
    const st = mt.ticket.status;
    if (st !== "awaiting_plan_approval" && st !== "failed") err(409, "wrong_status", "Ticket không ở trạng thái chờ Gate 1.");
    if (body.revision !== mt.plan.revision) err(409, "revision_mismatch", "Kế hoạch đã có bản mới.");
    const fb = (body.feedback ?? "").trim();
    if (body.action === "approve") {
      if (st === "failed") err(409, "wrong_status", "Plan đã chạy lỗi — chỉ có thể Revise hoặc Reject.");
      if (mt.plan.status === "too_broad") err(409, "too_broad", "Kế hoạch quá rộng, không thể Approve.");
      if (mt.plan.status === "awaiting_variant_approval") {
        const need = mt.plan.queries.filter((q) => q.kind === "variant").map((q) => q.query_id);
        const got = new Set(body.confirmed_variants ?? []);
        const missing = need.filter((x) => !got.has(x));
        if (missing.length) err(422, "missing_variant_confirmation", `Chưa xác nhận biến thể: ${missing.join(", ")}.`);
      }
      audit.push({ at: now(), user: user.id, ticket_id: id, action: "gate1_approve", detail: `revision ${mt.plan.revision}` });
      runExecution(mt);
    } else {
      if (!fb) err(422, "validation", "Cần nhập góp ý / lý do.");
      if (body.action === "revise") revise(mt, fb, 1);
      else reject(mt, fb);
      audit.push({ at: now(), user: user.id, ticket_id: id, action: `gate1_${body.action}`, detail: fb });
    }
    return viewFor(user, mt);
  },

  reportDecision(u: DemoUser | null, id: string, body: ReportDecision): TicketView {
    validateText("feedback", body.feedback, FEEDBACK_MAX);
    validateText("edited_summary", body.edited_summary, EDITED_SUMMARY_MAX);
    validateInsightReview(body);
    const user = requireUser(u);
    requireRole(user, "analyst");
    const mt = getOwned(user, id);
    checkRbac(user, mt, "POST /report/decision");
    if (mt.ticket.status !== "awaiting_report_review" || !mt.draft) err(409, "wrong_status", "Ticket không ở trạng thái chờ Gate 2.");
    if (body.revision !== mt.draft.evidence.plan_revision) err(409, "revision_mismatch", "Kế hoạch đã có bản mới.");
    const draftRev = mt.draft.revision ?? 1;
    if (mt.draft.business_insights && body.report_revision == null) err(422, "invalid_request", "Business Insights yêu cầu report_revision.");
    if (body.report_revision != null && body.report_revision !== draftRev)
      err(409, "conflict", `Báo cáo đã đổi sang revision ${draftRev}, hãy tải lại trước khi duyệt`);
    const fb = (body.feedback ?? "").trim();
    if (body.action === "revise" && body.insight_review) {
      reviewInsights(mt, user, body);
      audit.push({ at: now(), user: user.id, ticket_id: id, action: `gate2_insight_${body.insight_review.action}`, detail: `draft revision ${draftRev}` });
      return viewFor(user, mt);
    }
    if (body.action === "approve") {
      // Draft chưa có lời mà không gửi edited_summary → 422 invalid_request như backend (contract mục 2, issue #77).
      if (body.edited_summary == null && mt.draft.summary_text === null)
        err(422, "invalid_request", "Báo cáo chưa có lời tóm tắt; hãy nhập edited_summary trước khi publish");
      const summary = (body.edited_summary ?? mt.draft.summary_text ?? "").trim();
      if (!summary) err(422, "validation", "Lời diễn giải không được để trống.");
      if (body.edited_summary?.trim()) checkEditedSummaryGrounding(mt.draft, body.edited_summary);
      const insights = publishInsights(draftInsights(mt.draft), draftRev);
      audit.push({ at: now(), user: user.id, ticket_id: id, action: "gate2_approve", detail: `draft revision ${draftRev}` });
      publish(mt, user, summary, insights);
    } else {
      if (!fb) err(422, "validation", "Cần nhập góp ý / lý do.");
      if (body.action === "revise") reviseReport(mt, fb);
      else reject(mt, fb);
      audit.push({ at: now(), user: user.id, ticket_id: id, action: `gate2_${body.action}`, detail: fb });
    }
    return viewFor(user, mt);
  },

  /** GET /tickets/{id}/report/insights/evidence (Analyst): claim đã kiểm cho Business Insights của draft đang chờ duyệt. */
  getInsightEvidence(u: DemoUser | null, id: string): InsightEvidence {
    const user = requireUser(u);
    requireRole(user, "analyst");
    const mt = getOwned(user, id);
    if (!mt.plan) err(409, "conflict", `Ticket đang ở ${mt.ticket.status}, chưa có kế hoạch truy vấn`);
    checkRbac(user, mt, "GET /report/insights/evidence");
    const d = mt.draft;
    if (mt.ticket.status !== "awaiting_report_review" || !d || !d.business_insights)
      err(409, "conflict", "Ticket chưa có Business Insights chờ duyệt.");
    const catalog = insightCatalog(mt, d);
    return { report_revision: d.revision ?? 1, evidence_id: catalog.evidence_id, verified_claims: clone(catalog.verified_claims) };
  },

  /* ── Dev panel ── */

  /** Bật / tắt giả lập hết lượt gọi AI trong ngày (429). Trả trạng thái mới. */
  devToggleRateLimited(): boolean {
    llmExhausted = !llmExhausted;
    return llmExhausted;
  },

  devIsRateLimited(): boolean {
    return llmExhausted;
  },

  /** Giả lập Analyst khác vừa revise: tăng revision → lần bấm sau gặp 409. */
  devBumpRevision(id: string): boolean {
    const mt = store.get(id);
    if (!mt?.plan) return false;
    mt.plan.revision += 1;
    if (mt.draft) mt.draft.evidence.plan_revision = mt.plan.revision;
    mt.ticket.updated_at = now();
    return true;
  },
};

/** Mọi endpoint: đọc store mới nhất (tab khác có thể vừa ghi) → chạy → ghi lại. */
type Fn = (...a: never[]) => unknown;
function wrap<T extends Record<string, Fn>>(o: T): T {
  const out = {} as Record<string, Fn>;
  for (const [k, fn] of Object.entries(o)) {
    out[k] = ((...args: never[]) => {
      sync();
      try {
        return fn(...args);
      } finally {
        persist();
      }
    }) as Fn;
  }
  return out as T;
}

export const engine = wrap(rawEngine);
