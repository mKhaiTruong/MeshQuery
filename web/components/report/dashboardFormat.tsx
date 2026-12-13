"use client";

import { useEffect, useRef, useState } from "react";
import { type DashUnit } from "@/lib/dashboard-rules";
import { formatInt, formatMoneyCompact, formatMoneyFull, formatMoneyM, formatRoas, type MoneyScale } from "@/lib/format";
import { MISSING } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/** Tiền gọn theo độ lớn ("2,85 tỷ", "650 tr", "850.000 ₫", cách không ngắt dòng); `scale` ép một đơn vị (trục biểu đồ). */
function money(n: number, scale?: MoneyScale) {
  const { num, suffix } = formatMoneyCompact(n, scale);
  return suffix ? `${num} ${suffix}` : num;
}

export function format(v: number | null | undefined, unit: DashUnit, signed = false, scale?: MoneyScale): string {
  if (v === null || v === undefined) return MISSING;
  const n = signed ? Math.abs(v) : v;
  const text = unit === "VND" ? money(n, scale) : unit === "ratio" ? formatRoas(n) : unit === "percent" ? `${formatMoneyM(n * 1_000_000)}%` : formatInt(n);
  return signed && v !== 0 ? `${v > 0 ? "+" : "−"}${text}` : text;
}
/** Một trục một đơn vị: số lớn nhất ≥ 1 tỷ → cả trục "tỷ", ngược lại "tr". */
export function axisScale(data: Record<string, unknown>[], keys: string[]): MoneyScale {
  const max = Math.max(0, ...data.flatMap((d) => keys.map((k) => Math.abs(Number(d[k]) || 0))));
  return max >= 1_000_000_000 ? "ty" : "tr";
}
export const tooltipText = (v: unknown, unit: DashUnit, signed?: boolean) =>
  typeof v !== "number" ? MISSING : unit === "VND" ? `${signed && v > 0 ? "+" : ""}${formatMoneyFull(v)}` : format(v, unit, signed);

/** Viền + bóng chung của thẻ số và thẻ biểu đồ (bo 12px); hover bóng đậm hơn chút. */
export const LIFT =
  "rounded-xl border border-[rgb(24_24_27/0.08)] shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_12px_rgb(24_24_27/0.05)] dark:border-report-line dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
/** Khung thẻ biểu đồ: nền khối (trắng / xanh dương sẫm ở chế độ tối). */
export const CARD = cn("overflow-hidden bg-report-card", LIFT);

/**
 * Bảng màu dashboard (thẻ số + biểu đồ): 3 màu, đồng bộ cả dashboard.
 * Navy = chuỗi chính, cam = chuỗi phụ / điểm nhấn / cảnh báo, xám = nền so sánh, kỳ cũ, phần còn lại.
 */
// Giá trị là biến CSS (app/globals.css :root / .dark) → biểu đồ đổi màu theo chế độ sáng/tối, không cần vẽ lại.
// Sáng: navy #1E3A5F, cam #E8590C… như cũ. Tối: navy #7FA6D6, cam giữ, xám #5B7493, lưới/trục sáng hơn.
export const DASH = {
  navy: "var(--dash-navy)",
  navy2: "var(--dash-navy2)",
  navy3: "var(--dash-navy3)",
  orange: "var(--dash-orange)",
  orange2: "var(--dash-orange2)",
  orangeDeep: "var(--dash-orange-deep)",
  gray: "var(--dash-gray)",
  grid: "var(--dash-grid)",
  axis: "var(--dash-axis)",
} as const;

/** Màu chỉ số (rule ở lib/dashboard-rules.ts đặt theo chỉ số) → màu dashboard, đổi lúc vẽ. */
const PALETTE: Record<string, string> = {
  "var(--color-domain-marketing)": DASH.orange, // chi phí
  "var(--color-info)": DASH.orange2, // doanh thu nền tảng báo
  "var(--color-domain-sales)": DASH.navy, // doanh thu đối soát
  "var(--color-series-reported)": DASH.orange,
  "var(--color-series-reconciled)": DASH.navy,
  "var(--color-primary)": DASH.navy,
};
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

export const recolor = (c: string) => c.replace(/var\(--color-[a-z-]+\)/g, (m) => PALETTE[m] ?? m);
/**
 * Màu chuỗi lúc vẽ: 1 chuỗi → navy; so sánh 2 kỳ (base / target) → kỳ cũ xám, kỳ mới navy; còn lại theo chỉ số (PALETTE).
 * Bản nhạt dựng bằng color-mix ở rule (vd kỳ gốc) → xám.
 */
export function seriesColor(s: { key: string; color: string }, count: number): string {
  if (s.key === "base" || s.color.startsWith("color-mix(")) return DASH.gray;
  if (s.key === "target" || count === 1) return DASH.navy;
  return recolor(s.color);
}

/** "Chi phí và doanh thu đối soát — 2026-10" → tên + kỳ. */
export const splitTitle = (t: string) => {
  const i = t.lastIndexOf(" — ");
  return i < 0 ? { main: t, period: undefined } : { main: t.slice(0, i), period: t.slice(i + 3) };
};

/** Không ngắt dòng giữa kỳ "2026-10". */
export const keepPeriods = (text: string) => text.replace(/(\d{4})-(\d{2})/g, "$1\u2060-\u2060$2");

/* ───────────── thẻ số ───────────── */

/** Số + đơn vị tách riêng ("2,85" + "tỷ", "650" + "tr") để đơn vị nhỏ hơn số. Đơn vị chốt theo giá trị cuối → CountUp chỉ đếm phần số. */
export function valueParts(v: number | null, unit: DashUnit, signed = false): { num: string; suffix?: string } {
  if (v === null) return { num: MISSING };
  const sign = signed && v !== 0 ? (v > 0 ? "+" : "−") : "";
  const n = signed ? Math.abs(v) : v;
  if (unit === "VND") {
    const m = formatMoneyCompact(n);
    return { num: sign + m.num, suffix: m.suffix };
  }
  if (unit === "percent") return { num: sign + formatMoneyM(n * 1_000_000), suffix: "%" };
  return { num: sign + (unit === "ratio" ? formatRoas(n) : formatInt(n)) };
}

/** "1.000" / "−4,85" → dấu, giá trị, số chữ số thập phân. Không phải số kiểu Việt ("—", chữ) → null. */
function parseVi(text: string) {
  const m = /^([+−-]?)(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d+))?$/.exec(text);
  if (!m) return null;
  return { sign: m[1], value: Number(m[2].replace(/\./g, "") + (m[3] ? "." + m[3] : "")), digits: m[3]?.length ?? 0 };
}

const COUNT_MS = 800;
/** Một khung hình bị nghẽn (Recharts vẽ, dev compile...) chỉ được tính tối đa chừng này ms → không nhảy cóc tới số cuối. */
const MAX_FRAME_MS = 50;

/** Số 0 cùng dấu và cùng số chữ số thập phân với giá trị cuối ("1.234,5" → "0,0"). Không phải số → giữ nguyên. */
function zeroOf(text: string) {
  const p = parseVi(text);
  return p ? p.sign + (0).toLocaleString("vi-VN", { minimumFractionDigits: p.digits, maximumFractionDigits: p.digits }) : text;
}

/**
 * Số trên thẻ đếm từ 0 lên giá trị cuối (~800ms, chậm dần), giữ đúng định dạng Việt và số chữ số thập phân của giá trị cuối.
 * Chạy mỗi lần gắn (mở ticket: Report có key theo ticketId) hoặc khi giá trị đổi; đổi tab không gắn lại thẻ → không chạy lại.
 * Chỉ bắt đầu khi thẻ thật sự hiện trên màn (IntersectionObserver), đồng hồ tính từ khung hình đầu tiên được vẽ và
 * mỗi khung hình bị nghẽn chỉ tính tối đa MAX_FRAME_MS → main thread bận lúc mở ticket không làm hiệu ứng "chạy xong" khi chưa ai thấy.
 * Giảm chuyển động / không phải số → hiện thẳng. Trình đọc màn hình chỉ đọc giá trị cuối.
 */
export function CountUp({ text }: { text: string }) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLSpanElement>(null);
  // Gắn lúc hydrate: reduce = true (server snapshot) → hiện số cuối; effect chạy lại với giá trị thật sẽ đưa về 0 rồi đếm.
  const [shown, setShown] = useState(() => (reduce ? text : zeroOf(text)));
  useEffect(() => {
    const p = parseVi(text);
    const el = ref.current;
    if (!p || reduce || p.value === 0 || !el) {
      setShown(text);
      return;
    }
    const nf = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: p.digits, maximumFractionDigits: p.digits });
    setShown(p.sign + nf.format(0));
    let raf = 0;
    let last: number | undefined;
    let elapsed = 0;
    const tick = (now: number) => {
      if (last !== undefined) elapsed += Math.min(now - last, MAX_FRAME_MS);
      last = now;
      const t = Math.min(1, elapsed / COUNT_MS);
      const eased = 1 - (1 - t) ** 3; // ease-out
      setShown(t < 1 ? p.sign + nf.format(p.value * eased) : text);
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    const io = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      io.disconnect();
      raf = requestAnimationFrame(tick);
    });
    io.observe(el);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf);
    };
  }, [text, reduce]);
  return (
    <>
      <span ref={ref} aria-hidden>
        {shown}
      </span>
      <span className="sr-only">{text}</span>
    </>
  );
}

/** 5 tông nhạt của thẻ số (theo ảnh mẫu): nền + viền cùng tông, icon đậm hơn. */
/** Mọi thẻ cùng một kiểu (nền trắng, icon + số navy); riêng thẻ "Cần chú ý" (`attention`): icon cờ + số màu cam. */
