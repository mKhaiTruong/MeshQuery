"use client";
import { memo, useEffect, useId, useMemo, useRef, useState, type ComponentType, type CSSProperties, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownRight, ArrowUpRight, CalendarDays, ChevronUp, Database, Flag, Hash, Layers, Sigma, Target, TrendingUp, Trophy, type LucideProps } from "lucide-react";
import { CHART_TYPE, type DashCard, type DashChart, type DashUnit } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import { formatInt, formatMoneyCompact, formatMoneyFull, formatMoneyM, formatRoas, type MoneyScale } from "@/lib/format";
import { MISSING } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/* Vẽ dashboard kết quả của Manager. Chọn thẻ / biểu đồ nào: lib/dashboard-rules.ts. */

/** Tiền gọn theo độ lớn ("2,85 tỷ", "650 tr", "850.000 ₫", cách không ngắt dòng); `scale` ép một đơn vị (trục biểu đồ). */
function money(n: number, scale?: MoneyScale) {
  const { num, suffix } = formatMoneyCompact(n, scale);
  return suffix ? `${num} ${suffix}` : num;
}

function format(v: number | null | undefined, unit: DashUnit, signed = false, scale?: MoneyScale): string {
  if (v === null || v === undefined) return MISSING;
  const n = signed ? Math.abs(v) : v;
  const text = unit === "VND" ? money(n, scale) : unit === "ratio" ? formatRoas(n) : unit === "percent" ? `${formatMoneyM(n * 1_000_000)}%` : formatInt(n);
  return signed && v !== 0 ? `${v > 0 ? "+" : "−"}${text}` : text;
}
/** Một trục một đơn vị: số lớn nhất ≥ 1 tỷ → cả trục "tỷ", ngược lại "tr". */
function axisScale(data: Record<string, unknown>[], keys: string[]): MoneyScale {
  const max = Math.max(0, ...data.flatMap((d) => keys.map((k) => Math.abs(Number(d[k]) || 0))));
  return max >= 1_000_000_000 ? "ty" : "tr";
}
const tooltipText = (v: unknown, unit: DashUnit, signed?: boolean) =>
  typeof v !== "number" ? MISSING : unit === "VND" ? `${signed && v > 0 ? "+" : ""}${formatMoneyFull(v)}` : format(v, unit, signed);

/** Viền + bóng chung của thẻ số và thẻ biểu đồ (bo 12px); hover bóng đậm hơn chút. */
export const LIFT =
  "rounded-xl border border-[rgb(24_24_27/0.08)] shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_12px_rgb(24_24_27/0.05)] dark:border-report-line dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
/** Khung thẻ biểu đồ: nền khối (trắng / xanh dương sẫm ở chế độ tối). */
const CARD = cn("overflow-hidden bg-report-card", LIFT);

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

const recolor = (c: string) => c.replace(/var\(--color-[a-z-]+\)/g, (m) => PALETTE[m] ?? m);
/**
 * Màu chuỗi lúc vẽ: 1 chuỗi → navy; so sánh 2 kỳ (base / target) → kỳ cũ xám, kỳ mới navy; còn lại theo chỉ số (PALETTE).
 * Bản nhạt dựng bằng color-mix ở rule (vd kỳ gốc) → xám.
 */
function seriesColor(s: { key: string; color: string }, count: number): string {
  if (s.key === "base" || s.color.startsWith("color-mix(")) return DASH.gray;
  if (s.key === "target" || count === 1) return DASH.navy;
  return recolor(s.color);
}

/** "Chi phí và doanh thu đối soát — 2026-10" → tên + kỳ. */
const splitTitle = (t: string) => {
  const i = t.lastIndexOf(" — ");
  return i < 0 ? { main: t, period: undefined } : { main: t.slice(0, i), period: t.slice(i + 3) };
};

/** Không ngắt dòng giữa kỳ "2026-10". */
const keepPeriods = (text: string) => text.replace(/(\d{4})-(\d{2})/g, "$1\u2060-\u2060$2");

/* ───────────── thẻ số ───────────── */

/** Số + đơn vị tách riêng ("2,85" + "tỷ", "650" + "tr") để đơn vị nhỏ hơn số. Đơn vị chốt theo giá trị cuối → CountUp chỉ đếm phần số. */
function valueParts(v: number | null, unit: DashUnit, signed = false): { num: string; suffix?: string } {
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
function CountUp({ text }: { text: string }) {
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
const TONES = {
  blue: { card: "", icon: "text-report-num-icon", num: "text-report-num" },
  green: { card: "", icon: "text-report-num-icon", num: "text-report-num" },
  violet: { card: "", icon: "text-report-num-icon", num: "text-report-num" },
  orange: { card: "", icon: "text-report-num-icon", num: "text-report-num" },
  red: { card: "", icon: "text-report-alert", num: "text-report-alert" },
} as const;
/** Khung thẻ số: như LIFT nhưng viền report-line, nền khối. */
const CARD_FRAME =
  "rounded-xl border border-report-line bg-report-card shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_12px_rgb(24_24_27/0.05)] dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
type ToneName = keyof typeof TONES;
const ROTATION: ToneName[] = ["blue", "green", "violet", "orange", "red"];

/** 3 cột rỗng (chỉ viền) bo góc, cao dần, đáy thẳng hàng, không trục: icon "Doanh thu đối soát" và icon đầu màn kết quả. Màu theo currentColor. */
export function OutlineBars({ className, strokeWidth = 2 }: LucideProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} className={className} aria-hidden>
      <rect x="3" y="13" width="4.5" height="7" rx="1.5" />
      <rect x="9.75" y="9" width="4.5" height="11" rx="1.5" />
      <rect x="16.5" y="4" width="4.5" height="16" rx="1.5" />
    </svg>
  );
}

/** Icon + tông theo nhãn (rule đặt nhãn ở lib/dashboard-rules.ts). Thẻ ROAS có tông cố định; thẻ khác xoay vòng 5 tông theo thứ tự. */
function cardLook(c: DashCard, i: number): { Icon: ComponentType<LucideProps>; tone: ToneName } {
  const l = c.label;
  const turn = ROTATION[i % ROTATION.length];
  if (c.attention) return { Icon: Flag, tone: "red" };
  if (l === "Chi phí") return { Icon: Database, tone: "blue" };
  if (l.startsWith("Doanh thu")) return { Icon: OutlineBars, tone: "green" };
  if (l === "Reported ROAS") return { Icon: Target, tone: "violet" };
  if (l === "Reconciled ROAS") return { Icon: Layers, tone: "orange" };
  if (l.startsWith("Tổng")) return { Icon: Sigma, tone: turn };
  if (l.startsWith("Thay đổi")) return { Icon: TrendingUp, tone: turn };
  if (l.startsWith("Cao nhất")) return { Icon: ArrowUpRight, tone: turn };
  if (l.startsWith("Thấp nhất")) return { Icon: ArrowDownRight, tone: turn };
  if (l.startsWith("Kỳ cao nhất")) return { Icon: Trophy, tone: turn };
  if (l.startsWith("Kỳ")) return { Icon: CalendarDays, tone: turn };
  return { Icon: Hash, tone: turn };
}

/** Hàng thẻ số thấp gọn, rộng bằng nhau (5 thẻ / hàng khi đủ chỗ): nền nhạt theo tông · icon 26px bên trái · số đậm · nhãn ngay dưới. Hẹp thì xuống hàng. */
export function DashboardCards({ cards }: { cards: DashCard[] }) {
  if (!cards.length) return null;
  return (
    <dl className="grid shrink-0 gap-2.5 [grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr))]">
      {cards.map((c, i) => {
        const { Icon, tone } = cardLook(c, i);
        const { num, suffix } = valueParts(c.value, c.unit, c.signed);
        return (
          <div key={c.label} className={cn("flex min-h-14 min-w-0 items-center gap-3 px-4 py-2.5", CARD_FRAME)}>
            <Icon className={cn("size-[26px] shrink-0", TONES[tone].icon)} strokeWidth={2} aria-hidden />
            <div className="flex min-w-0 flex-col">
              <dt className="truncate text-type-ui text-report-label" title={c.label}>
                {keepPeriods(c.label)}
              </dt>
              <dd className={cn("-order-1 flex items-baseline gap-1 text-type-kpi font-semibold tracking-tight tabular-nums", TONES[tone].num)}>
                <CountUp text={num} />
                {suffix && <span>{suffix}</span>}
              </dd>
              {c.delta ? (
                <dd className="truncate text-type-note text-ink-muted">
                  <Delta {...c.delta} />
                </dd>
              ) : (
                // Note dài (vd tên campaign bị gắn cờ): mờ dần cuối dòng, 1 dòng → thẻ không cao lệch; đủ nội dung ở tooltip.
                c.note && (
                  <dd className="text-fade text-type-note text-ink-muted" title={c.noteTitle ?? c.note}>
                    {c.note}
                  </dd>
                )
              )}
            </div>
          </div>
        );
      })}
    </dl>
  );
}

function Delta({ value, unit, base, good }: NonNullable<DashCard["delta"]>) {
  const Icon = value > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="flex flex-wrap items-center gap-x-1 text-type-note text-ink-muted">
      <span className={cn("inline-flex items-center gap-0.5 font-medium", good === true && "text-report-num", good === false && "text-report-alert")}>
        {value !== 0 && <Icon className="size-3.5" aria-hidden />}
        {value === 0 ? "Không đổi" : format(value, unit, true)}
      </span>
      so với {base}
    </span>
  );
}

/* ───────────── lưới biểu đồ ───────────── */

/** Cột theo campaign cần bao nhiêu px để tên nằm ngang; quá chỗ của khung → chiếm cả hàng. */
const columnsWidth = (c: DashChart) => (c.kind === "column" ? c.data.length * Math.max(...c.data.flatMap((d) => d.name.split(" ").map((w) => w.length))) * CHAR : 0);

/** Khung thấp nhất / cao nhất (px): thiếu chỗ thì cả trang cuộn, dư chỗ thì không kéo biểu đồ quá loãng. */
const PANEL = { min: 280, max: 620, fitMin: 200 };
/** Thanh ngang: cao vừa số thanh. */
const maxHeight = (c: DashChart) => (c.kind === "hbar" ? c.data.length * (c.series.length > 1 ? 110 : 64) + 90 : PANEL.max);

/**
 * Lưới biểu đồ: 1 cột → 2 cột → 3 biểu đồ cùng một hàng. Khung cao theo nội dung, giãn vào chỗ trống còn lại của màn.
 * Khung rộng, hoặc khung lẻ một mình trên hàng → hết bề ngang.
 *
 * `focus` ("Nghe báo cáo": biểu đồ của câu đang đọc, xem lib/sentence-charts). Rỗng / không có → y như thường.
 * Có → biểu đồ trong focus rõ (biểu đồ đầu có viền accent; cả hai có aria-current), biểu đồ khác mờ ~45%; trong biểu đồ đang focus,
 * điểm (thanh, cột, lát donut) / series (đường, nhóm cột) câu nhắc tới giữ màu, phần còn lại mờ.
 * Làm nổi bằng CSS (class cố định trên Cell / Line / Bar + luật <style> theo khung), KHÔNG đổi props của recharts:
 * đổi props (Cell, fillOpacity…) làm recharts tạo lượt animation mới (ẩn nhãn số trong lúc chạy) mỗi lần sang câu.
 */
export function DashboardCharts({ charts, focus, fit }: { charts: DashChart[]; focus?: readonly SentenceLink[]; /** Co các khung cho vừa chiều cao còn lại của vùng chứa (Gate 2, cột phải). */ fit?: boolean }) {
  const wide = charts.map((c) => columnsWidth(c) > 340);
  const rest = wide.filter((w) => !w).length;
  const firstNarrow = wide.indexOf(false);
  const oneRow = charts.length === 3 && rest === 3;
  const max = Math.max(PANEL.min, ...charts.map(maxHeight));
  return (
    <div className={cn("@container flex min-w-0 grow flex-col", fit ? "min-h-0 shrink" : "shrink-0")}>
      <div
        // fit: vùng chứa cuộn (overflow) cắt mọi thứ tràn ra ngoài → chừa đệm cho viền focus + bóng, khung không phóng to.
        className={cn("grid grow grid-flow-dense gap-3 @min-[620px]:auto-rows-fr @min-[620px]:grid-cols-2", fit && "dash-fit min-h-0 p-1", oneRow && "@min-[960px]:[grid-template-columns:var(--cols)]")}
        style={{ "--cols": charts.map((c) => `minmax(0, ${c.kind === "donut" ? 0.75 : 1}fr)`).join(" "), "--panel-min": `${fit ? PANEL.fitMin : PANEL.min}px`, "--panel-max": `${max}px`, ...(fit ? { "--plot-min": "110px" } : {}) } as CSSProperties}
      >
        {charts.map((c, i) => (
          <Panel
            key={c.id}
            chart={c}
            focus={focusOf(c, focus)}
            fit={fit}
            className={cn((wide[i] || (rest % 2 === 1 && i === firstNarrow)) && "@min-[620px]:col-span-2", oneRow && "@min-[960px]:col-span-1")}
          />
        ))}
      </div>
      <style>{FOCUS_TRANSITION_CSS}</style>
    </div>
  );
}

/* ───────────── focus ("Nghe báo cáo") ───────────── */

/**
 * Focus của 1 khung: none = không có focus nào; dim = có focus nhưng không phải khung này; on = khung này (primary = link đầu).
 * `points` / `series`: vị trí điểm / series được nhắc; `cells`: ô chính xác [điểm, series]; `reference`: đường trung vị.
 */
type PanelFocus =
  | { state: "none" }
  | { state: "dim" }
  | { state: "on"; primary: boolean; points: number[]; series: number[]; cells: [number, number][]; reference: boolean };

function focusOf(c: DashChart, focus: readonly SentenceLink[] | undefined): PanelFocus {
  if (!focus?.length) return { state: "none" };
  const at = focus.findIndex((l) => l.chartId === c.id);
  if (at < 0) return { state: "dim" };
  const link = focus[at];
  const names = c.data.map((d) => d.name);
  const series = c.kind === "donut" ? [] : c.series.map((s) => s.name);
  const cells = (link.cells ?? []).map(({ point, series: sr }) => [names.indexOf(point), series.indexOf(sr)] as [number, number]).filter(([i, k]) => i >= 0 && k >= 0);
  return {
    state: "on",
    primary: at === 0,
    points: link.points.map((p) => names.indexOf(p)).filter((i) => i >= 0),
    series: (link.series ?? []).map((n) => series.indexOf(n)).filter((i) => i >= 0),
    cells,
    reference: !!link.reference && "reference" in c && c.reference !== undefined,
  };
}

/**
 * Class cố định gắn vào phần tử recharts (không phụ thuộc focus → không làm recharts vẽ lại / chạy lại animation):
 * thanh / cột / lát thứ i của series k, nhãn số của ô đó (nhãn có thể bị recharts đưa ra lớp khác → mang cả điểm lẫn series),
 * layer của series k (Bar / Line), đường trung vị.
 */
const cellClass = (i: number, k?: number) => `dash-p dash-p-${i}${k === undefined ? "" : ` dash-c-${i}-${k}`}`;
const labelClass = (i: number, k: number) => `dash-l dash-l-${i}-${k} dash-lp-${i} dash-ls-${k}`;
const seriesClass = (k: number) => `dash-s dash-s-${k}`;
const REFERENCE_CLASS = "dash-ref";

/** Mỗi lần focus của 1 khung đổi → số mới → tên keyframes mới → hiệu ứng "pop" chạy lại 1 lần (không remount biểu đồ). */
let popSeq = 0;

/**
 * Luật CSS cho 1 khung đang focus, giới hạn trong khung bằng [data-dash-focus=…]:
 * - có `cells`: chỉ các ô đó rõ (fill-opacity), mọi thanh khác — kể cả series kia của cùng điểm — mờ ~30%; nhãn số theo cùng ô;
 * - không: điểm khác mờ (fill-opacity, giữ màu phân kỳ), series khác mờ (opacity của layer); đường được nhắc dày hơn;
 * - `reference`: đường trung vị dày hơn; nếu chỉ có nó thì mọi thanh mờ để đường nổi lên.
 * Phần tử vừa được làm nổi chạy "pop" (sáng lên rồi về) 1 lần; giảm chuyển động → không pop.
 */
function focusCss(scope: string, f: Extract<PanelFocus, { state: "on" }>, pop: number): string {
  const sel = `[data-dash-focus="${scope}"]`;
  const rules: string[] = [];
  const popTargets: string[] = [];
  const dim = (level: number) => {
    rules.push(`${sel} .dash-p{fill-opacity:${level}}`, `${sel} .dash-l{opacity:${level}}`);
  };
  if (f.cells.length) {
    dim(0.3);
    for (const [i, k] of f.cells) {
      rules.push(`${sel} .dash-c-${i}-${k}{fill-opacity:1}`, `${sel} .dash-l-${i}-${k}{opacity:1}`);
      popTargets.push(`.dash-c-${i}-${k}`);
    }
  } else if (f.points.length || f.series.length) {
    if (f.points.length) {
      dim(0.35);
      for (const i of f.points) rules.push(`${sel} .dash-p-${i}{fill-opacity:1}`);
    }
    if (f.series.length) {
      rules.push(`${sel} .dash-s{opacity:.35}`);
      for (const k of f.series) rules.push(`${sel} .dash-s-${k}{opacity:1}`);
      rules.push(`${sel} :is(${f.series.map((k) => `.dash-s-${k}`).join(",")}) .recharts-line-curve{stroke-width:3px}`);
    }
    // Nhãn số: rõ khi thuộc điểm và series được nhắc.
    if (!f.points.length) rules.push(`${sel} .dash-l{opacity:.35}`);
    const ps = f.points.length ? f.points.map((i) => `.dash-lp-${i}`) : [""];
    const ss = f.series.length ? f.series.map((k) => `.dash-ls-${k}`) : [""];
    for (const a of ps) for (const b of ss) rules.push(`${sel} .dash-l${a}${b}{opacity:1}`);
    if (f.points.length) popTargets.push(...f.points.map((i) => (f.series.length ? f.series.map((k) => `.dash-c-${i}-${k}`).join(",") : `.dash-p-${i}`)));
    else popTargets.push(...f.series.map((k) => `.dash-s-${k} .recharts-line-curve,.dash-s-${k} .dash-p`));
  }
  if (f.reference) {
    if (!f.cells.length && !f.points.length && !f.series.length) dim(0.3);
    rules.push(`${sel} .${REFERENCE_CLASS} line{stroke-width:2.5px}`);
    popTargets.push(`.${REFERENCE_CLASS}`);
  }
  if (popTargets.length) {
    const name = `dash-pop-${pop}`;
    rules.push(
      `@media (prefers-reduced-motion: no-preference){@keyframes ${name}{0%{filter:brightness(1.45) saturate(1.25)}100%{filter:none}}` +
        `${sel} :is(${popTargets.join(",")}){animation:${name} 350ms ease-out 1}}`,
    );
  }
  return rules.join("\n");
}

/** Chuyển 200 ms khi đổi vế; giảm chuyển động → đổi ngay. Luôn có (không đổi gì khi không focus). */
const FOCUS_TRANSITION_CSS =
  ".dash-p{transition:fill-opacity .2s}.dash-l,.dash-s{transition:opacity .2s}.dash-s .recharts-line-curve,.dash-ref line{transition:stroke-width .2s}" +
  "@media (prefers-reduced-motion: reduce){.dash-p,.dash-l,.dash-s,.dash-s .recharts-line-curve,.dash-ref line{transition:none}}";

function Panel({ chart: raw, focus, fit, className }: { chart: DashChart; focus: PanelFocus; fit?: boolean; className?: string }) {
  // Đổi màu sang bảng màu xanh ngay đầu → mọi phần (chú thích, thanh, donut) cùng màu. Memo: giữ nguyên đối tượng khi chỉ focus đổi.
  const chart: DashChart = useMemo(
    () =>
      raw.kind === "donut" ? { ...raw, color: recolor(raw.color) } : { ...raw, series: raw.series.map((s) => ({ ...s, color: seriesColor(s, raw.series.length) })) },
    [raw],
  );
  const scope = useId();
  const on = focus.state === "on" ? focus : null;
  // Khóa của focus trong khung: đổi → số pop mới (pop chạy lại 1 lần). Không đổi (vd tạm dừng, render lại) → giữ số cũ.
  const focusKey = on ? JSON.stringify([on.points, on.series, on.cells, on.reference]) : "";
  const pop = useMemo(() => (focusKey ? ++popSeq : 0), [focusKey]);
  const css = on ? focusCss(scope, on, pop) : "";
  const legend = chart.kind !== "donut" && chart.series.length > 1 ? chart.series : [];
  // Trung vị ghi ở chú thích (nhãn trên đường dễ bị cắt khi đường gần mép).
  const reference = chart.kind === "hbar" ? chart.reference : undefined;
  const { main, period } = splitTitle(chart.title);
  return (
    <section
      className={cn(
        CARD,
        "flex max-h-(--panel-max) min-h-(--panel-min) min-w-0 flex-col px-4 pt-4 pb-4 transition-[opacity,box-shadow,transform] duration-300 ease-out motion-reduce:transition-none",
        focus.state === "dim" && "opacity-45",
        // Khung chính: phóng nhẹ (chỉ transform, không đổi lưới), nổi trên khung bên cạnh. 1 cột → phóng ít hơn; giảm chuyển động → không phóng.
        on?.primary &&
          (fit
            ? "relative z-10 shadow-[0_6px_16px_-8px_rgb(0_0_0/0.4)] ring-2 ring-accent/60"
            : "relative z-10 origin-center scale-[1.015] shadow-[0_18px_40px_-18px_rgb(0_0_0/0.45)] ring-2 ring-accent/60 motion-reduce:scale-100 @min-[620px]:scale-[1.025]"),
        className,
      )}
      data-dash-focus={on ? scope : undefined}
      aria-current={on ? "true" : undefined}
    >
      {css && <style>{css}</style>}
      <header className="w-full text-center">
        <h2 className="line-clamp-2 w-full text-type-section font-semibold text-ink">{period ? `${main} ${periodTitle(period)}` : main}</h2>
        {chart.note && <p className="mt-0.5 text-type-meta text-ink-muted">{chart.note}</p>}
      </header>
      {(legend.length > 0 || reference) && (
        <ul className="mt-1.5 flex flex-wrap justify-center gap-x-4 gap-y-0.5 text-type-meta text-ink-muted">
          {legend.map((s) => (
            <li key={s.key} className="inline-flex items-center gap-1.5">
              {chart.kind === "line" ? (
                <span className={cn("w-4 border-t-2", s.dashed && "border-dashed")} style={{ borderColor: s.color }} aria-hidden />
              ) : (
                <span className="size-2.5 rounded-full" style={{ background: s.color }} aria-hidden />
              )}
              {s.name}
            </li>
          ))}
          {reference && (
            <li className="inline-flex items-center gap-1.5 font-medium text-report-alert-strong">
              <span className="w-4 border-t-[1.5px] border-dashed" style={{ borderColor: MEDIAN_RED }} aria-hidden />
              {reference.label}: {format(reference.value, chart.unit)}
            </li>
          )}
        </ul>
      )}
      <ChartFigure chart={chart} />
    </section>
  );
}

/** Phần vẽ của khung. memo: đổi focus chỉ render lại khung ngoài, không render lại recharts (không chạy lại animation). */
const ChartFigure = memo(function ChartFigure({ chart }: { chart: DashChart }) {
  return (
    <figure className="mt-3 flex flex-1 flex-col [.dash-fit_&]:min-h-0">
      <figcaption className="sr-only">
        {chart.title}
        {chart.kind === "hbar" && chart.reference && `. ${chart.reference.label}: ${format(chart.reference.value, chart.unit)}`}. Số liệu ở bảng chi tiết.
      </figcaption>
      {chart.kind === "donut" ? <Donut chart={chart} /> : chart.kind === "line" ? <Lines chart={chart} /> : chart.kind === "hbar" ? <HBars chart={chart} /> : <Columns chart={chart} />}
    </figure>
  );
});

/** Vùng vẽ: cao tối thiểu `min`, giãn theo khung. */
function Plot({ min, onSize, children }: { min: number; onSize?(w: number, h: number): void; children: ReactNode }) {
  return (
    // `--plot-min` (chế độ fit của DashboardCharts) hạ chiều cao tối thiểu để khung co theo vùng chứa.
    <div className="relative flex-1" style={{ minHeight: `var(--plot-min, ${min}px)` }}>
      <div className="absolute inset-0">
        <ResponsiveContainer width="100%" height="100%" onResize={onSize}>
          {children as React.ReactElement}
        </ResponsiveContainer>
      </div>
    </div>
  );
}

type Of<K extends DashChart["kind"]> = Extract<DashChart, { kind: K }>;
type BarsChart = Extract<DashChart, { series: unknown }> & { kind: "hbar" | "column" };

const AXIS = { fontSize: CHART_TYPE.axis, stroke: DASH.axis, tickLine: false, axisLine: false } as const;
/** Bề rộng trung bình 1 ký tự cỡ 11px. */
const CHAR = 6;
const CURSOR = { fill: "var(--color-chart-cursor)" };
const TOOLTIP = {
  contentStyle: {
    background: "var(--dash-tooltip-bg)",
    border: "1px solid var(--dash-tooltip-line)",
    borderRadius: 10,
    fontSize: CHART_TYPE.tooltip,
    padding: "8px 12px",
    color: "var(--dash-tooltip-fg)",
  },
  labelStyle: { fontWeight: 600, color: "var(--dash-tooltip-fg)" },
  itemStyle: { color: "var(--dash-tooltip-sub)", padding: 0 },
  wrapperStyle: { zIndex: 10 },
} as const;

/** Số ở đầu thanh (cả thanh âm) hoặc trên đầu cột; viền nền để không bị đường trung vị cắt qua. */
function ValueLabel(p: {
  x?: number | string;
  y?: number | string;
  width?: number | string;
  height?: number | string;
  value?: unknown;
  unit: DashUnit;
  signed?: boolean;
  top?: boolean;
  className?: string;
}) {
  if (typeof p.value !== "number") return null;
  const [x, y, w, h] = [p.x, p.y, p.width, p.height].map(Number);
  const negative = p.value < 0;
  const at = p.top
    ? { x: x + w / 2, y: y - 6, textAnchor: "middle" as const }
    : { x: negative ? Math.min(x, x + w) - 6 : Math.max(x, x + w) + 6, y: y + h / 2, dy: "0.35em", textAnchor: negative ? ("end" as const) : ("start" as const) };
  return (
    <text {...at} className={p.className} fontSize={CHART_TYPE.value} fill="var(--color-report-label)" stroke="var(--color-report-card)" strokeWidth={3} paintOrder="stroke">
      {format(p.value, p.unit, p.signed)}
    </text>
  );
}
/** Trục ẩn: vừa khít số liệu (kể cả đường tham chiếu), không làm tròn lên để thanh / cột dùng hết chỗ. */
const fitDomain = (reference = 0): [(min: number) => number, (max: number) => number] => [
  (min) => Math.min(0, min),
  (max) => Math.max(0, max, reference),
];
/** Giá trị 0 vẫn có vạch mảnh + số; null thì không vẽ. */
const zeroMark = (v: unknown) => (v === 0 ? 1 : 0);

/** Ngắt tên theo từ, mỗi dòng tối đa `max` ký tự; từ dài hơn thì ngắt giữa từ. */
function wrap(text: string, max: number): string[] {
  const size = Math.max(4, max);
  const lines: string[] = [];
  for (const word of text.split(" ").flatMap((w) => w.match(new RegExp(`.{1,${size}}`, "gu")) ?? [])) {
    const last = lines[lines.length - 1];
    if (last !== undefined && `${last} ${word}`.length <= size) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines;
}

/** Giữ tối đa `max` dòng, phần thừa thay bằng "…" (tên đủ có ở thẻ nổi và bảng). */
const clampLines = (lines: string[], max: number) => (lines.length <= max ? lines : [...lines.slice(0, max - 1), `${lines[max - 1]}…`]);

const MEDIAN_RED = DASH.orangeDeep; // đường + pill trung vị: cam đậm

/** Pill đỏ trên đầu đường trung vị: căn giữa theo x của đường; sát mép thì dịch vào trong cho khỏi tràn. */
function MedianPill({ viewBox, text, width }: { viewBox?: unknown; text: string; width: number }) {
  const box = viewBox as { x?: number; y?: number } | undefined;
  if (box?.x === undefined || box.y === undefined) return null;
  const w = text.length * 6.6 + 12;
  const h = 16;
  const cx = Math.min(Math.max(box.x, w / 2 + 1), width - w / 2 - 1);
  const top = box.y - h - 2;
  return (
    <g aria-hidden className={REFERENCE_CLASS}>
      <rect x={cx - w / 2} y={top} width={w} height={h} rx={6} fill={MEDIAN_RED} fillOpacity={0.9} />
      <text x={cx} y={top + h / 2} dy="0.35em" textAnchor="middle" fontSize={CHART_TYPE.value} fontWeight={700} fill="var(--dash-median-fg)">
        {text}
      </text>
    </g>
  );
}

function HBars({ chart, onWidth }: { chart: BarsChart; onWidth?(w: number): void }) {
  const still = !useReducedMotion();
  const many = chart.series.length > 1;
  const [size, setSize] = useState({ w: 500, h: 0 });
  const n = chart.data.length;
  // Khung hẹp → tên ngắn lại, chừa chỗ cho thanh.
  const full = chart.data.map((d) => wrap(d.name, Math.min(19, Math.max(10, Math.floor((size.w * 0.4) / 6.6)))));
  const rowHeight = Math.max(many ? 42 : 32, ...full.map((l) => l.length * 14 + 8));
  const row = size.h ? size.h / n : rowHeight;
  const names = new Map(chart.data.map((d, i) => [d.name, clampLines(full[i], Math.max(1, Math.floor(row / 14)))]));
  const longest = Math.max(...[...names.values()].flat().map((l) => l.length));
  const labelRoom = chart.unit === "VND" ? 64 : 40;
  const negative = chart.data.some((d) => chart.series.some((s) => Number(d[s.key]) < 0));
  return (
    <Plot
      min={n * rowHeight + 8}
      onSize={(w, h) => {
        setSize({ w, h });
        onWidth?.(w);
      }}
    >
      <BarChart data={chart.data} layout="vertical" margin={{ left: 0, right: 0, top: chart.kind === "hbar" && chart.reference ? 24 : 4, bottom: 4 }} barGap={2} barCategoryGap={row < 40 ? "6%" : "22%"}>
        <XAxis type="number" hide domain={fitDomain(chart.kind === "hbar" ? chart.reference?.value : 0)} padding={{ left: negative ? labelRoom : 0, right: labelRoom }} />
        <YAxis
          type="category"
          dataKey="name"
          width={longest * 6.6 + 14}
          interval={0}
          {...AXIS}
          tick={({ x, y, payload }) => {
            const lines = names.get(String(payload.value)) ?? [];
            return (
              <text x={Number(x) - 2} y={Number(y) - (lines.length - 1) * 7} textAnchor="end" fontSize={CHART_TYPE.category} fill={DASH.axis}>
                {lines.map((l, i) => (
                  <tspan key={i} x={Number(x) - 2} dy={i ? 14 : "0.35em"}>
                    {l}
                  </tspan>
                ))}
              </text>
            );
          }}
        />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit, chart.diverging), name]} cursor={CURSOR} isAnimationActive={still} />
        {chart.diverging && <ReferenceLine x={0} stroke={DASH.axis} />}
        {chart.series.map((s, k) => (
          <Bar key={s.key} className={seriesClass(k)} dataKey={s.key} name={s.name} fill={s.color} radius={[0, 4, 4, 0]} maxBarSize={36} minPointSize={zeroMark} isAnimationActive={still}>
            {/* Class cố định theo vị trí điểm (CSS focus chọn theo class); diverging thêm màu theo dấu như trước. */}
            {chart.data.map((d, i) =>
              chart.diverging ? (
                <Cell key={d.name} className={cellClass(i, k)} fill={Number(d[s.key]) < 0 ? DASH.orange : DASH.navy} />
              ) : (
                <Cell key={d.name} className={cellClass(i, k)} />
              ),
            )}
            <LabelList dataKey={s.key} content={(p) => <ValueLabel {...p} className={labelClass(Number((p as { index?: number }).index), k)} unit={chart.unit} signed={chart.diverging} />} />
          </Bar>
        ))}
        {/* Trung vị: đường đứt đỏ, đỉnh có pill đỏ ghi giá trị; tên đầy đủ ở chú thích phía trên. */}
        {chart.reference && (
          <ReferenceLine
            className={REFERENCE_CLASS}
            x={chart.reference.value}
            stroke={MEDIAN_RED}
            strokeWidth={1.5}
            strokeDasharray="4 4"
            label={(p: { viewBox?: unknown }) => <MedianPill viewBox={p.viewBox} text={format(chart.reference!.value, chart.unit)} width={size.w} />}
          />
        )}
      </BarChart>
    </Plot>
  );
}

function Columns({ chart }: { chart: BarsChart }) {
  const still = !useReducedMotion();
  const [width, setWidth] = useState(400);
  const n = chart.data.length;
  // Ít cột → ghi số trên đầu cột, bỏ trục; nhiều cột hoặc cột đôi là tiền (số rộng hơn cột) → dùng trục.
  const labelled = chart.unit === "VND" ? chart.series.length === 1 && n * 56 <= width : n * chart.series.length * 30 <= width;
  const axis = labelled ? 0 : chart.unit === "VND" ? 60 : 36;
  const maxChars = Math.floor((width - axis - 4) / n / CHAR);
  // Khung hẹp, tên phải ngắt giữa từ → thanh ngang (tên nằm cạnh thanh, đọc được).
  if (chart.data.some((d) => d.name.split(" ").some((w) => w.length > maxChars))) return <HBars chart={chart} onWidth={setWidth} />;
  const names = chart.data.map((d) => wrap(d.name, maxChars));
  const scale = axisScale(chart.data, chart.series.map((s) => s.key));
  const tickHeight = Math.max(...names.map((l) => l.length)) * 14 + 12;
  return (
    <Plot min={150 + tickHeight} onSize={setWidth}>
      <BarChart data={chart.data} margin={{ left: 0, right: 4, top: labelled ? 20 : 8, bottom: 0 }} barGap={2} barCategoryGap="20%">
        {!labelled && <CartesianGrid vertical={false} stroke={DASH.grid} />}
        <XAxis
          dataKey="name"
          interval={0}
          height={tickHeight}
          {...AXIS}
          tick={({ x, y, index }) => (
            <text x={x} y={Number(y) + 4} textAnchor="middle" fontSize={CHART_TYPE.category} fill={DASH.axis}>
              {(names[index] ?? []).map((l, i) => (
                <tspan key={i} x={x} dy={i ? 14 : "0.7em"}>
                  {l}
                </tspan>
              ))}
            </text>
          )}
        />
        <YAxis hide={labelled} domain={labelled ? fitDomain() : undefined} width={axis} {...AXIS} allowDecimals={chart.unit !== "count"} tickFormatter={(v: number) => format(v, chart.unit, false, scale)} />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} cursor={CURSOR} isAnimationActive={still} />
        {chart.series.map((s, k) => (
          <Bar key={s.key} className={seriesClass(k)} dataKey={s.key} name={s.name} fill={s.color} radius={[4, 4, 0, 0]} maxBarSize={36} minPointSize={zeroMark} isAnimationActive={still}>
            {chart.data.map((d, i) => (
              <Cell key={d.name} className={cellClass(i, k)} />
            ))}
            {labelled && <LabelList dataKey={s.key} content={(p) => <ValueLabel {...p} className={labelClass(Number((p as { index?: number }).index), k)} unit={chart.unit} top />} />}
          </Bar>
        ))}
      </BarChart>
    </Plot>
  );
}

function Lines({ chart }: { chart: Of<"line"> }) {
  const still = !useReducedMotion();
  const scale = axisScale(chart.data, chart.series.map((s) => s.key));
  return (
    <Plot min={180}>
      <LineChart data={chart.data} margin={{ left: 0, right: 16, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={DASH.grid} />
        <XAxis dataKey="name" {...AXIS} padding={{ left: 24, right: 24 }} />
        <YAxis width={chart.unit === "VND" ? 62 : 36} {...AXIS} tickFormatter={(v: number) => format(v, chart.unit, false, scale)} />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} isAnimationActive={still} />
        {chart.series.map((s, k) => (
          <Line
            key={s.key}
            className={seriesClass(k)}
            dataKey={s.key}
            name={s.name}
            stroke={s.color}
            strokeWidth={2}
            strokeDasharray={s.dashed ? "5 4" : undefined}
            dot={{ r: 4, fill: s.color, stroke: "var(--color-surface)", strokeWidth: 2, strokeDasharray: "0" }}
            activeDot={{ r: 5 }}
            connectNulls={false}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </Plot>
  );
}

/** Donut 2–5 phần: sắc độ xanh đậm → nhạt theo giá trị; giữa là tổng; chú thích dưới: chấm · tên · số · tỉ lệ. */
function Donut({ chart }: { chart: Of<"donut"> }) {
  const still = !useReducedMotion();
  const total = chart.data.reduce((a, d) => a + d.value, 0);
  // Các bậc donut (lớn → nhỏ): navy → cam → navy nhạt → xám.
  const shade = (i: number) => [DASH.navy, DASH.orange, DASH.navy3, DASH.gray, DASH.grid][i] ?? DASH.grid;
  const { num, suffix } = valueParts(total, chart.unit);
  // "Chi phí quảng cáo theo kênh" → "Tổng chi phí quảng cáo".
  const what = splitTitle(chart.title).main.split(" theo ")[0];
  return (
    // .dash-fit (DashboardCharts fit): vòng donut co theo chiều cao còn lại của khung (chú thích luôn đủ), không tràn ra ngoài.
    <div className="flex flex-1 flex-col items-center gap-4 [.dash-fit_&]:min-h-0 [.dash-fit_&]:gap-2">
      <div className="relative aspect-square w-full max-w-[220px] shrink-0 [.dash-fit_&]:min-h-[90px] [.dash-fit_&]:w-auto [.dash-fit_&]:max-w-full [.dash-fit_&]:flex-1 [.dash-fit_&]:shrink [.dash-fit_&]:basis-0 [.dash-fit_&]:max-h-[220px]">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} isAnimationActive={still} />
            <Pie data={chart.data} dataKey="value" nameKey="name" innerRadius="66%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="var(--color-report-card)" strokeWidth={2} isAnimationActive={still}>
              {chart.data.map((d, i) => (
                <Cell key={d.name} className={cellClass(i)} fill={shade(i)} />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="flex items-baseline gap-1 text-type-kpi font-semibold tracking-tight text-ink tabular-nums">
            {num}
            {suffix && <span className="text-type-meta font-medium text-ink-muted">{suffix}</span>}
          </span>
          <span className="mt-0.5 max-w-[60%] text-type-label text-ink-muted">Tổng {what.charAt(0).toLowerCase() + what.slice(1)}</span>
        </div>
      </div>
      <ul className="w-full min-w-0 shrink-0 space-y-1.5 text-type-meta [.dash-fit_&]:space-y-0.5">
        {chart.data.map((d, i) => (
          <li key={d.name} className="flex items-center gap-2">
            <span className="size-2.5 shrink-0 rounded-full" style={{ background: shade(i) }} aria-hidden />
            <span className="min-w-0 flex-1 truncate text-ink" title={d.name}>
              {d.name}
            </span>
            <span className="text-ink-muted tabular-nums">{format(d.value, chart.unit)}</span>
            <span className="w-11 text-right font-medium text-ink tabular-nums">{format((d.value / total) * 100, "percent")}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ───────────── thẻ bảng (màn kết quả Manager) ───────────── */

/**
 * Thẻ bảng cùng kiểu thẻ dashboard: header trắng (icon accent · tiêu đề · `aside`) | `action` (ẩn khi thu gọn) · mũi tên thu/mở.
 * Bấm cả header để thu/mở; thân chỉ bị ẩn → giữ trạng thái bên trong (bộ lọc, cuộn ngang).
 */
export function ReportBox({
  title,
  icon: Icon,
  aside,
  action,
  bodyClassName,
  flat,
  children,
}: {
  title: string;
  icon: ComponentType<LucideProps>;
  aside?: ReactNode;
  action?: ReactNode;
  bodyClassName?: string;
  /** Khối phụ: chỉ viền #E4E4E7, không bóng (thứ bậc thấp hơn thẻ số / biểu đồ). */
  flat?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(true);
  const id = useId();
  return (
    <section className={cn("min-w-0 overflow-hidden bg-report-card", flat ? "rounded-xl border border-report-line" : LIFT)}>
      <div className={cn("relative flex items-center gap-3 px-4 py-3", open && "border-b border-report-divider")}>
        <h2 className="flex min-w-0 flex-1 items-center">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen((o) => !o)}
            className="flex min-w-0 items-center gap-2 text-left outline-none after:absolute after:inset-0 after:rounded-t-xl focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-accent"
          >
            <Icon className="size-[18px] shrink-0 text-report-icon" aria-hidden />
            <span className="truncate text-type-section font-semibold text-report-title">{title}</span>
            {aside && <span className="hidden truncate text-type-meta font-normal text-report-muted sm:inline">{aside}</span>}
          </button>
        </h2>
        {action && open && <span className="relative z-10 flex shrink-0">{action}</span>}
        <ChevronUp
          className={cn("pointer-events-none size-4 shrink-0 text-report-faint transition-transform duration-200 motion-reduce:transition-none", !open && "rotate-180")}
          aria-hidden
        />
      </div>
      <div id={id} hidden={!open} className={cn("min-w-0 text-type-note text-report-title", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}

/** Nút lọc "Chỉ campaign bị cờ" dạng pill nhỏ; bật → nền accent-soft chữ accent. */
export function FlagPill({ on, onToggle }: { on: boolean; onToggle(): void }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onToggle}
      className={cn(
        "inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-type-meta font-medium whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent",
        on
          ? "border-accent/30 bg-accent-soft text-accent"
          : "border-report-line bg-report-card text-report-label hover:bg-report-hover dark:border-white/15 dark:bg-white/8 dark:text-[#DCE6F2] dark:hover:bg-white/12",
      )}
    >
      <Flag className={cn("size-3.5", on ? "fill-accent/20" : "text-report-flag")} aria-hidden />
      Chỉ campaign bị cờ
    </button>
  );
}
