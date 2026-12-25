/** Số trên thẻ số / biểu đồ / câu trả lời → chữ, theo đơn vị của số. Hàm thuần. */
import type { DashUnit } from "./dashboard-rules";
import { formatInt, formatMoneyCompact, formatMoneyM, formatRoas, type MoneyScale } from "./format";
import { MISSING } from "./metric";

/** Tiền gọn theo độ lớn ("2,85 tỷ", "650 tr", "850.000 ₫", cách không ngắt dòng); `scale` ép một đơn vị (trục biểu đồ). */
function money(n: number, scale?: MoneyScale) {
  const { num, suffix } = formatMoneyCompact(n, scale);
  return suffix ? `${num}\u00a0${suffix}` : num;
}

export function format(v: number | null | undefined, unit: DashUnit, signed = false, scale?: MoneyScale): string {
  if (v === null || v === undefined) return MISSING;
  const n = signed ? Math.abs(v) : v;
  const text = unit === "VND" ? money(n, scale) : unit === "ratio" ? formatRoas(n) : unit === "percent" ? `${formatMoneyM(n * 1_000_000)}%` : formatInt(n);
  return signed && v !== 0 ? `${v > 0 ? "+" : "−"}${text}` : text.replace(/^-/, "−");
}
