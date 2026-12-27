/**
 * Hiển thị báo cáo INT-02 (query_metric / rank_metric / filter_metric / trend_analysis — PR #55–#66).
 * Số do code backend tính (chuỗi Decimal); FE chỉ parse để định dạng / vẽ, không tính lại.
 */
import type { DecimalString, EvidenceBundle, FilterOperator, MetricName, MetricUnit, Operation, PublishedReport } from "./contract";
import { METRIC_OPS } from "./contract";
import { formatMoneyFull, formatRoas } from "./format";

export const METRIC_LABELS: Record<MetricName, string> = {
  ad_spend: "Chi phí quảng cáo",
  attributed_revenue: "Doanh thu quy gán",
  reconciled_revenue: "Doanh thu đối soát",
  reported_roas: "Reported ROAS",
  reconciled_roas: "Reconciled ROAS",
};

export const metricLabel = (m: string) => METRIC_LABELS[m as MetricName] ?? m;

export const UNIT_LABELS: Record<MetricUnit, string> = { VND: "VND", ratio: "lần" };

const OPERATOR_LABELS: Record<FilterOperator, string> = {
  gt: ">",
  gte: "≥",
  lt: "<",
  lte: "≤",
  eq: "=",
};

/** Ký hiệu trống cho kỳ / campaign không có giá trị — cùng ký tự backend dùng trong `summary_text` (en dash). */
export const MISSING = "–";

/** "4.50" → 4.5 · null / chuỗi hỏng → null. */
export function decimalNumber(v: DecimalString | null | undefined): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** "300000000" + VND → "300.000.000 ₫" · "4.50" + ratio → "4,5" · null → "–". */
export function formatMetricValue(v: DecimalString | null | undefined, unit: MetricUnit): string {
  const n = decimalNumber(v);
  if (n === null) return MISSING;
  return unit === "VND" ? formatMoneyFull(n) : formatRoas(n);
}

/** Ngưỡng của filter_metric: "≥ 250.000.000 ₫" / "> 2,5 lần". */
export function formatThreshold(operator: FilterOperator, value: DecimalString, unit: MetricUnit): string {
  const v = formatMetricValue(value, unit);
  return `${OPERATOR_LABELS[operator] ?? operator} ${unit === "ratio" ? `${v} lần` : v}`;
}

type MetricOperation = Extract<Operation, { op: (typeof METRIC_OPS)[number] }>;

/** Op INT-02 cuối của plan (nếu có). */
export function metricOperation(ops: Operation[]): MetricOperation | null {
  const last = ops[ops.length - 1];
  return last && (METRIC_OPS as readonly string[]).includes(last.op) ? (last as MetricOperation) : null;
}

/** Nhãn dễ đọc cho op INT-02 ở ô "Phép tính" của plan; null với op khác. */
export function metricOpText(o: Operation): string | null {
  const by = "scope" in o.args && o.args.scope === "channel" ? " · theo kênh" : "";
  switch (o.op) {
    case "query_metric":
      return `${metricLabel(o.args.metric)} · ${{ total: "tổng", campaign: "theo campaign", channel: "theo kênh" }[o.args.scope]}`;
    case "rank_metric":
      return `Top ${o.args.limit} ${metricLabel(o.args.metric)} · ${o.args.direction === "desc" ? "cao nhất" : "thấp nhất"}${by}`;
    case "filter_metric":
      return `Lọc ${metricLabel(o.args.metric)} ${formatThreshold(o.args.operator, o.args.value, o.args.unit)}${by}`;
    case "trend_analysis": {
      const ps = o.args.periods;
      return `Xu hướng ${metricLabel(o.args.metric)} · ${ps.length} kỳ (${ps[0]} → ${ps[ps.length - 1]})${by}`;
    }
    default:
      return null;
  }
}

/**
 * Báo cáo INT-02: lời diễn giải do backend render tất định từ bảng, Gate 2 chỉ nhận `edited_summary`
 * đúng y bản render (PR #58, #64–#66) → FE khóa ô sửa lời.
 */
export function isDeterministicReport(x: Pick<EvidenceBundle, "metric_table" | "trend_table"> | Pick<PublishedReport, "metric_table" | "trend_table">): boolean {
  return !!(x.metric_table || x.trend_table);
}

/** So sánh 2 kỳ thuần (không kèm đánh cờ → không có thresholds): lời cũng do code viết, backend chỉ nhận đúng bản đó. */
export const isComparisonReport = (x: Pick<EvidenceBundle, "comparisons" | "thresholds">): boolean => !!x.comparisons && !x.thresholds;
