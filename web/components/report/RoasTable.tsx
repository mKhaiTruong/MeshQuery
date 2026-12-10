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
  embedded,
}: {
  rows: EvidenceRow[];
  threshold?: Threshold;
  onlyFlagged?: boolean;
  /** Gate 2: nằm trong mảng có sẵn viền → bỏ khung riêng, cột gọn, số chữ mono, cột Campaign đứng yên khi cuộn ngang. */
  embedded?: boolean;
}) {
  const showFlags = !!threshold;
  const data = sortRows(rows).filter((r) => !onlyFlagged || r.flagged);
  return (
    <div className={cn("overflow-x-auto", embedded ? "scrollbar-subtle" : "rounded-[var(--radius-md)] border border-report-line")}>
      <table
        className={cn(
          "w-full text-sm",
          embedded
            ? "min-w-[640px] [&_td]:px-2 [&_td>span]:align-middle [&_th]:px-2 [&_tr>:first-child]:pl-4 [&_tr>:last-child]:pr-4"
            : "min-w-[760px]",
          // Tooltip 2 cột cuối canh mép phải, không thì phần ẩn tràn ra làm bảng có thanh cuộn ngang thừa.
          embedded && "[&_td:nth-last-child(-n+2)_[role=tooltip]]:right-0 [&_td:nth-last-child(-n+2)_[role=tooltip]]:left-auto [&_td:nth-last-child(-n+2)_[role=tooltip]]:translate-x-0",
        )}
      >
        <thead className="bg-report-sub text-xs text-report-muted dark:text-report-label [&_th]:h-9 [&_th]:py-0 [&_th]:align-middle">
          <tr>
            {showFlags && (
              <th scope="col" className="w-10 px-3 py-2 text-left font-medium">
                Cờ
              </th>
            )}
            <th scope="col" className={cn("px-3 py-2 text-left font-medium", embedded && "sticky left-0 z-10 bg-report-sub")}>Campaign</th>
            <th scope="col" className="px-3 py-2 text-left font-medium">Kênh</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Chi phí (tr)</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{embedded ? "DT nền tảng (tr)" : "DT nền tảng báo (tr)"}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">DT đối soát (tr)</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Reported ROAS</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Reconciled ROAS</th>
          </tr>
        </thead>
        <tbody>
          {data.map((r) => {
            const why = flagReason(r, threshold);
            return (
              <tr
                key={`${r.period}-${r.campaign_id}`}
                className={cn(
                  "group h-11 border-t border-report-divider text-report-title transition-colors [&>td]:py-0",
                  // Dòng bị cờ: nền đỏ rất nhạt + vạch trái 3px đỏ nhạt.
                  r.flagged ? "bg-report-flag-row [&>td:first-child]:shadow-[inset_3px_0_0_var(--color-report-flag-bar)]" : "hover:bg-report-hover",
                )}
              >
                {showFlags && (
                  <td className="px-3 py-2">
                    {r.flagged ? (
                      <Tooltip content={why}>
                        <Flag className="size-4 fill-report-flag text-report-flag" aria-label="Bị đánh cờ" tabIndex={0} />
                      </Tooltip>
                    ) : (
                      embedded && <span className="text-report-faint">—</span>
                    )}
                  </td>
                )}
                <td className={cn("px-3 py-2 font-medium text-report-title", embedded && cn("sticky left-0 z-10", r.flagged ? "bg-report-flag-row" : "bg-report-card group-hover:bg-report-hover"))}>
                  <Tooltip content={r.campaign_id}>
                    <span tabIndex={0}>{r.campaign_name}</span>
                  </Tooltip>
                </td>
                <td className="px-3 py-2">
                  {/* Chip kênh: chỉ viết hoa chữ đầu lúc hiển thị. */}
                  <span className="inline-flex rounded-full bg-report-chip px-2 py-0.5 text-xs leading-4 whitespace-nowrap text-report-chip-fg">
                    {r.channel ? r.channel.charAt(0).toUpperCase() + r.channel.slice(1) : "—"}
                  </span>
                </td>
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
        {mark === "high" && <span className="ml-1 text-[10px] text-report-up">▲</span>}
        {mark === "low" && <span className="ml-1 text-[10px] text-report-flag">▼</span>}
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

export function ThresholdSentence({ t, className = "mt-2 space-y-0.5" }: { t: Threshold; className?: string }) {
  return (
    <div className={cn("text-xs text-report-muted dark:text-report-label", className)}>
      <p>Ngưỡng: {thresholdSentence(t)}</p>
      <p>
        <span className="text-report-up">▲</span> = Reported ROAS cao · <span className="text-report-flag">▼</span> = Reconciled ROAS thấp ·{" "}
        <Flag className="inline size-3 fill-report-flag text-report-flag" aria-hidden /> = cả hai (bị đánh cờ)
      </p>
    </div>
  );
}

export const comparisonTitle = (c: Comparison) =>
  `${c.base_period} → ${c.target_period} (${c.metric === "reconciled_roas" ? "Reconciled ROAS" : c.metric})`;

/** `embedded` (Gate 2): nằm trong bảng có sẵn viền và tiêu đề → bỏ khung, tiêu đề, dòng thoáng như RoasTable. */
export function ComparisonTable({ items, rows, embedded }: { items: Comparison[]; rows: EvidenceRow[]; embedded?: boolean }) {
  const name = Object.fromEntries(rows.map((r) => [r.campaign_id, r.campaign_name]));
  const first = items[0];
  if (!first) return null;
  const table = (
    <div className={cn("overflow-x-auto", !embedded && "rounded-[var(--radius-md)] border border-report-line")}>
      <table className={cn("w-full min-w-[480px] text-sm", embedded && "[&_td]:py-2 [&_td.tabular-nums]:font-mono [&_tr>:first-child]:pl-4 [&_tr>:last-child]:pr-4")}>
        <thead className="bg-report-sub text-xs text-report-label">
          <tr>
            <th scope="col" className="px-3 py-2 text-left font-medium">Campaign</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{first.base_period}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{first.target_period}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Chênh</th>
          </tr>
        </thead>
        <tbody>
          {items.map((c) => (
            <tr key={c.campaign_id + c.metric} className="border-t border-report-divider">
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
  );
  if (embedded) return table;
  return (
    <div>
      <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold">
        So sánh {comparisonTitle(first)}
        <Lock className="size-3.5 text-fg-muted" aria-label="Chỉ đọc" />
      </h3>
      {table}
    </div>
  );
}
