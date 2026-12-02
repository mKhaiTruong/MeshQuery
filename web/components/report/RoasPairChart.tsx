"use client";
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { EvidenceRow } from "@/lib/contract";
import { sortRows } from "@/lib/evidence";
import { formatRoas } from "@/lib/format";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/** Thanh ngang cặp đôi Reported vs Reconciled ROAS theo campaign (M2). */
export function RoasPairChart({ rows, median }: { rows: EvidenceRow[]; median?: number }) {
  const data = sortRows(rows).map((r) => ({
    name: `${r.flagged ? "⚑ " : ""}${r.campaign_name}`,
    reported: r.reported_roas,
    reconciled: r.reconciled_roas,
  }));
  const reduceMotion = useReducedMotion();
  const flagged = rows.filter((r) => r.flagged).length;
  const summary =
    `Biểu đồ cột ngang so sánh Reported ROAS (nền tảng báo) và Reconciled ROAS (đối soát) của ${data.length} campaign` +
    (median !== undefined ? `, đường trung vị Reported ROAS ${formatRoas(median)}` : "") +
    (flagged > 0 ? `, ${flagged} campaign bị gắn cờ cần chú ý` : "") +
    ". Số liệu từng campaign ở bảng chi tiết bên dưới.";
  return (
    <figure>
      <figcaption className="sr-only">{summary}</figcaption>
      <div style={{ height: Math.max(196, data.length * 64 + 76) }}>
        <ResponsiveContainer width="100%" height="100%">
          {/* top 24: chừa chỗ cho nhãn "trung vị" của ReferenceLine (position top), 8 thì bị cắt chữ */}
          <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 24, bottom: 8 }} barGap={2}>
            <CartesianGrid horizontal={false} stroke="var(--color-chart-grid)" />
            <XAxis type="number" tickFormatter={(v: number) => formatRoas(v)} fontSize={12} stroke="var(--color-chart-axis)" />
            <YAxis type="category" dataKey="name" width={170} fontSize={12} stroke="var(--color-chart-label)" />
            <Tooltip formatter={(v) => formatRoas(typeof v === "number" ? v : null)} isAnimationActive={!reduceMotion} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {median !== undefined && (
              <ReferenceLine x={median} stroke="var(--color-danger)" strokeDasharray="4 4" label={{ value: `trung vị ${formatRoas(median)}`, fontSize: 12, fill: "var(--color-danger)", position: "top" }} />
            )}
            <Bar dataKey="reported" name="Reported ROAS (nền tảng báo)" fill="var(--color-series-reported)" radius={[0, 4, 4, 0]} isAnimationActive={!reduceMotion} />
            <Bar dataKey="reconciled" name="Reconciled ROAS (đối soát)" fill="var(--color-series-reconciled)" radius={[0, 4, 4, 0]} isAnimationActive={!reduceMotion} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
