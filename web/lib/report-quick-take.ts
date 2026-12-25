import type { PublishedReport } from "./contract";
import { isAdditive, mainPeriod } from "./dashboard-rules";
import { formatMoneyFull, formatRoas } from "./format";
import { decimalNumber, metricLabel } from "./metric";

export type QuickTake = { before: string; value: string; after: string };

export function reportQuickTake(report: Pick<PublishedReport, "rows" | "comparisons" | "metric_table" | "trend_table">): QuickTake | null {
  const trend = report.trend_table;
  if (trend) {
    const totals = trend.totals.map(decimalNumber);
    const last = totals.findLastIndex((value) => value !== null);
    const current = totals[last];
    if (current == null) return null;
    const previous = totals[last - 1];
    const format = trend.unit === "VND" ? formatMoneyFull : formatRoas;
    const value = (number: number) => `${format(number)}${trend.unit === "ratio" ? " lần" : ""}`;
    const direction = previous == null ? "" : current > previous ? "tăng từ" : current < previous ? "giảm từ" : "bằng";
    return {
      before: `${metricLabel(trend.metric)} kỳ ${trend.periods[last]} là `,
      value: value(current),
      after: previous == null ? "." : `, ${direction} ${value(previous)} ở kỳ ${trend.periods[last - 1]}.`,
    };
  }

  const metric = report.metric_table;
  if (metric) {
    const rows = metric.rows.flatMap((row) => {
      const value = decimalNumber(row.value);
      return value === null ? [] : [{ row, value }];
    });
    if (!rows.length) return null;
    const label = metricLabel(metric.metric);
    const adjusted = decimalNumber(metric.adjustment?.result);
    if (metric.adjustment && adjusted !== null) {
      const verb = metric.adjustment.op === "add" ? "cộng" : "trừ";
      return { before: `${label} kỳ ${metric.period} là `, value: formatMoneyFull(adjusted), after: `, sau khi ${verb} ${formatMoneyFull(decimalNumber(metric.adjustment.amount))} Manager đưa vào.` };
    }
    if (isAdditive(metric.metric)) {
      const total = rows.reduce((sum, row) => sum + row.value, 0);
      if (!Number.isFinite(total)) return null;
      return { before: `${label} trong bảng kỳ ${metric.period} có tổng là `, value: formatMoneyFull(total), after: "." };
    }
    const all = decimalNumber(metric.total);
    if (all !== null) return { before: `${label} chung kỳ ${metric.period} là `, value: `${formatRoas(all)} lần`, after: "." };
    const top = rows.reduce((best, row) => row.value > best.value ? row : best);
    const value = metric.unit === "VND" ? formatMoneyFull(top.value) : `${formatRoas(top.value)} lần`;
    return { before: `${label} cao nhất trong bảng là `, value, after: ` ở ${top.row.campaign_name ?? top.row.campaign_id}.` };
  }

  const period = mainPeriod(report);
  let take: PublishedReport["rows"][number] | undefined;
  let gap = -Infinity;
  for (const row of report.rows) {
    if (row.period !== period || !row.flagged || row.reported_roas === null || row.reconciled_roas === null) continue;
    const difference = row.reported_roas - row.reconciled_roas;
    if (difference > gap) [take, gap] = [row, difference];
  }
  if (!take) return null;
  return {
    before: `${take.campaign_name} có mức chênh lớn (`,
    value: `${formatRoas(take.reported_roas)} → ${formatRoas(take.reconciled_roas)}`,
    after: "), cần kiểm tra đo lường và đối soát đơn hàng.",
  };
}
