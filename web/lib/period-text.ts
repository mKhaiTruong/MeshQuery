/** Kỳ và phạm vi số liệu viết bằng chữ cho người đọc. Hàm thuần. */
import type { DashScope } from "./dashboard-rules";
import { formatSummaryMoney } from "./format";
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

const NB = "\u00a0"; // dấu cách không ngắt dòng: chữ và số của 1 kỳ dính nhau, card hẹp không bẻ đôi kỳ
const CODE = "\\d{4}-(?:W\\d{2}|\\d{2})(?![\\p{L}\\p{N}-])";
const LIST = new RegExp(`(?:(?:các )?kỳ )?(?<![\\p{L}\\p{N}-])(${CODE}(?:(?: → | và )${CODE})*)`, "gu");
const SPAN = /(?:kỳ )?(?<![\p{L}\p{N}/–-])(W?)(\d{2})(\/\d{4})?–W?(\d{2})\/(\d{4})(?![\p{L}\p{N}/–-])/gu;
const QUARTER = /(?:kỳ )?(?<![\p{L}\p{N}/–-])Q([1-4])\/(\d{4})(?![\p{L}\p{N}/–-])/gu;

/** "2026-08 → 2026-09" → "tháng 8 → 9/2026": loại kỳ viết 1 lần, năm viết 1 lần khi cùng năm. */
function sayList(list: string): string {
  const parts = list.split(/( → | và )/);
  const words = parts.filter((_, i) => i % 2 === 0).map((x) => ({ week: x[5] === "W", n: Number(x.slice(-2)), year: x.slice(0, 4) }));
  return words
    .map((x, i) => {
      const next = words[i + 1];
      const kind = i && words[i - 1].week === x.week ? "" : `${x.week ? "tuần" : "tháng"}${NB}`;
      const year = next?.year === x.year && next.week === x.week ? "" : `/${x.year}`;
      return kind + x.n + year + (parts[i * 2 + 1] ?? "").replace("và ", `và${NB}`);
    })
    .join("");
}

/**
 * Kỳ do code viết → cách Manager viết, trong nhãn biểu đồ và lời báo cáo: "kỳ 2026-09" → "tháng 9/2026" ·
 * "2026-09 và 2026-10" → "tháng 9 và 10/2026" · "kỳ 2026-W42" → "tuần 42/2026" · "W36–W38/2026" → "tuần 36–38/2026" · "Q3/2026" → "quý 3/2026".
 */
export const sayPeriods = (text: string) =>
  text
    .replace(LIST, (_, list: string) => sayList(list))
    .replace(SPAN, (_, week, a, y1, b, y2) => `${week ? "tuần" : "tháng"}${NB}${Number(a)}${y1 ?? ""}–${Number(b)}/${y2}`)
    .replace(QUARTER, (_, q, y) => `quý${NB}${q}/${y}`);

/** Lời báo cáo cho người đọc: tiền có dấu chấm, kỳ viết bằng chữ. Lời gốc (Gate 2 so từng chữ) giữ nguyên. */
export const saySummary = (text: string) => sayPeriods(formatSummaryMoney(text));

/** Tên điểm / chuỗi: chỉ đổi khi cả tên là 1 kỳ, tên campaign giữ nguyên. */
export const sayName = (name: string) => (/^\d{4}-(?:W\d{2}|\d{2})$/.test(name) ? sayPeriods(name) : name);

/** Nhãn trục thời gian, mỗi nhãn có `slot` px. Không đủ chỗ thì bỏ năm ("tuần 37"), vẫn thiếu thì chỉ còn số, chữ "tuần" ở nhãn đầu. */
export function axisNames(names: string[], slot: number, px = 7.2): string[] {
  const full = names.map(sayName);
  const fits = (all: string[]) => all.every((x) => x.length * px <= slot);
  if (fits(full) || !names.every((x) => sayName(x) !== x)) return full;
  const short = full.map((x) => x.replace(/\/\d{4}$/, ""));
  return fits(short) ? short : short.map((x, i) => (i ? x.replace(/^\D+/, "") : x));
}

/** Các thẻ số nói về cái gì: "Tháng 9/2026 · 3 campaign" · "Tháng 10/2026 so với tháng 9/2026 · 4 campaign" ·
 *  "Chi phí quảng cáo · tháng 8 – 10/2026 · 4 campaign". */
export function scopeText({ metric, periods, base, campaigns, rows = "campaign" }: DashScope): string {
  const span = periodTitle(periods.join(" và ")).replace(/\/(\d{4})(?= – \d+\/\1$)/, ""); // cùng năm → năm viết 1 lần
  const when = span + (base ? ` so với ${periodTitle(base)}` : "");
  const text = [metric && metricLabel(metric), when, campaigns !== undefined && `${campaigns} ${rows}`].filter(Boolean).join(" · ");
  return text[0].toUpperCase() + text.slice(1);
}
