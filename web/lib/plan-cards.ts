/**
 * Kế hoạch (QueryPlan) → các thẻ trên bàn Analyst: app hiểu câu hỏi thế nào, viết bằng lời thường (tiếng Anh như phần còn
 * lại của UI mới). Hàm thuần. `fixes` = câu góp ý mẫu cho đúng thẻ đó, là những câu Planner đọc được
 * (backend `plan_revision.py`) nên giữ tiếng Việt.
 */
import type { DomainId, FilterOperator, MetricUnit, PreparedQuery, QueryPlan } from "./contract";
import { decimalNumber, formatMetricValue, metricOperation } from "./metric";

export interface PlanCard {
  key: "metric" | "period" | "channels" | "rule";
  label: string;
  value: string;
  hint?: string;
  fixes: string[];
}
/** Các truy vấn cùng nguồn, cùng SQL, chỉ khác kỳ → đọc 1 lần. Truy vấn AI viết luôn đứng riêng (phải tick từng cái). */
export interface SqlGroup {
  id: string;
  title: string;
  queries: PreparedQuery[];
  variant: boolean;
}

const METRIC: Record<string, { name: string; how: string }> = {
  ad_spend: { name: "Ad spend", how: "What the ads cost" },
  attributed_revenue: { name: "Attributed revenue", how: "Revenue the ad platforms claim" },
  reconciled_revenue: { name: "Reconciled revenue", how: "Real sales after discounts and refunds" },
  reported_roas: { name: "Reported ROAS", how: "Platform revenue ÷ ad spend" },
  reconciled_roas: { name: "Reconciled ROAS", how: "Real sales ÷ ad spend" },
};
const metricName = (m: string) => METRIC[m]?.name ?? m;

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
/** "2026-10" → "October 2026" · "2026-W43" → "Week 43, 2026" · dạng khác giữ nguyên. */
export function sayPeriod(p: string, short = false): string {
  const m = /^(\d{4})-(\d{2})$/.exec(p);
  if (m && MONTHS[Number(m[2]) - 1]) return `${MONTHS[Number(m[2]) - 1].slice(0, short ? 3 : undefined)} ${m[1]}`;
  const w = /^(\d{4})-W(\d{1,2})$/.exec(p);
  return w ? `Week ${Number(w[2])}, ${w[1]}` : p;
}
/** Kỳ đầu → kỳ cuối, cùng năm thì năm viết 1 lần: "Aug – Nov 2026". */
function saySpan(periods: string[]): string {
  const [a, b] = [periods[0], periods[periods.length - 1]].map((p) => sayPeriod(p, true));
  return a.slice(-4) === b.slice(-4) && !a.startsWith("Week") ? `${a.slice(0, -5)} – ${b}` : `${a} – ${b}`;
}

const CHANNEL: Record<string, string> = { facebook: "Facebook", google: "Google", tiktok: "TikTok" };
const channels = (xs: string[]) => xs.map((x) => CHANNEL[x] ?? x).join(", ");

const OPERATOR: Record<FilterOperator, string> = { gt: "Over", gte: "At least", lt: "Under", lte: "At most", eq: "Exactly" };
const amount = (v: string, unit: MetricUnit) => (unit === "VND" ? formatMetricValue(v, unit) : `${decimalNumber(v)}×`);

const comparing = (plan: QueryPlan) => plan.operations.find((o) => o.op === "compare_period");
const flagging = (plan: QueryPlan) => plan.operations.some((o) => o.op === "flag_roas_gap");

/** Chỉ số mà câu trả lời nói tới (không phải mọi chỉ số plan phải tính trên đường đi). */
function metricNames(plan: QueryPlan): string[] {
  const last = metricOperation(plan.operations);
  return flagging(plan) ? ["reported_roas", "reconciled_roas"] : last ? [last.args.metric] : (comparing(plan)?.args.metrics ?? plan.metrics);
}

export function planCards(plan: QueryPlan): PlanCard[] {
  const { params } = plan;
  const last = metricOperation(plan.operations);
  const compare = comparing(plan);
  const flags = flagging(plan);
  const periods = [...new Set(plan.queries.map((q) => q.period))].sort();
  const unit = params.grain === "week" ? "weeks" : "months";

  const names = metricNames(plan);
  const scope = last?.op === "query_metric" && last.args.scope === "total" ? "One total" : "For each campaign";
  const metric: PlanCard = {
    key: "metric",
    label: "Number",
    value: names.map(metricName).join(names.length > 2 ? ", " : " vs "),
    hint: names.length === 1 && METRIC[names[0]] ? `${METRIC[names[0]].how}. ${scope}.` : `${scope}.`,
    fixes: [],
  };

  const period: PlanCard = compare
    ? { key: "period", label: "Period", value: sayPeriod(compare.args.target), hint: `Against ${sayPeriod(compare.args.base)}.`, fixes: [] }
    : periods.length > 1
      ? { key: "period", label: "Period", value: saySpan(periods), hint: `${periods.length} ${unit}, ${last?.op === "trend_analysis" ? "one by one" : "added up"}.`, fixes: [] }
      : { key: "period", label: "Period", value: sayPeriod(periods[0] ?? params.period_start), hint: undefined, fixes: ["Đổi kỳ sang tháng 9/2026"] };

  const only = params.channels?.length ? params.channels : null;
  const except = params.exclude_channels?.length ? params.exclude_channels : null;
  const channel: PlanCard = {
    key: "channels",
    label: "Channels",
    value: only ? channels(only) : except ? `All but ${channels(except)}` : "All channels",
    hint: only && except ? `Without ${channels(except)}.` : undefined,
    fixes: ["Chỉ lấy TikTok", except?.includes("facebook") ? "Không loại Facebook nữa" : "Loại thêm Facebook"],
  };

  const rule = ruleCard(plan, last, flags);
  return [metric, period, channel, ...(rule ? [rule] : [])];
}

function ruleCard(plan: QueryPlan, last: ReturnType<typeof metricOperation>, flags: boolean): PlanCard | null {
  if (flags) {
    const ratio = plan.params.low_ratio ?? 0.7;
    return { key: "rule", label: "Flag when", value: `Reconciled < ${ratio} × reported`, hint: "Only campaigns at or above the median reported ROAS.", fixes: ["Ngưỡng 80%"] };
  }
  if (last?.op === "rank_metric")
    return { key: "rule", label: "Keep", value: `Top ${last.args.limit}`, hint: last.args.direction === "desc" ? "Highest first." : "Lowest first.", fixes: ["Lấy top 5"] };
  if (last?.op === "filter_metric")
    return {
      key: "rule",
      label: "Keep",
      value: `${OPERATOR[last.args.operator]} ${amount(last.args.value, last.args.unit)}`,
      fixes: last.args.unit === "VND" ? ["Ngưỡng 300 triệu"] : [],
    };
  return null;
}

export const DOMAIN_NAME: Record<DomainId, string> = { marketing: "Marketing", sales: "Sales" };

export function sqlGroups(plan: QueryPlan): SqlGroup[] {
  const groups = new Map<string, PreparedQuery[]>();
  for (const q of plan.queries) {
    const key = q.kind === "variant" ? q.query_id : `${q.domain}|${q.sql}`;
    groups.set(key, [...(groups.get(key) ?? []), q]);
  }
  return [...groups.values()].map((queries) => {
    const periods = queries.map((q) => q.period).sort();
    const when = periods.length > 2 ? saySpan(periods) : periods.map((p) => sayPeriod(p, true)).join(", ");
    return { id: queries[0].query_id, title: `${DOMAIN_NAME[queries[0].domain]} · ${when}`, queries, variant: queries[0].kind === "variant" };
  });
}

/** Cột SQL làm nên từng chỉ số; ROAS = cột đầu chia cột sau. */
const COLUMNS: Record<string, string[]> = {
  ad_spend: ["ad_spend"],
  attributed_revenue: ["attributed_revenue"],
  reconciled_revenue: ["reconciled_revenue"],
  reported_roas: ["attributed_revenue", "ad_spend"],
  reconciled_roas: ["reconciled_revenue", "ad_spend"],
};

/** Mặt sau của thẻ: những dòng SQL làm nên thẻ đó, chép nguyên từ truy vấn sẽ chạy (không viết lại, để Analyst không
 *  duyệt nhầm 1 bản tóm tắt). Không có dòng nào thì `note` nói vì sao. */
export function sqlBehind(plan: QueryPlan, key: PlanCard["key"]): { lines: string[]; note: string } {
  const { params } = plan;
  const grep = (re: RegExp) => [...new Set(plan.queries.flatMap((q) => q.sql.split("\n")).map((l) => l.trim()).filter((l) => re.test(l)))];
  if (key === "metric") {
    const names = metricNames(plan);
    const roas = names.some((n) => n.endsWith("_roas"));
    const cols = [...new Set(names.flatMap((n) => COLUMNS[n] ?? [n]))];
    return { lines: grep(new RegExp(`\\bAS (${cols.join("|")})\\b`, "i")), note: roas ? "ROAS is revenue divided by ad spend, worked out after the queries." : "" };
  }
  if (key === "period") {
    const periods = [...new Set(plan.queries.map((q) => q.period))].sort();
    const note = periods.length > 1 ? `Runs once for each: ${periods.map((p) => sayPeriod(p, true)).join(", ")}.` : `From ${params.period_start} up to ${params.period_end}, last day not counted.`;
    return { lines: grep(/:period_(start|end)\b|_date\s*(>=|<=|<|>|BETWEEN\b)/i), note };
  }
  if (key === "channels") {
    const lines = grep(/:(exclude_)?channels\b|\bchannel\s*(=|<>|IN\b|NOT IN\b)/i);
    const only = params.channels?.length ? `channels = ${params.channels.join(", ")}` : "";
    const except = params.exclude_channels?.length ? `exclude_channels = ${params.exclude_channels.join(", ")}` : "";
    const set = [only, except].filter(Boolean).join(" · ");
    return { lines, note: !lines.length ? "This SQL has no channel line." : set || "Both lists are empty, so every channel counts." };
  }
  return { lines: [], note: "Worked out after the queries, not in the SQL." };
}
