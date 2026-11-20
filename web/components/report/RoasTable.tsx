"use client";
import { Flag, Lock } from "lucide-react";
import type { Comparison, EvidenceRow, Threshold } from "@/lib/contract";
import { flagReason, sortRows, thresholdSentence } from "@/lib/evidence";
import { formatMoneyFull, formatMoneyM, formatRoas } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Tooltip } from "@/components/ui";

export function RoasTable({
  rows,
  threshold,
  onlyFlagged,
}: {
  rows: EvidenceRow[];
  threshold?: Threshold;
  onlyFlagged?: boolean;
}) {
  const showFlags = !!threshold;
  const data = sortRows(rows).filter((r) => !onlyFlagged || r.flagged);
  return (
    <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
      <table className="w-full min-w-[760px] text-sm">
        <thead className="bg-canvas text-xs text-fg-subtle">
          <tr>
            {showFlags && (
              <th scope="col" className="w-10 px-3 py-2 text-left font-medium">
                Cờ
              </th>
            )}
            <th scope="col" className="px-3 py-2 text-left font-medium">Campaign</th>
            <th scope="col" className="px-3 py-2 text-left font-medium">Kênh</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Chi phí (tr)</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">DT nền tảng báo (tr)</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">DT đối soát (tr)</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Reported ROAS</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Reconciled ROAS</th>
          </tr>
        </thead>
        <tbody>
          {data.map((r) => {
            const why = flagReason(r, threshold);
            return (
              <tr key={`${r.period}-${r.campaign_id}`} className={cn("border-t border-divider", r.flagged && "bg-flag-row")}>
                {showFlags && (
                  <td className="px-3 py-2">
                    {r.flagged && (
                      <Tooltip content={why}>
                        <Flag className="size-4 fill-flag text-flag" aria-label="Bị đánh cờ" tabIndex={0} />
                      </Tooltip>
                    )}
                  </td>
                )}
                <td className="px-3 py-2 font-medium">
                  <Tooltip content={r.campaign_id}>
                    <span tabIndex={0}>{r.campaign_name}</span>
                  </Tooltip>
                </td>
                <td className="px-3 py-2 text-fg-subtle">{r.channel}</td>
                <Money v={r.ad_spend} c={r.currency} />
                <Money v={r.attributed_revenue} c={r.currency} />
                <Money v={r.reconciled_revenue} c={r.currency} />
                <td className="px-3 py-2 text-right tabular-nums">
                  <RoasCell v={r.reported_roas} mark={showFlags && r.reported_high ? "high" : null} why={why} />
                </td>
                <td className="px-3 py-2 text-right tabular-nums">
                  <RoasCell v={r.reconciled_roas} mark={showFlags && r.reconciled_low ? "low" : null} why={why} />
                </td>
              </tr>
            );
          })}
          {data.length === 0 && (
            <tr>
              <td colSpan={8} className="px-3 py-6 text-center text-fg-muted">
                Không có dòng nào.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function Money({ v, c }: { v: number; c: string }) {
  return (
    <td className="px-3 py-2 text-right tabular-nums">
      <Tooltip content={formatMoneyFull(v, c)}>
        <span tabIndex={0}>{formatMoneyM(v)}</span>
      </Tooltip>
    </td>
  );
}

function RoasCell({ v, mark, why }: { v: number | null; mark: "high" | "low" | null; why: string | null }) {
  if (v === null)
    return (
      <Tooltip content="Không có chi tiêu, không tính ROAS">
        <span tabIndex={0} className="text-fg-muted">
          —
        </span>
      </Tooltip>
    );
  return (
    <Tooltip content={mark ? why : null}>
      <span tabIndex={mark ? 0 : undefined} className="font-medium">
        {formatRoas(v)}
        {mark === "high" && <span className="ml-0.5 text-high">▲</span>}
        {mark === "low" && <span className="ml-0.5 text-flag">▼</span>}
      </span>
    </Tooltip>
  );
}

export function TableTitle({ period, right }: { period: string; right?: React.ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between gap-2">
      <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold">
        Kết quả {period}
        <span title="Số liệu do hệ thống tính bằng code, không sửa được">
          <Lock className="size-3.5 text-fg-muted" aria-label="Chỉ đọc" />
        </span>
      </h3>
      {right}
    </div>
  );
}

export function ThresholdSentence({ t }: { t: Threshold }) {
  return (
    <div className="mt-2 space-y-0.5 text-xs text-fg-subtle">
      <p>Ngưỡng: {thresholdSentence(t)}</p>
      <p>
        <span className="text-high">▲</span> = Reported ROAS cao · <span className="text-flag">▼</span> = Reconciled ROAS thấp ·{" "}
        <Flag className="inline size-3 fill-flag text-flag" aria-hidden /> = cả hai (bị đánh cờ)
      </p>
    </div>
  );
}

export function ComparisonTable({ items, rows }: { items: Comparison[]; rows: EvidenceRow[] }) {
  const name = Object.fromEntries(rows.map((r) => [r.campaign_id, r.campaign_name]));
  const first = items[0];
  if (!first) return null;
  return (
    <div>
      <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold">
        So sánh {first.base_period} → {first.target_period} ({first.metric === "reconciled_roas" ? "Reconciled ROAS" : first.metric})
        <Lock className="size-3.5 text-fg-muted" aria-label="Chỉ đọc" />
      </h3>
      <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
        <table className="w-full min-w-[480px] text-sm">
          <thead className="bg-canvas text-xs text-fg-subtle">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">Campaign</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">{first.base_period}</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">{first.target_period}</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Chênh</th>
            </tr>
          </thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.campaign_id + c.metric} className="border-t border-divider">
                <td className="px-3 py-2 font-medium">{name[c.campaign_id] ?? c.campaign_id}</td>
                <td className="px-3 py-2 text-right tabular-nums">{formatRoas(c.base_value)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{formatRoas(c.target_value)}</td>
                <td
                  className={cn(
                    "px-3 py-2 text-right font-medium tabular-nums",
                    c.diff !== null && c.diff > 0 && "text-success",
                    c.diff !== null && c.diff < 0 && "text-danger",
                  )}
                >
                  {c.diff === null ? "—" : `${c.diff > 0 ? "+" : c.diff < 0 ? "−" : ""}${formatRoas(Math.abs(c.diff))} ${c.diff > 0 ? "▲" : c.diff < 0 ? "▼" : ""}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
