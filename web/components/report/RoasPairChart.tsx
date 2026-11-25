"use client";
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { EvidenceRow } from "@/lib/contract";
import { sortRows } from "@/lib/evidence";
import { formatRoas } from "@/lib/format";

/** Thanh ngang cặp đôi Reported vs Reconciled ROAS theo campaign (M2). */
export function RoasPairChart({ rows, median }: { rows: EvidenceRow[]; median?: number }) {
  const data = sortRows(rows).map((r) => ({
    name: `${r.flagged ? "⚑ " : ""}${r.campaign_name}`,
    reported: r.reported_roas,
    reconciled: r.reconciled_roas,
  }));
  return (
    <div style={{ height: Math.max(196, data.length * 64 + 76) }}>
      <ResponsiveContainer width="100%" height="100%">
        {/* top 24: chừa chỗ cho nhãn "trung vị" của ReferenceLine (position top), 8 thì bị cắt chữ */}
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 24, bottom: 8 }} barGap={2}>
          <CartesianGrid horizontal={false} stroke="#eef0f3" />
          <XAxis type="number" tickFormatter={(v: number) => formatRoas(v)} fontSize={12} stroke="#788298" />
          <YAxis type="category" dataKey="name" width={170} fontSize={12} stroke="#5b6478" />
          <Tooltip formatter={(v) => formatRoas(typeof v === "number" ? v : null)} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {median !== undefined && (
            <ReferenceLine x={median} stroke="#d14343" strokeDasharray="4 4" label={{ value: `trung vị ${formatRoas(median)}`, fontSize: 11, fill: "#d14343", position: "top" }} />
          )}
          <Bar dataKey="reported" name="Reported ROAS (nền tảng báo)" fill="#94a3b8" radius={[0, 4, 4, 0]} />
          <Bar dataKey="reconciled" name="Reconciled ROAS (đối soát)" fill="#172846" radius={[0, 4, 4, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
