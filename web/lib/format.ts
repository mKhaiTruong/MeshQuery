import type { PublishedReport } from "./contract";

const nf1 = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const nfInt = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const nfRoas = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 2 });

function pad(n: number) {
  return String(n).padStart(2, "0");
}

/** 650000000 → "650" (triệu) */
export function formatMoneyM(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return nf1.format(n / 1_000_000);
}

const nf2 = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

/** Đơn vị tiền gọn: "ty" (≥ 1 tỷ), "tr" (≥ 1 triệu), "vnd" (nhỏ hơn). */
export type MoneyScale = "ty" | "tr" | "vnd";
export function moneyScaleOf(n: number): MoneyScale {
  const a = Math.abs(n);
  return a >= 1_000_000_000 ? "ty" : a >= 1_000_000 ? "tr" : "vnd";
}

/**
 * Tiền theo đơn vị đọc tự nhiên, số và đơn vị tách riêng:
 * 2850000000 → { num: "2,85", suffix: "tỷ" } · 1000000000 → "1" "tỷ" · 650000000 → "650" "tr" · 850000 → "850.000" "₫".
 * `scale` ép một đơn vị (vd cả trục biểu đồ dùng chung). null / NaN → { num: "—" }. Số âm giữ dấu "-" của Intl.
 */
export function formatMoneyCompact(n: number | null | undefined, scale?: MoneyScale): { num: string; suffix?: string } {
  if (n === null || n === undefined || Number.isNaN(n)) return { num: "—" };
  const s = scale ?? moneyScaleOf(n);
  if (s === "ty") return { num: nf2.format(n / 1_000_000_000), suffix: "tỷ" };
  if (s === "tr") return { num: nf1.format(n / 1_000_000), suffix: "tr" };
  return { num: nfInt.format(n), suffix: "₫" };
}

/** 650000000 → "650.000.000 ₫" */
export function formatMoneyFull(n: number | null | undefined, currency = "VND"): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${nfInt.format(n)} ${currency === "VND" ? "₫" : currency}`;
}

/** Tên đọc như dòng tổng của báo cáo ("- Tổng: …"): backend kèm mã cho khỏi nhầm (rank_report.campaign_labels), giữ nguyên. */
const READS_AS_SUM = /^(tổng|cộng \d+ (tháng|tuần))$/i;

/** "TikTok Awareness (tt_awareness): …" → "TikTok Awareness: …" cho Manager đọc; 2 campaign trùng tên thì giữ mã.
 *  Báo cáo đánh cờ ROAS còn mã trong lời gốc vì Gate 2 dò từng dòng theo mã. */
export function withoutIds<R extends Pick<PublishedReport, "summary_text" | "rows" | "metric_table" | "trend_table">>(report: R): R {
  const idsOf = new Map<string, Set<string>>();
  for (const x of [...report.rows, ...(report.metric_table?.rows ?? []), ...(report.trend_table?.rows ?? [])])
    if (x.campaign_name) idsOf.set(x.campaign_name, (idsOf.get(x.campaign_name) ?? new Set()).add(x.campaign_id));
  let text = report.summary_text;
  for (const [name, ids] of idsOf) if (ids.size === 1 && !READS_AS_SUM.test(name)) text = text.replaceAll(`${name} (${[...ids][0]})`, name);
  return text === report.summary_text ? report : { ...report, summary_text: text };
}

/** Nhóm số tiền trong lời diễn giải, kể cả chuỗi xu hướng chỉ ghi đơn vị ở cuối dòng. */
export function formatSummaryMoney(text: string): string {
  return text.replace(
    /(?<![\p{L}\p{N}_.,/])(\d{4,})(?:[.,](\d+))?(?=(?:[\t \u00a0]*→[\t \u00a0]*(?:[+−-]?\d+(?:[.,]\d+)*|[–—]|không [\p{L} ]+?))*[\t \u00a0]*(?:VND|đồng|đ|₫)(?![\p{L}\p{N}_]))/giu,
    (_, integer: string, fraction?: string) => `${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ".")}${fraction ? `,${fraction}` : ""}`,
  );
}

/** 6.5 → "6,5" · 0 → "0" · null → "—" */
export function formatRoas(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  if (n === 0) return "0";
  return nfRoas.format(n);
}

/** 58210 → "58.210" */
export function formatInt(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return nfInt.format(n);
}

/** Số bất kỳ trong bảng thô */
/**
 * Postgres NUMERIC về qua JSON dạng chuỗi thập phân ("1400000000.00000000").
 * Chỉ nhận chuỗi có dấu chấm thập phân để không đổi nhầm ID / kỳ ("2026-10", "12345").
 */
const DECIMAL_STRING = /^-?\d+\.\d+$/;
export function cellNumber(v: unknown): number | null {
  if (typeof v === "number") return v;
  if (typeof v === "string" && DECIMAL_STRING.test(v)) return Number(v);
  return null;
}

export function formatCell(v: unknown): string {
  const n = cellNumber(v);
  if (n !== null) return Math.abs(n) >= 1000 ? nfInt.format(n) : nf1.format(n);
  if (v === null || v === undefined) return "—";
  return String(v);
}

/** "09:12 21/11" */
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${pad(d.getHours())}:${pad(d.getMinutes())} ${pad(d.getDate())}/${pad(d.getMonth() + 1)}`;
}

/** "09:30 21/11/2026" */
export function formatDateTimeFull(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${formatDateTime(iso)}/${d.getFullYear()}`;
}

/** Bỏ dấu tiếng Việt + lowercase, dùng để so khớp từ khóa. */
export function normalizeVi(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/đ/g, "d");
}
