"use client";
import { useState, type CSSProperties, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowDownRight, ArrowUpRight, Flag } from "lucide-react";
import type { DashCard, DashChart, DashUnit } from "@/lib/dashboard-rules";
import { formatInt, formatMoneyFull, formatMoneyM, formatRoas } from "@/lib/format";
import { MISSING } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/* Vẽ dashboard kết quả của Manager. Chọn thẻ / biểu đồ nào: lib/dashboard-rules.ts. */

function format(v: number | null | undefined, unit: DashUnit, signed = false): string {
  if (v === null || v === undefined) return MISSING;
  const n = signed ? Math.abs(v) : v;
  const text = unit === "VND" ? `${formatMoneyM(n)} tr` : unit === "ratio" ? formatRoas(n) : unit === "percent" ? `${formatMoneyM(n * 1_000_000)}%` : formatInt(n);
  return signed && v !== 0 ? `${v > 0 ? "+" : "−"}${text}` : text;
}
const tooltipText = (v: unknown, unit: DashUnit, signed?: boolean) =>
  typeof v !== "number" ? MISSING : unit === "VND" ? `${signed && v > 0 ? "+" : ""}${formatMoneyFull(v)}` : format(v, unit, signed);

/** Khung thẻ số và biểu đồ: viền rất nhạt, bóng xám lệch xuống phải. Khe ngang = dọc = 10px (gap-2.5; giữa thẻ số và biểu đồ: mb-1 + khe 6px của trang). */
const CARD = "overflow-hidden rounded-[10px] border border-slate-200 bg-surface shadow-[4px_4px_12px_rgb(16_26_52/0.34)]";

/** Không ngắt dòng giữa kỳ "2026-10". */
const keepPeriods = (text: string) => text.replace(/(\d{4})-(\d{2})/g, "$1\u2060-\u2060$2");

/* ───────────── thẻ số ───────────── */

/** Số thẻ mỗi hàng theo bề ngang: 4 thẻ → 2+2 rồi 4; 5 thẻ → 3+2 rồi 5 (không để 1 thẻ lẻ khi đủ chỗ). */
const cardBasis = (n: number) =>
  n === 4
    ? "flex-[1_1_calc(50%-12px)] @min-[620px]:flex-[1_1_140px]"
    : n === 5
      ? "flex-[1_1_140px] @min-[480px]:flex-[1_1_calc(33.3%-12px)] @min-[760px]:flex-[1_1_140px]"
      : "flex-[1_1_140px]";

/** Một hàng thẻ trải đều bề ngang: số ở trên, tên ở dưới. Hẹp thì xuống hàng; hàng cuối thiếu thẻ → các thẻ giãn ra. */
export function DashboardCards({ cards }: { cards: DashCard[] }) {
  if (!cards.length) return null;
  return (
    <div className="@container mb-1 shrink-0">
      <dl className="flex flex-wrap gap-2.5">
        {cards.map((c) => (
          <div key={c.label} className={cn(CARD, "flex min-w-0 flex-wrap content-center items-center justify-between gap-x-2 px-4 py-2", cardBasis(cards.length))}>
            <dt className="text-xs text-fg-subtle">{keepPeriods(c.label)}</dt>
            <dd className="-order-1 flex basis-full items-center gap-2 text-xl leading-7 font-semibold tracking-tight">
              {c.attention && <Flag className="size-4 fill-flag text-flag" aria-hidden />}
              {format(c.value, c.unit, c.signed)}
            </dd>
            {(c.delta || c.note) && <dd className="text-xs text-fg-subtle">{c.delta ? <Delta {...c.delta} /> : c.note}</dd>}
          </div>
        ))}
      </dl>
    </div>
  );
}

function Delta({ value, unit, base, good }: NonNullable<DashCard["delta"]>) {
  const Icon = value > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="flex flex-wrap items-center gap-x-1 text-xs text-fg-subtle">
      <span className={cn("inline-flex items-center gap-0.5 font-medium", good === true && "text-success", good === false && "text-danger")}>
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
const PANEL = { min: 280, max: 620 };
/** Thanh ngang: cao vừa số thanh. */
const maxHeight = (c: DashChart) => (c.kind === "hbar" ? c.data.length * (c.series.length > 1 ? 110 : 64) + 90 : PANEL.max);

/**
 * Lưới biểu đồ: 1 cột → 2 cột → 3 biểu đồ cùng một hàng. Khung cao theo nội dung, giãn vào chỗ trống còn lại của màn.
 * Khung rộng, hoặc khung lẻ một mình trên hàng → hết bề ngang.
 */
export function DashboardCharts({ charts }: { charts: DashChart[] }) {
  const wide = charts.map((c) => columnsWidth(c) > 340);
  const rest = wide.filter((w) => !w).length;
  const firstNarrow = wide.indexOf(false);
  const oneRow = charts.length === 3 && rest === 3;
  const max = Math.max(PANEL.min, ...charts.map(maxHeight));
  return (
    <div className="@container mb-2.5 flex min-w-0 shrink-0 grow flex-col">
      <div
        className={cn("grid grow grid-flow-dense gap-2.5 @min-[620px]:auto-rows-fr @min-[620px]:grid-cols-2", oneRow && "@min-[960px]:[grid-template-columns:var(--cols)]")}
        style={{ "--cols": charts.map((c) => `minmax(0, ${c.kind === "donut" ? 0.75 : 1}fr)`).join(" "), "--panel-min": `${PANEL.min}px`, "--panel-max": `${max}px` } as CSSProperties}
      >
        {charts.map((c, i) => (
          <Panel
            key={c.title}
            chart={c}
            className={cn((wide[i] || (rest % 2 === 1 && i === firstNarrow)) && "@min-[620px]:col-span-2", oneRow && "@min-[960px]:col-span-1")}
          />
        ))}
      </div>
    </div>
  );
}

function Panel({ chart, className }: { chart: DashChart; className?: string }) {
  const legend = chart.kind !== "donut" && chart.series.length > 1 ? chart.series : [];
  return (
    <section className={cn(CARD, "flex max-h-(--panel-max) min-h-(--panel-min) min-w-0 flex-col px-4 pt-2.5 pb-3", className)}>
      <header className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-[13px] leading-5 font-semibold">{keepPeriods(chart.title)}</h2>
        {chart.note && <span className="text-xs text-fg-subtle">{chart.note}</span>}
      </header>
      {(legend.length > 0 || (chart.kind === "hbar" && chart.reference)) && (
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-fg-subtle">
          {legend.map((s) => (
            <li key={s.key} className="inline-flex items-center gap-1.5">
              {chart.kind === "line" ? (
                <span className={cn("w-4 border-t-2", s.dashed && "border-dashed")} style={{ borderColor: s.color }} aria-hidden />
              ) : (
                <span className="size-2.5 rounded-[3px]" style={{ background: s.color }} aria-hidden />
              )}
              {s.name}
            </li>
          ))}
          {chart.kind === "hbar" && chart.reference && (
            <li className="inline-flex items-center gap-1.5">
              <span className="h-3 border-l-2 border-danger" aria-hidden />
              {chart.reference.label}: {format(chart.reference.value, chart.unit)}
            </li>
          )}
        </ul>
      )}
      <figure className="mt-2 flex flex-1 flex-col">
        <figcaption className="sr-only">{chart.title}. Số liệu ở bảng chi tiết.</figcaption>
        {chart.kind === "donut" ? <Donut chart={chart} /> : chart.kind === "line" ? <Lines chart={chart} /> : chart.kind === "hbar" ? <HBars chart={chart} /> : <Columns chart={chart} />}
      </figure>
    </section>
  );
}

/** Vùng vẽ: cao tối thiểu `min`, giãn theo khung. */
function Plot({ min, onSize, children }: { min: number; onSize?(w: number, h: number): void; children: ReactNode }) {
  return (
    <div className="relative flex-1" style={{ minHeight: min }}>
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

const AXIS = { fontSize: 12, stroke: "var(--color-chart-axis)", tickLine: false, axisLine: false } as const;
/** Bề rộng trung bình 1 ký tự cỡ 11px. */
const CHAR = 6;
const CURSOR = { fill: "var(--color-chart-cursor)" };
const TOOLTIP = {
  contentStyle: { border: "1px solid var(--color-border)", borderRadius: 10, fontSize: 12, padding: "8px 12px" },
  labelStyle: { fontWeight: 600, color: "var(--color-fg)" },
  itemStyle: { color: "var(--color-fg-subtle)", padding: 0 },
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
}) {
  if (typeof p.value !== "number") return null;
  const [x, y, w, h] = [p.x, p.y, p.width, p.height].map(Number);
  const negative = p.value < 0;
  const at = p.top
    ? { x: x + w / 2, y: y - 6, textAnchor: "middle" as const }
    : { x: negative ? Math.min(x, x + w) - 6 : Math.max(x, x + w) + 6, y: y + h / 2, dy: "0.35em", textAnchor: negative ? ("end" as const) : ("start" as const) };
  return (
    <text {...at} fontSize={11} fill="var(--color-fg-subtle)" stroke="var(--color-surface)" strokeWidth={3} paintOrder="stroke">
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
      <BarChart data={chart.data} layout="vertical" margin={{ left: 0, right: 0, top: 4, bottom: 4 }} barGap={2} barCategoryGap={row < 40 ? "6%" : "22%"}>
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
              <text x={Number(x) - 2} y={Number(y) - (lines.length - 1) * 7} textAnchor="end" fontSize={12} fill="var(--color-chart-label)">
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
        {chart.diverging && <ReferenceLine x={0} stroke="var(--color-chart-axis)" />}
        {chart.series.map((s) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={[0, 4, 4, 0]} maxBarSize={36} minPointSize={zeroMark} isAnimationActive={still}>
            {chart.diverging && chart.data.map((d) => <Cell key={d.name} fill={Number(d[s.key]) < 0 ? "var(--color-danger)" : "var(--color-success)"} />)}
            <LabelList dataKey={s.key} content={(p) => <ValueLabel {...p} unit={chart.unit} signed={chart.diverging} />} />
          </Bar>
        ))}
        {chart.reference && <ReferenceLine x={chart.reference.value} stroke="var(--color-danger)" strokeWidth={1.5} />}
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
  const tickHeight = Math.max(...names.map((l) => l.length)) * 14 + 12;
  return (
    <Plot min={150 + tickHeight} onSize={setWidth}>
      <BarChart data={chart.data} margin={{ left: 0, right: 4, top: labelled ? 20 : 8, bottom: 0 }} barGap={2} barCategoryGap="20%">
        {!labelled && <CartesianGrid vertical={false} stroke="var(--color-chart-grid)" />}
        <XAxis
          dataKey="name"
          interval={0}
          height={tickHeight}
          {...AXIS}
          tick={({ x, y, index }) => (
            <text x={x} y={Number(y) + 4} textAnchor="middle" fontSize={11} fill="var(--color-chart-label)">
              {(names[index] ?? []).map((l, i) => (
                <tspan key={i} x={x} dy={i ? 14 : "0.7em"}>
                  {l}
                </tspan>
              ))}
            </text>
          )}
        />
        <YAxis hide={labelled} domain={labelled ? fitDomain() : undefined} width={axis} {...AXIS} allowDecimals={chart.unit !== "count"} tickFormatter={(v: number) => format(v, chart.unit)} />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} cursor={CURSOR} isAnimationActive={still} />
        {chart.series.map((s) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={[4, 4, 0, 0]} maxBarSize={36} minPointSize={zeroMark} isAnimationActive={still}>
            {labelled && <LabelList dataKey={s.key} content={(p) => <ValueLabel {...p} unit={chart.unit} top />} />}
          </Bar>
        ))}
      </BarChart>
    </Plot>
  );
}

function Lines({ chart }: { chart: Of<"line"> }) {
  const still = !useReducedMotion();
  return (
    <Plot min={180}>
      <LineChart data={chart.data} margin={{ left: 0, right: 16, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--color-chart-grid)" />
        <XAxis dataKey="name" {...AXIS} padding={{ left: 24, right: 24 }} />
        <YAxis width={chart.unit === "VND" ? 62 : 36} {...AXIS} tickFormatter={(v: number) => format(v, chart.unit)} />
        <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} isAnimationActive={still} />
        {chart.series.map((s) => (
          <Line
            key={s.key}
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

/** Donut 2–5 phần: cùng màu chỉ số, đậm → nhạt theo giá trị; tên, số và tỉ lệ ghi cạnh. */
function Donut({ chart }: { chart: Of<"donut"> }) {
  const still = !useReducedMotion();
  const total = chart.data.reduce((a, d) => a + d.value, 0);
  const legend = chart.data.length * 22 + 16;
  const shade = (i: number) => `color-mix(in srgb, ${chart.color} ${[100, 72, 50, 34, 20][i]}%, white)`;
  return (
    <div className="flex-1 [container-type:size]" style={{ minHeight: legend + 120, "--legend": `${legend}px` } as CSSProperties}>
      <div className="flex h-full flex-col items-center justify-center gap-4 [@container(min-aspect-ratio:3/2)]:flex-row [@container(min-aspect-ratio:3/2)]:gap-5">
        <div className="size-[min(100cqw,100cqh-var(--legend),340px)] shrink-0 [@container(min-aspect-ratio:3/2)]:size-[min(38cqw,100cqh,340px)]">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Tooltip {...TOOLTIP} formatter={(v, name) => [tooltipText(v, chart.unit), name]} isAnimationActive={still} />
              <Pie data={chart.data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="var(--color-surface)" strokeWidth={2} isAnimationActive={still}>
                {chart.data.map((d, i) => (
                  <Cell key={d.name} fill={shade(i)} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        </div>
        <ul className="w-full max-w-52 min-w-0 space-y-1.5 text-xs">
          {chart.data.map((d, i) => (
            <li key={d.name} className="flex items-center gap-2">
              <span className="size-2.5 shrink-0 rounded-[3px]" style={{ background: shade(i) }} aria-hidden />
              <span className="min-w-0 flex-1 break-words text-fg">{d.name}</span>
              <span className="text-fg-subtle tabular-nums">{format(d.value, chart.unit)}</span>
              <span className="w-11 text-right font-medium tabular-nums">{format((d.value / total) * 100, "percent")}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
