import type { ApiError, DraftReport, EvidenceRow, Operation, PreparedQuery, QueryPlan, SourceRef } from "../contract";
import { normalizeVi } from "../format";
import { type InsightCatalog } from "./insights";
import { monthsIn, runPlan } from "./run-plan";
import { sha256Hex } from "./sha256";
import months from "./data/campaign-months.json";
import seeds from "./data/seed-tickets.json";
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
export const DEFAULT_SCENARIO = "uc03-happy";
export const insightScenario = (id: string) => sc(id === DEFAULT_SCENARIO ? uc03Insights.id : id);

export const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));

export function sc(id: string): Scenario {
  const s = SCENARIOS.get(id);
  if (!s) throw new Error(`Kịch bản mock không tồn tại: ${id}`);
  return s;
}

/** Từ khóa viết "tháng 10" khớp mọi tháng: "tháng 9 so với tháng 8" cũng là so sánh kỳ. */
const keyOf = (text: string) => normalizeVi(text).replace(/thang 0?\d{1,2}( ?\/ ?20\d\d)?/g, "thang #");
/** Kịch bản hỏi lại "kỳ nào?": bỏ qua khi câu đã nêu tháng. */
const ASKS_PERIOD = new Set([clarify.id, clarifyMissingPeriod.id]);

/** Kịch bản khớp từ khóa của câu; null = không khớp gì. */
export function matchScenario(question: string): string | null {
  const q = keyOf(question);
  const asked = monthsIn(question).length;
  const hit = ORDERED.find((s) => !(asked && ASKS_PERIOD.has(s.id)) && s.match.some((m) => q.includes(keyOf(m))));
  // Câu ROAS nêu 2 tháng = so sánh 2 tháng.
  if (asked === 2 && (!hit || hit.id === DEFAULT_SCENARIO)) return compare.id;
  return hit?.id ?? null;
}
export const pickScenario = (question: string): string => matchScenario(question) ?? DEFAULT_SCENARIO;

export function buildPlan(id: string): QueryPlan {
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

export function buildDraft(id: string): DraftReport {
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

export function buildSources(id: string): SourceRef[] {
  const s = sc(id);
  return s.sources ? clone(s.sources) : buildSources(s.sources_ref ?? DEFAULT_SCENARIO);
}

/**
 * Dấu vân tay của mock: bảng số + seed + báo cáo mẫu của mọi kịch bản. Sửa số, công thức hay câu chữ → mã đổi →
 * engine tính lại các ticket đang lưu trong trình duyệt (nếu không, ticket cũ giữ số cũ mãi).
 */
export const MOCK_VERSION = sha256Hex(
  JSON.stringify([months.rows, seeds, ORDERED.filter((s) => s.execution?.outcome === "ok").map((s) => runPlan(buildPlan(s.id), buildDraft(s.id)))]),
).slice(0, 12);
