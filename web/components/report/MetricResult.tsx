"use client";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarChart3 } from "lucide-react";
import type { MetricTable, MetricUnit, Operation, TrendTable } from "@/lib/contract";
import { formatMoneyFull, formatMoneyM, formatRoas } from "@/lib/format";
import { MISSING, decimalNumber, formatMetricValue, formatThreshold, metricLabel } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { EmptyState } from "@/components/ui";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/**
 * Kết quả báo cáo INT-02 (PR #63–#66): `metric_table` (query / rank / filter) hoặc `trend_table` (trend).
 * Dùng chung A2 (Gate 2) và M2 (Manager). Số lấy nguyên từ backend, FE không tính lại, không sắp lại.
 * `operation` chỉ có ở Analyst (Manager không thấy plan) → thêm cột Hạng / câu ngưỡng khi biết op.
 */
export function MetricResult({
  metricTable,
  trendTable,
  operation,
  chart = false,
}: {
  metricTable?: MetricTable | null;
  trendTable?: TrendTable | null;
  operation?: Operation | null;
  /** M2: vẽ thêm biểu đồ phía trên bảng. */
  chart?: boolean;
}) {
  if (trendTable) return <TrendResult t={trendTable} chart={chart} />;
  if (metricTable) return <MetricTableResult t={metricTable} operation={operation ?? null} chart={chart} />;
  return null;
}

/* ───────────── metric_table ───────────── */

function MetricTableResult({ t, operation, chart }: { t: MetricTable; operation: Operation | null; chart: boolean }) {
  const ranked = operation?.op === "rank_metric";
  const caption =
    operation?.op === "rank_metric"
      ? `Top ${operation.args.limit} ${operation.args.direction === "desc" ? "cao nhất" : "thấp nhất"} · theo thứ tự hạng`
      : operation?.op === "filter_metric"
        ? `Chiến dịch có giá trị ${formatThreshold(operation.args.operator, operation.args.value, operation.args.unit)} · giảm dần`
        : operation?.op === "query_metric"
          ? `Theo campaign${operation.args.scope === "total" ? " (tổng nằm ở lời diễn giải)" : ""}`
          : null;
  const plotted = t.rows.filter((r) => decimalNumber(r.value) !== null);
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
          {chart && plotted.length > 0 && <MetricBarChart t={t} />}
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

function MetricBarChart({ t }: { t: MetricTable }) {
  // Giữ thứ tự backend (hạng / giảm dần / campaign_id); dòng null không vẽ (không có cột 0 giả).
  const data = t.rows
    .map((r) => ({ name: r.campaign_name ?? r.campaign_id, value: decimalNumber(r.value) }))
    .filter((d) => d.value !== null);
  const reduceMotion = useReducedMotion();
  const omitted = t.rows.length - data.length;
  const summary =
    `Biểu đồ cột ngang ${metricLabel(t.metric)} kỳ ${t.period} của ${data.length} chiến dịch, cùng thứ tự với bảng bên dưới.` +
    (omitted > 0 ? ` ${omitted} chiến dịch không tính được nên không vẽ.` : "");
  return (
    <figure>
      <figcaption className="sr-only">{summary}</figcaption>
      <div style={{ height: Math.max(140, data.length * 40 + 48) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 8, bottom: 8 }}>
            <CartesianGrid horizontal={false} stroke="var(--color-chart-grid)" />
            <XAxis type="number" tickFormatter={(v: number) => axisTick(v, t.unit)} fontSize={12} stroke="var(--color-chart-axis)" />
            <YAxis type="category" dataKey="name" width={170} fontSize={12} stroke="var(--color-chart-label)" />
            <Tooltip formatter={(v) => [tooltipValue(v, t.unit), metricLabel(t.metric)]} cursor={{ fill: "var(--color-chart-cursor)" }} isAnimationActive={!reduceMotion} />
            <Bar dataKey="value" name={metricLabel(t.metric)} fill="var(--color-primary)" radius={[0, 4, 4, 0]} maxBarSize={22} isAnimationActive={!reduceMotion} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

/* ───────────── trend_table ───────────── */

// Bảng màu phân loại 8 ô (thứ tự cố định, đã chạy validator: CVD / normal-vision PASS; contrast WARN → luôn có bảng số).
const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const MAX_LINES = SERIES.length;

function TrendResult({ t, chart }: { t: TrendTable; chart: boolean }) {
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
          {chart && <TrendChart t={t} />}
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
                {t.rows.map((r, idx) => (
                  <tr key={r.campaign_id} className="border-t border-divider">
                    <th scope="row" className="px-3 py-2 text-left font-normal">
                      <span className="inline-flex items-center gap-2">
                        {chart && idx < MAX_LINES && <span className="size-2.5 shrink-0 rounded-full" style={{ background: SERIES[idx] }} aria-hidden />}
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

function TrendChart({ t }: { t: TrendTable }) {
  // Màu theo campaign (thứ tự campaign_id của backend), không theo hạng. Quá 8 campaign → chỉ vẽ 8 đầu, bảng vẫn đủ.
  const series = t.rows.slice(0, MAX_LINES);
  const reduceMotion = useReducedMotion();
  const data = t.periods.map((p, i) => {
    const point: Record<string, string | number | null> = { period: p };
    series.forEach((r) => (point[r.campaign_id] = decimalNumber(r.values[i])));
    return point;
  });
  const summary =
    `Biểu đồ đường xu hướng ${metricLabel(t.metric)} qua ${t.periods.length} kỳ, từ ${t.periods[0]} đến ${t.periods[t.periods.length - 1]}, ` +
    (t.rows.length > MAX_LINES ? `vẽ ${MAX_LINES} chiến dịch đầu trong tổng số ${t.rows.length}.` : `${series.length} chiến dịch.`) +
    " Số liệu từng kỳ ở bảng bên dưới.";
  return (
    <figure className="space-y-1">
      <figcaption className="sr-only">{summary}</figcaption>
      <div style={{ height: 280 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ left: 8, right: 24, top: 8, bottom: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--color-chart-grid)" />
            <XAxis dataKey="period" fontSize={12} stroke="var(--color-chart-axis)" />
            <YAxis tickFormatter={(v: number) => axisTick(v, t.unit)} fontSize={12} stroke="var(--color-chart-axis)" width={64} />
            <Tooltip formatter={(v, name) => [tooltipValue(v, t.unit), String(name)]} isAnimationActive={!reduceMotion} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {series.map((r, i) => (
              <Line
                key={r.campaign_id}
                dataKey={r.campaign_id}
                name={r.campaign_name ?? r.campaign_id}
                stroke={SERIES[i]}
                strokeWidth={2}
                dot={{ r: 4, strokeWidth: 2, fill: "#fff" }}
                activeDot={{ r: 5 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      {t.rows.length > MAX_LINES && (
        // Câu này đã có trong figcaption → ẩn khỏi screen reader để không đọc 2 lần.
        <p className="text-xs text-fg-muted" aria-hidden>
          Biểu đồ vẽ {MAX_LINES}/{t.rows.length} campaign đầu; bảng bên dưới có đủ.
        </p>
      )}
    </figure>
  );
}

/* ───────────── định dạng ───────────── */

const unitShort = (u: MetricUnit) => (u === "VND" ? "₫" : "lần");

function axisTick(v: number, unit: MetricUnit): string {
  return unit === "VND" ? `${formatMoneyM(v)} tr` : formatRoas(v);
}

function tooltipValue(v: unknown, unit: MetricUnit): string {
  if (typeof v !== "number") return MISSING;
  return unit === "VND" ? formatMoneyFull(v) : `${formatRoas(v)} lần`;
}
