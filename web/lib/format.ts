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

/** 650000000 → "650.000.000 ₫" */
export function formatMoneyFull(n: number | null | undefined, currency = "VND"): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${nfInt.format(n)} ${currency === "VND" ? "₫" : currency}`;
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
