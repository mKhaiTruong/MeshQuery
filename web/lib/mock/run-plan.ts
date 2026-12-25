/**
 * Mock "chạy plan" theo THÁNG trong câu hỏi: đọc tháng → đổi kỳ của plan mẫu (tháng 10/2026) → tính báo cáo từ bảng số
 * data/campaign-months.json. Hỏi tháng 9 thì plan, SQL, số và lời đều là tháng 9.
 * Công thức + câu chữ theo backend (reconciliation, rank / filter / trend / metric_report, planner_periods).
 * Tháng 10 phải ra đúng các fixture trong scenarios/ (tests/mock-months.test.ts).
 */
import type { ApiError, Comparison, DomainResult, DraftReport, EvidenceRow, MetricName, MetricRow, MetricUnit, Operation, QueryPlan, Threshold } from "../contract";
import { formatRoas, normalizeVi } from "../format";
import { METRIC_LABELS, UNIT_LABELS } from "../metric";
import table from "./data/campaign-months.json";

type Cell = [period: string, id: string, name: string, channel: string, spend: number, platform: number, reconciled: number, reconciled500k: number];
const TABLE = table.rows as Cell[];
const MONTHS = [...new Set(TABLE.map((r) => r[0]))].sort();
const [FIRST, LAST] = [MONTHS[0], MONTHS[MONTHS.length - 1]];

/* ───────────── Tháng trong câu chữ ───────────── */

const M = "0?(1[0-2]|[1-9])\\b";
const PERIOD = new RegExp(
  [
    "\\b(20\\d\\d)-(0[1-9]|1[0-2])\\b", // 2026-09
    "\\bquy ?([1-4])\\b(?: ?/ ?20\\d\\d)?", // quý 3
    // tháng 9 · T9 · tháng 9/2026 · tháng 8 và 9 (bỏ "tháng 10 và 3 chiến dịch")
    `\\b(?:thang ?|t)${M}(?: ?/ ?(20\\d\\d)\\b)?(?:(?: ?- ?|,? (?:va|den|toi|voi) )${M}(?! ?(?:%|chien|camp|kenh|ngay|tuan|thang|ty|tr)))?`,
    `\\b${M} ?/ ?(20\\d\\d)\\b`, // 09/2026
  ].join("|"),
  "g",
);

/** Các tháng câu nói tới ("YYYY-MM"), theo thứ tự nhắc. Không ghi năm → năm có trong câu, không có thì năm của dữ liệu. */
export function monthsIn(text: string): string[] {
  const q = normalizeVi(text);
  const year = q.match(/\b20\d\d\b/)?.[0] ?? LAST.slice(0, 4);
  const at = (month: string | number, y = year) => `${y}-${String(month).padStart(2, "0")}`;
  const found: string[] = [];
  for (const [, isoYear, isoMonth, quarter, month, monthYear, second, bare, bareYear] of q.matchAll(PERIOD)) {
    if (isoMonth) found.push(at(isoMonth, isoYear));
    else if (quarter) found.push(...[2, 1, 0].map((back) => at(Number(quarter) * 3 - back)));
    else if (month) found.push(at(month, monthYear), ...(second ? [at(second)] : []));
    else found.push(at(bare, bareYear));
  }
  // "năm 2025" trống tháng = cả năm.
  if (!found.length && /\bnam 20\d\d\b/.test(q)) found.push(at(1), at(12));
  return [...new Set(found)];
}

const shift = (period: string, by: number) => {
  const d = new Date(Date.UTC(Number(period.slice(0, 4)), Number(period.slice(5)) - 1 + by, 1));
  return d.toISOString().slice(0, 7);
};
const label = (period: string) => `tháng ${Number(period.slice(5))}/${period.slice(0, 4)}`;
const Label = (period: string) => `T${label(period).slice(1)}`;

/** Đổi "tháng 10/2026" trong câu mẫu sang `period`. */
export const inMonth = (text: string, period: string) => text.replace(/([Tt])háng 10\/2026/g, (_, t) => t + label(period).slice(1));

/** Câu hỏi lại mẫu (lời, chip, đề xuất) của kịch bản, nói đúng tháng Manager đã nêu. */
export function askInMonth(error: ApiError, period: string | undefined): ApiError {
  if (!period) return { ...error };
  const { message, suggestions, proposal } = error;
  return {
    ...error,
    message: inMonth(message, period),
    ...(suggestions && { suggestions: suggestions.map((s) => inMonth(s, period)) }),
    ...(proposal && { proposal: { interpretation: inMonth(proposal.interpretation, period), slots: { ...proposal.slots, period } } }),
  };
}

/* ───────────── Kỳ của plan ───────────── */

/** Kỳ plan phải chạy theo câu của Manager: 1 kỳ · [kỳ xem, kỳ gốc] khi so sánh · chuỗi tăng dần khi xem xu hướng. */
function periodsFor(op: Operation, asked: string[], text: string): string[] {
  const sorted = [...asked].sort();
  const [first, last] = [sorted[0], sorted[sorted.length - 1]];
  if (op.op === "compare_period") {
    if (first !== last) return [last, first];
    // "… so với tháng 9" → tháng 9 là kỳ gốc; "tháng 9 so với tháng trước" → tháng 9 là kỳ xem.
    return /so voi (?:thang ?|t)\d/.test(normalizeVi(text)) ? [shift(first, 1), first] : [first, shift(first, -1)];
  }
  if (op.op === "trend_analysis") {
    const from = [first, shift(last, -2)].sort()[0]; // backend cần ít nhất 3 kỳ
    const out = [from];
    while (out[out.length - 1] < last) out.push(shift(out[out.length - 1], 1));
    return out;
  }
  return sorted;
}

/** Như backend: kỳ ngoài vùng có dữ liệu → hỏi lại, không bao giờ trả số của tháng khác. */
function askBack(op: Operation, periods: string[]): ApiError | null {
  const ask = (message: string, suggestions: string[]): ApiError => ({ code: "needs_clarification", message, suggestions, proposal: null });
  const mmYYYY = (p: string) => `${p.slice(5)}/${p.slice(0, 4)}`;
  if (periods.some((p) => p < FIRST || p > LAST))
    return ask("Cần làm rõ yêu cầu phân tích.", [`Dữ liệu hiện có từ ${mmYYYY(FIRST)} đến ${mmYYYY(LAST)} — chọn kỳ nằm trong khoảng này.`]);
  if (periods.length > 1 && op.op !== "compare_period" && op.op !== "trend_analysis") return ask("Bạn muốn xem kỳ nào?", periods.map(Label));
  return null;
}

/**
 * Plan mẫu + câu mới nhất của Manager có nhắc tháng → plan đúng tháng đó, hoặc câu hỏi lại.
 * Câu không nhắc tháng → giữ plan mẫu. Plan quá rộng giữ nguyên (không chạy được nên không ra số).
 */
export function planFor(plan: QueryPlan, text: string): { plan: QueryPlan } | { error: ApiError } {
  const asked = monthsIn(text);
  if (!asked.length || plan.status === "too_broad") return { plan };
  const op = plan.operations[plan.operations.length - 1];
  const periods = periodsFor(op, asked, text);
  const error = askBack(op, periods);
  if (error) return { error };

  const old = periodsOf(plan);
  const templates = plan.queries.filter((q) => q.period === old[0]);
  const day = (period: string) => `${period}-01`;
  const dates = (sql: string, p: string) =>
    sql.replace(/\d{4}-\d{2}-01/g, (d) => (d === day(old[0]) ? day(p) : d === day(shift(old[0], 1)) ? day(shift(p, 1)) : d));
  const window = (from: string, to = from) => [day(from), day(shift(to, 1))];
  const trend = op.op === "trend_analysis";
  const [start, end] = trend ? window(periods[0], periods[periods.length - 1]) : window(periods[0]);
  const base = op.op === "compare_period" ? window(periods[1]) : null;
  return {
    plan: {
      ...plan,
      params: { ...plan.params, period_start: start, period_end: end, ...(base && { compare_start: base[0], compare_end: base[1] }) },
      operations: plan.operations.map((o) =>
        o.op === "compare_period" ? { ...o, args: { ...o.args, target: periods[0], base: periods[1] } } : o.op === "trend_analysis" ? { ...o, args: { ...o.args, periods } } : o,
      ),
      queries: periods.flatMap((p, i) =>
        templates.map((q) => ({
          ...q,
          query_id: q.query_id.replace(/_\d+$/, `_${i + 1}`),
          period: p,
          sql: dates(q.sql, p),
          diff_from_template: q.diff_from_template && dates(q.diff_from_template, p),
        })),
      ),
      summary: trend
        ? plan.summary.replace(/tháng [\d, ]+\/\d{4}/, `tháng ${periods.map((p) => p.slice(5)).join(", ")}/${LAST.slice(0, 4)}`)
        : plan.summary.replace(/tháng \d+\/\d{4}/g, (m) => label(periods[Math.max(0, old.map(label).indexOf(m))])),
    },
  };
}

/** Các kỳ plan chạy, theo thứ tự query (so sánh: kỳ xem trước, kỳ gốc sau). */
export const periodsOf = (plan: QueryPlan): string[] => [...new Set(plan.queries.map((q) => q.period))];

/* ───────────── Chạy plan ───────────── */

const round = (n: number) => Math.round(n * 100) / 100;
const median = (values: number[]) => {
  const v = [...values].sort((a, b) => a - b);
  const mid = v.length >> 1;
  return v.length % 2 ? v[mid] : round((v[mid - 1] + v[mid]) / 2);
};

function evidenceRow([period, campaign_id, campaign_name, channel, ad_spend, attributed_revenue, all, from500k]: Cell, only500k: boolean): EvidenceRow {
  const reconciled_revenue = only500k ? from500k : all;
  const per = (n: number) => (ad_spend ? round(n / ad_spend) : null);
  return {
    period, campaign_id, campaign_name, channel, ad_spend, attributed_revenue, reconciled_revenue,
    reported_roas: per(attributed_revenue), reconciled_roas: per(reconciled_revenue), currency: "VND",
  };
}

/** Cờ UC03 của 1 kỳ: cao = Reported ROAS ≥ trung vị; thấp = Reconciled ROAS < low_ratio × Reported ROAS. */
function flag(rows: EvidenceRow[], low_ratio: number): { rows: EvidenceRow[]; threshold: Threshold } {
  const spending = rows.filter((r) => r.ad_spend > 0);
  const reported_roas_median = median(spending.map((r) => r.reported_roas!));
  return {
    rows: rows.map(({ currency, ...r }) => {
      const reported_high = r.ad_spend > 0 && r.reported_roas! >= reported_roas_median;
      const reconciled_low = r.ad_spend > 0 && r.reconciled_revenue < low_ratio * r.attributed_revenue;
      return { ...r, reported_high, reconciled_low, flagged: reported_high && reconciled_low, currency };
    }),
    threshold: { reported_roas_median, low_ratio, campaigns_with_spend: spending.length },
  };
}

function compare(rows: EvidenceRow[], target: string, base: string, metric: MetricName): Comparison[] {
  const value = (id: string, period: string) => rows.find((r) => r.campaign_id === id && r.period === period)?.[metric] ?? null;
  const ids = new Set([target, base].flatMap((p) => rows.filter((r) => r.period === p).map((r) => r.campaign_id)));
  return [...ids].map((campaign_id) => {
    const [base_value, target_value] = [value(campaign_id, base), value(campaign_id, target)];
    const diff = base_value === null || target_value === null ? null : round(target_value - base_value);
    return { campaign_id, metric, base_period: base, target_period: target, base_value, target_value, diff };
  });
}

const unitOf = (metric: MetricName): MetricUnit => (metric.endsWith("_roas") ? "ratio" : "VND");
/** Số thập phân dạng chuỗi như backend: "300000000", "4.50". */
const decimal = (n: number | null, unit: MetricUnit) => (n === null ? null : unit === "VND" ? String(n) : n.toFixed(2));
const byId = (a: { campaign_id: string }, b: { campaign_id: string }) => a.campaign_id.localeCompare(b.campaign_id);

/**
 * Chạy plan trên bảng số. `draft` = bản nháp mẫu của kịch bản: giữ report_id, chart_choice, checks (và lời null khi kịch bản
 * giả lập Number Check lỗi); số, bảng và lời thay bằng của đúng kỳ trong plan.
 */
export function runPlan(plan: QueryPlan, draft: DraftReport): DraftReport {
  const op = plan.operations[plan.operations.length - 1];
  const ops = new Set(plan.operations.map((o) => o.op));
  const only500k = plan.queries.some((q) => q.kind === "variant");
  const inPeriod = (period: string) => TABLE.filter((r) => r[0] === period).map((r) => evidenceRow(r, only500k));
  const periods = periodsOf(plan).sort();
  const raw = periods.flatMap(inPeriod);

  const { rows: _rows, comparisons: _comparisons, thresholds: _thresholds, metric_table: _metric, trend_table: _trend, ...rest } = draft.evidence;
  void [_rows, _comparisons, _thresholds, _metric, _trend];
  const evidence: DraftReport["evidence"] = { ...rest, plan_revision: plan.revision, rows: [], domain_results: plan.queries.map((q) => domainResult(q.query_id, q.domain, inPeriod(q.period))) };
  let text: string;

  if (op.op === "query_metric" || op.op === "rank_metric" || op.op === "filter_metric") {
    const { metric } = op.args;
    const unit = unitOf(metric);
    let rows: MetricRow[] = [...raw].sort(byId).map((r) => ({ campaign_id: r.campaign_id, campaign_name: r.campaign_name, channel: r.channel, value: decimal(r[metric], unit) }));
    const desc = (a: MetricRow, b: MetricRow) => Number(b.value) - Number(a.value);
    if (op.op === "rank_metric") rows = rows.filter((r) => r.value !== null).sort((a, b) => (op.args.direction === "desc" ? desc(a, b) : desc(b, a))).slice(0, op.args.limit);
    if (op.op === "filter_metric") {
      const min = Number(op.args.value);
      const keep = { gt: (n: number) => n > min, gte: (n: number) => n >= min, lt: (n: number) => n < min, lte: (n: number) => n <= min, eq: (n: number) => n === min }[op.args.operator];
      rows = rows.filter((r) => r.value !== null && keep(Number(r.value))).sort(desc);
    }
    const total = op.op === "query_metric" && op.args.scope === "total" ? decimal(totalOf(raw, metric), unit) : null;
    evidence.metric_table = { metric, period: periods[0], unit, rows, ...(total !== null && { total }) };
    text = metricText(op, periods[0], unit, rows, total);
  } else if (op.op === "trend_analysis" || (op.op === "compare_period" && !ops.has("join"))) {
    // So sánh 2 kỳ trên 1 nguồn không có gì để ghép: đọc như xu hướng 2 kỳ (`metric_operation` của backend).
    const metric = op.op === "compare_period" ? (op.args.metrics[0] as MetricName) : op.args.metric;
    const unit = unitOf(metric);
    const campaigns = [...new Map(raw.map((r) => [r.campaign_id, r])).values()].sort(byId);
    const valueAt = (id: string, p: string) => decimal(raw.find((r) => r.campaign_id === id && r.period === p)?.[metric] ?? null, unit);
    const total = (p: string) => decimal(raw.filter((r) => r.period === p).reduce((sum, r) => sum + Number(r[metric] ?? 0), 0), unit);
    const rows = campaigns.map(({ campaign_id, campaign_name, channel }) => ({ campaign_id, campaign_name, channel, values: periods.map((p) => valueAt(campaign_id, p)) }));
    const totals = periods.map(total);
    evidence.trend_table = { metric, unit, periods, rows, totals };
    const missing = unit === "ratio" ? "không chi tiền" : metric === "reconciled_revenue" ? "không có số liệu" : "không chạy"; // = trend_report.py
    const series = (values: (string | null)[]) => {
      const last = values.findLastIndex((v) => v !== null);
      return values.map((v, i) => (v === null ? missing : i === last ? `${v} ${UNIT_LABELS[unit]}` : v)).join(" → ");
    };
    text = [`${METRIC_LABELS[metric]} các kỳ ${periods.join(" → ")}:`, `- Tổng: ${series(totals)}`, ...rows.map((r) => `- ${r.campaign_name}: ${series(r.values)}`)].join("\n");
  } else {
    evidence.rows = raw;
    text = only500k ? text500k(raw, periods[0]) : "";
    if (ops.has("flag_roas_gap")) {
      const flagged = periods.map((p) => flag(raw.filter((r) => r.period === p), plan.params.low_ratio ?? 0.7));
      evidence.rows = flagged.flatMap((f) => f.rows);
      evidence.thresholds = Object.fromEntries(flagged.map((f, i) => [periods[i], f.threshold]));
      text = gapText(evidence.rows, periods[0], flagged[0].threshold);
    }
    if (op.op === "compare_period") {
      const { target, base, metrics } = op.args;
      evidence.comparisons = metrics.flatMap((m) => compare(raw, target, base, m as MetricName));
      text = compareText(evidence.comparisons, raw);
    }
  }
  return { ...draft, summary_text: draft.summary_text === null ? null : text, evidence };
}

function domainResult(query_id: string, domain: DomainResult["domain"], rows: EvidenceRow[]): DomainResult {
  const marketing = domain === "marketing";
  return {
    query_id, domain, status: "ok", elapsed_ms: marketing ? 120 : 340,
    columns: marketing ? ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"] : ["period", "campaign_id", "reconciled_revenue"],
    // Sales chỉ có dòng khi campaign có đơn.
    rows: marketing
      ? rows.map((r) => [r.period, r.campaign_id, r.campaign_name, r.channel, r.ad_spend, r.attributed_revenue])
      : rows.filter((r) => r.reconciled_revenue > 0).map((r) => [r.period, r.campaign_id, r.reconciled_revenue]),
  };
}

/* ───────────── Lời ───────────── */

function gapText(rows: EvidenceRow[], period: string, t: Threshold): string {
  const roas = formatRoas;
  const flagged = rows.filter((r) => r.flagged);
  const head = flagged.length
    ? `có ${flagged.length} campaign Reported ROAS cao nhưng Reconciled ROAS thấp: ${flagged
        .map((r) => `${r.campaign_name} — nền tảng báo ROAS ${roas(r.reported_roas)} nhưng đối soát với Net Sales chỉ còn ${roas(r.reconciled_roas)} (dưới ${roas(t.low_ratio)} × ${roas(r.reported_roas)} = ${roas(t.low_ratio * r.reported_roas!)})`)
        .join("; ")}.`
    : "không có campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp.";
  const spared = rows
    .filter((r) => r.reconciled_low && !r.reported_high)
    .map((r) => ` ${r.campaign_name} có Reconciled ROAS ${roas(r.reconciled_roas)}${r.reconciled_revenue ? "" : " (chưa có đơn)"} nhưng Reported ROAS ${roas(r.reported_roas)} dưới trung vị nên không bị đánh cờ.`);
  return `${Label(period)} ${head} "Cao" là từ trung vị ${roas(t.reported_roas_median)} của ${t.campaigns_with_spend} campaign có chi tiêu trở lên.${spared.join("")}`;
}

function text500k(rows: EvidenceRow[], period: string): string {
  const lowest = [...rows].sort((a, b) => a.reconciled_roas! - b.reconciled_roas!).slice(0, 2);
  return `${Label(period)}, chỉ tính đơn từ 500.000đ: Reconciled ROAS của mọi campaign đều thấp hơn số nền tảng báo, thấp nhất là ${lowest.map((r) => `${r.campaign_name} (${formatRoas(r.reconciled_roas)})`).join(" và ")}.`;
}

/** Đổi nhiều nhất nói trước; campaign chỉ chạy 1 trong 2 kỳ nói cuối. */
function compareText(items: Comparison[], rows: EvidenceRow[]): string {
  const { metric, target_period: target, base_period: base } = items[0];
  const name = (id: string) => rows.find((r) => r.campaign_id === id)!.campaign_name;
  const changed = items
    .filter((c) => c.diff !== null)
    .sort((a, b) => Math.abs(b.diff!) - Math.abs(a.diff!))
    .map((c) =>
      c.diff
        ? `${name(c.campaign_id)} ${c.diff > 0 ? "tăng" : "giảm"} ${formatRoas(Math.abs(c.diff))} (${formatRoas(c.base_value)} → ${formatRoas(c.target_value)})`
        : `${name(c.campaign_id)} giữ nguyên ${formatRoas(c.target_value)}`,
    );
  const single = items.filter((c) => c.diff === null).map((c) => `${name(c.campaign_id)} không chạy tháng ${Number((c.base_value === null ? base : target).slice(5))} nên không so được`);
  return `${METRIC_LABELS[metric as MetricName]} ${label(target)} so với ${label(base)}: ${[...changed, ...single].join("; ")}.`;
}

/** Như backend: ROAS chung = tổng doanh thu / tổng chi phí, không phải cộng các ROAS. */
function totalOf(rows: EvidenceRow[], metric: MetricName): number | null {
  const sum = (key: "ad_spend" | "attributed_revenue" | "reconciled_revenue") => rows.reduce((n, r) => n + r[key], 0);
  if (metric !== "reported_roas" && metric !== "reconciled_roas") return sum(metric);
  const spend = sum("ad_spend");
  return spend ? sum(metric === "reported_roas" ? "attributed_revenue" : "reconciled_revenue") / spend : null;
}

function metricText(op: Extract<Operation, { op: "query_metric" | "rank_metric" | "filter_metric" }>, period: string, unit: MetricUnit, rows: MetricRow[], total: string | null): string {
  const head = `${METRIC_LABELS[op.args.metric]} kỳ ${period}`;
  const u = UNIT_LABELS[unit];
  const line = (r: MetricRow) => `${r.campaign_name}: ${r.value} ${u}`;
  if (op.op === "query_metric") {
    return `${head} trên tập chiến dịch Marketing theo kế hoạch.${total === null ? "" : ` Giá trị tổng hợp là ${total} ${u}.`}`;
  }
  if (op.op === "rank_metric") {
    const short = rows.length < op.args.limit ? [`Chỉ ${rows.length} chiến dịch có giá trị để xếp hạng.`] : [];
    return [`${head}, ${op.args.limit} chiến dịch ${op.args.direction === "desc" ? "cao nhất" : "thấp nhất"}:`, ...rows.map((r, i) => `${i + 1}. ${line(r)}`), ...short].join("\n");
  }
  const condition = { gt: "lớn hơn {v}", gte: "từ {v} trở lên", lt: "nhỏ hơn {v}", lte: "không quá {v}", eq: "bằng {v}" }[op.args.operator].replace("{v}", `${op.args.value} ${u}`);
  if (!rows.length) return `${head}: không có chiến dịch nào có giá trị ${condition}.`;
  return [`${head}, ${rows.length} chiến dịch có giá trị ${condition}:`, ...rows.map((r) => `- ${line(r)}`)].join("\n");
}
