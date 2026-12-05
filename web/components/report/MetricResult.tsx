"use client";
import { BarChart3 } from "lucide-react";
import type { MetricTable, MetricUnit, Operation, TrendTable } from "@/lib/contract";
import { MISSING, formatMetricValue, formatThreshold, metricLabel } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { EmptyState } from "@/components/ui";

/**
 * Kết quả báo cáo INT-02 (PR #63–#66): `metric_table` (query / rank / filter) hoặc `trend_table` (trend).
 * Dùng chung A2 (Gate 2) và M2 (Manager). Số lấy nguyên từ backend, FE không tính lại, không sắp lại.
 * `operation` chỉ có ở Analyst (Manager không thấy plan) → thêm cột Hạng / câu ngưỡng khi biết op.
 */
export function MetricResult({
  metricTable,
  trendTable,
  operation,
}: {
  metricTable?: MetricTable | null;
  trendTable?: TrendTable | null;
  operation?: Operation | null;
}) {
  if (trendTable) return <TrendResult t={trendTable} />;
  if (metricTable) return <MetricTableResult t={metricTable} operation={operation ?? null} />;
  return null;
}

/* ───────────── metric_table ───────────── */

function MetricTableResult({ t, operation }: { t: MetricTable; operation: Operation | null }) {
  const ranked = operation?.op === "rank_metric";
  const caption =
    operation?.op === "rank_metric"
      ? `Top ${operation.args.limit} ${operation.args.direction === "desc" ? "cao nhất" : "thấp nhất"} · theo thứ tự hạng`
      : operation?.op === "filter_metric"
        ? `Chiến dịch có giá trị ${formatThreshold(operation.args.operator, operation.args.value, operation.args.unit)} · giảm dần`
        : operation?.op === "query_metric"
          ? `Theo campaign${operation.args.scope === "total" ? " (tổng nằm ở lời diễn giải)" : ""}`
          : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="text-sm font-semibold">
          {metricLabel(t.metric)} — kỳ {t.period}
        </h3>
        {caption && <span className="text-xs text-fg-subtle">{caption}</span>}
        <span className="text-xs text-fg-muted">{t.rows.length} chiến dịch</span>
      </div>

      {t.rows.length === 0 ? (
        <EmptyState icon={<BarChart3 className="size-8" />} title="Không có chiến dịch nào">
          Không có chiến dịch có giá trị cho kỳ {t.period}{operation?.op === "filter_metric" ? " thỏa điều kiện lọc" : ""}.
        </EmptyState>
      ) : (
        <>
          <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
            <table className="w-full min-w-[520px] text-sm">
              <thead className="bg-canvas text-xs text-fg-subtle">
                <tr>
                  {ranked && <th scope="col" className="w-14 px-3 py-2 text-left font-medium">Hạng</th>}
                  <th scope="col" className="px-3 py-2 text-left font-medium">Campaign</th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">Kênh</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">
                    {metricLabel(t.metric)} ({unitShort(t.unit)})
                  </th>
                </tr>
              </thead>
              <tbody>
                {t.rows.map((r, i) => (
                  <tr key={r.campaign_id} className="border-t border-divider">
                    {ranked && <td className="px-3 py-2 tabular-nums text-fg-subtle">{i + 1}</td>}
                    <td className="px-3 py-2">
                      <span className="font-medium">{r.campaign_name ?? r.campaign_id}</span>
                      {r.campaign_name && <span className="ml-1.5 text-xs text-fg-muted">{r.campaign_id}</span>}
                    </td>
                    <td className="px-3 py-2 text-fg-subtle">{r.channel ?? MISSING}</td>
                    <td className={cn("px-3 py-2 text-right tabular-nums", r.value === null && "text-fg-muted")}>
                      {formatMetricValue(r.value, t.unit)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {t.rows.some((r) => r.value === null) && (
            <p className="text-xs text-fg-muted">“{MISSING}”: không tính được (chi phí quảng cáo = 0).</p>
          )}
        </>
      )}
    </div>
  );
}

/* ───────────── trend_table ───────────── */

function TrendResult({ t }: { t: TrendTable }) {
  const hasNull = t.totals.some((v) => v === null) || t.rows.some((r) => r.values.some((v) => v === null));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="text-sm font-semibold">
          Xu hướng {metricLabel(t.metric)} — {t.periods[0]} → {t.periods[t.periods.length - 1]}
        </h3>
        <span className="text-xs text-fg-subtle">
          {t.periods.length} kỳ · {t.rows.length} chiến dịch
        </span>
      </div>

      {t.rows.length === 0 ? (
        <EmptyState icon={<BarChart3 className="size-8" />} title="Không có dữ liệu">
          Không có chiến dịch nào có số trong các kỳ {t.periods.join(", ")}.
        </EmptyState>
      ) : (
        <>
          <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
            <table className="w-full text-sm" style={{ minWidth: 280 + t.periods.length * 120 }}>
              <thead className="bg-canvas text-xs text-fg-subtle">
                <tr>
                  <th scope="col" className="px-3 py-2 text-left font-medium">Campaign</th>
                  {t.periods.map((p) => (
                    <th key={p} scope="col" className="px-3 py-2 text-right font-medium">
                      {p}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr className="border-t border-divider bg-canvas font-semibold">
                  <th scope="row" className="px-3 py-2 text-left">
                    Tổng
                  </th>
                  {t.totals.map((v, i) => (
                    <td key={i} className={cn("px-3 py-2 text-right tabular-nums", v === null && "text-fg-muted")}>
                      {formatMetricValue(v, t.unit)}
                    </td>
                  ))}
                </tr>
                {t.rows.map((r) => (
                  <tr key={r.campaign_id} className="border-t border-divider">
                    <th scope="row" className="px-3 py-2 text-left font-normal">
                      <span className="inline-flex items-center gap-2">
                        <span className="font-medium">{r.campaign_name ?? r.campaign_id}</span>
                        {r.campaign_name && <span className="text-xs text-fg-muted">{r.campaign_id}</span>}
                      </span>
                    </th>
                    {r.values.map((v, i) => (
                      <td key={i} className={cn("px-3 py-2 text-right tabular-nums", v === null && "text-fg-muted")}>
                        {formatMetricValue(v, t.unit)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {hasNull && <p className="text-xs text-fg-muted">“{MISSING}”: campaign không có số ở kỳ đó (không nội suy).</p>}
        </>
      )}
    </div>
  );
}

/* ───────────── định dạng ───────────── */

const unitShort = (u: MetricUnit) => (u === "VND" ? "₫" : "lần");
