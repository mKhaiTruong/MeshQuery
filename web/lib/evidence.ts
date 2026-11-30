import type { DomainId, EvidenceRow, PreparedQuery, Threshold } from "./contract";
import { DOMAINS } from "./contract";
import { formatRoas } from "./format";

export interface EmptyResultCopy {
  title: string;
  hint: string;
}

/**
 * Câu cho bảng ROAS khi `rows = []`, theo loại plan:
 * - 2 domain: bước đối soát Marketing ↔ Sales chưa chạy (như cũ).
 * - 1 domain (PR #52, `RawReportBuilder`): không có đối soát ROAS; có `compare_period` thì backend cũng
 *   chưa tính chênh lệch 2 kỳ → không nói "đối soát chưa chạy" vì plan vốn không có bước đó.
 * Analyst (A2) có bảng thô bên dưới; Manager (M2) chỉ có lời đã duyệt (PublishedReport không có domain_results).
 */
export function emptyResultCopy({
  audience,
  domains,
  periods = [],
  compare = false,
}: {
  audience: "analyst" | "manager";
  domains: DomainId[];
  periods?: string[];
  compare?: boolean;
}): EmptyResultCopy {
  const where =
    audience === "analyst"
      ? "Số thật của từng kỳ nằm ở bảng thô bên dưới."
      : "Nội dung đã duyệt nằm ở phần diễn giải phía trên.";
  const unique = [...new Set(domains)];
  if (unique.length !== 1) {
    return {
      title: "Chưa có số đối soát ROAS",
      hint:
        audience === "analyst"
          ? "Bước đối soát Marketing ↔ Sales chưa chạy, nên chưa có Reported / Reconciled ROAS. Kết quả thật của từng domain nằm ở bảng thô bên dưới."
          : "Báo cáo này chưa có bảng đối soát ROAS theo campaign. Nội dung đã duyệt nằm ở phần diễn giải phía trên.",
    };
  }
  const label = DOMAINS[unique[0]]?.label ?? unique[0];
  const sorted = [...new Set(periods)].sort();
  const span = sorted.length ? ` cho kỳ ${sorted.join(" và ")}` : "";
  if (compare) {
    return {
      title: "Chưa có bảng chênh lệch giữa 2 kỳ",
      hint: `Kế hoạch chỉ lấy số ${label}${span}. Với kế hoạch 1 domain, hệ thống chưa tính chênh lệch giữa 2 kỳ và không có bước đối soát ROAS. ${where}`,
    };
  }
  return {
    title: "Không có bảng đối soát ROAS",
    hint: `Kế hoạch chỉ lấy số ${label}${span}, nên không ghép Marketing ↔ Sales và không có Reported / Reconciled ROAS. ${where}`,
  };
}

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
