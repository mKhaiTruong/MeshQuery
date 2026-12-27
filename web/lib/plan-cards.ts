/**
 * Kế hoạch (QueryPlan) → các thẻ trên bàn Analyst: app hiểu câu hỏi thế nào, viết bằng lời thường (tiếng Anh như phần còn
 * lại của UI mới). Hàm thuần. `fixes` = câu góp ý mẫu cho đúng thẻ đó, là những câu Planner đọc được
 * (backend `plan_revision.py`) nên giữ tiếng Việt. Câu nào cũng phải làm kế hoạch KHÁC đi: thẻ đang ghi tháng 9 thì không gợi
 * ý "đổi sang tháng 9". Backend tính y hệt ở `revise_examples.py`, cùng chạy `tests/fixtures/revise-examples.json`.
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

export const METRIC: Record<string, { name: string; how: string }> = {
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

const CHANNEL: Record<string, string> = { tiktok: "TikTok", facebook: "Facebook", google: "Google", email: "Email" };
/** Tháng đầu và tháng cuối có dữ liệu (catalog/data_products.yaml). */
const DATA = ["2026-08", "2026-11"];
const monthNo = (p: string) => Number(p.slice(0, 4)) * 12 + Number(p.slice(5)) - 1;
/** 2 tháng sát bên có dữ liệu. */
function otherMonths(p: string): string[] {
  if (!/^\d{4}-\d{2}$/.test(p)) return [];
  const near = [monthNo(p) - 1, monthNo(p) + 1].filter((m) => m >= monthNo(DATA[0]) && m <= monthNo(DATA[1]));
  return near.map((m) => `Đổi kỳ sang tháng ${(m % 12) + 1}/${Math.floor(m / 12)}`);
}
function otherChannels(only: string[], without: string[]): string[] {
  const kept = Object.keys(CHANNEL).filter((x) => !without.includes(x));
  const pick = (xs: string[]) => xs.map((x) => `Chỉ lấy ${CHANNEL[x]}`);
  // Đang có đúng 1 kênh → đổi sang kênh khác; đang có vài kênh → thu lại còn 1.
  if (only.length) return pick(kept.filter((x) => only.includes(x) === only.length > 1).slice(0, 2));
  return without.length ? [...pick(kept.slice(0, 1)), `Không loại ${channelNames(without.slice(0, 1))} nữa`] : ["Chỉ lấy TikTok", "Loại thêm Facebook"];
}
export const channelNames = (xs: string[]) => xs.map((x) => CHANNEL[x] ?? x).join(", ");
const channels = channelNames;

const OPERATOR: Record<FilterOperator, string> = { gt: "Over", gte: "At least", lt: "Under", lte: "At most", eq: "Exactly" };
const amount = (v: string, unit: MetricUnit) => (unit === "VND" ? formatMetricValue(v, unit) : `${decimalNumber(v)}×`);

const comparing = (plan: QueryPlan) => plan.operations.find((o) => o.op === "compare_period");
const flagging = (plan: QueryPlan) => plan.operations.some((o) => o.op === "flag_roas_gap");

/** Chỉ số mà câu trả lời nói tới (không phải mọi chỉ số plan phải tính trên đường đi). */
export function metricNames(plan: QueryPlan): string[] {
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
  const scope = { total: "One total", campaign: "For each campaign", channel: "For each channel" }[(last ?? compare)?.args.scope ?? "campaign"];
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
      ? { key: "period", label: "Period", value: saySpan(periods), hint: `${periods.length} ${unit}, ${last?.op === "trend_analysis" ? "one by one" : "added up"}.${plan.asked_range ? ` The latest of the ${plan.asked_range.periods} asked for.` : ""}`, fixes: [] }
      : { key: "period", label: "Period", value: sayPeriod(periods[0] ?? params.period_start), hint: undefined, fixes: otherMonths(periods[0] ?? "") };

  const only = params.channels?.length ? params.channels : null;
  const except = params.exclude_channels?.length ? params.exclude_channels : null;
  const channel: PlanCard = {
    key: "channels",
    label: "Channels",
    value: only ? channels(only) : except ? `All but ${channels(except)}` : "All channels",
    hint: only && except ? `Without ${channels(except)}.` : undefined,
    fixes: otherChannels(only ?? [], except ?? []),
  };

  const rule = ruleCard(plan, last, flags);
  return [metric, period, channel, ...(rule ? [rule] : [])];
}

function ruleCard(plan: QueryPlan, last: ReturnType<typeof metricOperation>, flags: boolean): PlanCard | null {
  if (flags) {
    const ratio = plan.params.low_ratio ?? 0.7;
    return { key: "rule", label: "Flag when", value: `Reconciled < ${ratio} × reported`, hint: "Only campaigns at or above the median reported ROAS.", fixes: [ratio === 0.8 ? "Ngưỡng 70%" : "Ngưỡng 80%"] };
  }
  const extra = last?.op === "query_metric" ? last.args.adjustment : undefined;
  if (extra)
    return {
      key: "rule",
      label: "Then",
      value: `${extra.op === "add" ? "Add" : "Subtract"} ${formatMetricValue(extra.amount, "VND")}`,
      hint: `The Manager’s own amount${extra.note ? ` (${extra.note})` : ""}, not in the data.`,
      fixes: [],
    };
  if (last?.op === "rank_metric" && last.args.scope === "channel") {
    const every = last.args.limit >= Object.keys(CHANNEL).length; // "kênh nào … nhất": xếp hết các kênh
    return { key: "rule", label: every ? "Sort" : "Keep", value: every ? (last.args.direction === "desc" ? "Highest first" : "Lowest first") : `Top ${last.args.limit}`, hint: every ? "Every channel is listed." : last.args.direction === "desc" ? "Highest first." : "Lowest first.", fixes: [last.args.limit === 2 ? "Lấy top 3" : "Lấy top 2"] };
  }
  if (last?.op === "rank_metric")
    return { key: "rule", label: "Keep", value: `Top ${last.args.limit}`, hint: last.args.direction === "desc" ? "Highest first." : "Lowest first.", fixes: [last.args.limit === 5 ? "Lấy top 3" : "Lấy top 5"] };
  if (last?.op === "filter_metric")
    return {
      key: "rule",
      label: "Keep",
      value: `${OPERATOR[last.args.operator]} ${amount(last.args.value, last.args.unit)}`,
      fixes: last.args.unit === "VND" ? [Number(last.args.value) === 300_000_000 ? "Ngưỡng 200 triệu" : "Ngưỡng 300 triệu"] : [],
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
