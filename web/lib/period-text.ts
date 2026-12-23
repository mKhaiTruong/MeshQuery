/** Kỳ và phạm vi số liệu viết bằng chữ cho người đọc. Hàm thuần. */
import type { DashScope } from "./dashboard-rules";
import { metricLabel } from "./metric";

/** Kỳ viết bằng chữ: "2026-10" → "tháng 10/2026" · "2026-W40" → "tuần 40/2026". Dạng khác giữ nguyên. */
function periodWords(p: string): { kind: "month" | "week" | "raw"; text: string } {
  const m = /^(\d{4})-(\d{2})$/.exec(p);
  if (m) return { kind: "month", text: `${Number(m[2])}/${m[1]}` };
  const w = /^(\d{4})-W(\d{1,2})$/.exec(p);
  if (w) return { kind: "week", text: `${Number(w[2])}/${w[1]}` };
  return { kind: "raw", text: p };
}
/** Kỳ trong tiêu đề rule: 1 kỳ hoặc "kỳ gốc và kỳ so" (so sánh) → "tháng 9/2026 – 10/2026". */
export function periodTitle(period: string): string {
  const parts = period.split(" và ").map(periodWords);
  const word = (k: string) => (k === "month" ? "tháng " : k === "week" ? "tuần " : "");
  if (parts.length === 2 && parts[0].kind === parts[1].kind && parts[0].kind !== "raw") return `${word(parts[0].kind)}${parts[0].text} – ${parts[1].text}`;
  return parts.map((x) => word(x.kind) + x.text).join(" – ");
}

/**
 * Kỳ trong nhãn rule dựng → cách Manager viết: "… — 2026-09" → "tháng 9/2026", "2026-09 và 2026-10" → "tháng 9 và 10/2026".
 * Chữ và số của 1 kỳ dính nhau (dấu cách không ngắt dòng) → card hẹp không bẻ đôi kỳ.
 */
export const sayPeriods = (text: string) =>
  text.replace(/(?<![\p{L}\p{N}-])(\d{4})-(\d{2})(?: và (\d{4})-(\d{2}))?(?![\p{L}\p{N}-])/gu, (_, y1, m1, y2, m2) =>
    y2 ? `tháng\u00a0${Number(m1)}${y1 === y2 ? "" : `/${y1}`} và\u00a0${Number(m2)}/${y2}` : `tháng\u00a0${Number(m1)}/${y1}`,
  );
/** Tên điểm / chuỗi: chỉ đổi khi cả tên là 1 kỳ, tên campaign giữ nguyên. */
export const sayName = (name: string) => (/^\d{4}-\d{2}$/.test(name) ? sayPeriods(name) : name);

/** Các thẻ số nói về cái gì: "Tháng 9/2026 · 3 campaign" · "Tháng 10/2026 so với tháng 9/2026 · 4 campaign" ·
 *  "Chi phí quảng cáo · tháng 8 – 10/2026 · 4 campaign". */
export function scopeText({ metric, periods, base, campaigns }: DashScope): string {
  const span = periodTitle(periods.join(" và ")).replace(/\/(\d{4})(?= – \d+\/\1$)/, ""); // cùng năm → năm viết 1 lần
  const when = span + (base ? ` so với ${periodTitle(base)}` : "");
  const text = [metric && metricLabel(metric), when, campaigns !== undefined && `${campaigns} campaign`].filter(Boolean).join(" · ");
  return text[0].toUpperCase() + text.slice(1);
}
