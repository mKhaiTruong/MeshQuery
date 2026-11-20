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
export function formatCell(v: unknown): string {
  if (typeof v === "number") return Math.abs(v) >= 1000 ? nfInt.format(v) : nf1.format(v);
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
