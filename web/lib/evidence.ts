import type { EvidenceRow, PreparedQuery, Threshold } from "./contract";
import { formatRoas } from "./format";

export const sortRows = (rows: EvidenceRow[]) =>
  [...rows].sort(
    (a, b) => Number(!!b.flagged) - Number(!!a.flagged) || (b.reported_roas ?? -1) - (a.reported_roas ?? -1),
  );

export function groupByPeriod<T extends { period: string }>(rows: T[]): [string, T[]][] {
  const m = new Map<string, T[]>();
  for (const r of rows) m.set(r.period, [...(m.get(r.period) ?? []), r]);
  return [...m.entries()].sort((a, b) => b[0].localeCompare(a[0]));
}

export const thresholdSentence = (t: Threshold) =>
  `Cao = Reported ROAS ≥ ${formatRoas(t.reported_roas_median)} (trung vị ${t.campaigns_with_spend} campaign có chi tiêu); ` +
  `Thấp = Reconciled ROAS < ${formatRoas(t.low_ratio)} × Reported ROAS.`;

/** Tooltip giải thích cờ của 1 dòng. */
export function flagReason(r: EvidenceRow, t?: Threshold): string | null {
  if (!t || r.reported_roas === null || r.reconciled_roas === null) return null;
  const high = r.reported_high
    ? `Cao: ${formatRoas(r.reported_roas)} ≥ ${formatRoas(t.reported_roas_median)}`
    : `Không cao: ${formatRoas(r.reported_roas)} < ${formatRoas(t.reported_roas_median)}`;
  const limit = Math.round(t.low_ratio * r.reported_roas * 100) / 100;
  const low = r.reconciled_low
    ? `Thấp: ${formatRoas(r.reconciled_roas)} < ${formatRoas(limit)}`
    : `Không thấp: ${formatRoas(r.reconciled_roas)} ≥ ${formatRoas(limit)}`;
  return `${high} · ${low}`;
}

export type DiffLine = { type: "add" | "del" | "ctx"; text: string };
export const parseDiff = (diff: string): DiffLine[] =>
  diff.split("\n").map((l) => ({
    type: l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : "ctx",
    text: l.slice(1),
  }));

/** Format SQL nhẹ: xuống dòng trước các mệnh đề chính. */
export function prettySql(sql: string): string {
  return sql
    .replace(/\s+(FROM|WHERE|GROUP BY|ORDER BY|LEFT JOIN|JOIN|HAVING)\s+/g, "\n$1 ")
    .replace(/\s+(AND)\s+/g, "\n  $1 ");
}

/** Gom query theo kỳ, kỳ mới nhất trước. */
export const groupQueries = (qs: PreparedQuery[]) => groupByPeriod(qs);
