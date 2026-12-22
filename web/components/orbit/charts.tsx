"use client";
/**
 * Biểu đồ tối giản cho chat-div / result-div (Khuê 2026-12-22: biểu đồ của báo cáo Ready nằm ngay trong chat).
 * Dữ liệu + luật chọn biểu đồ: `lib/dashboard-rules.ts` (dùng chung với màn báo cáo cũ). Ở đây chỉ vẽ lại theo tông
 * chat-div: 1 màu mực (`--chat-ink`) ở nhiều độ đậm, không màu cam / navy. Thanh ngang = HTML grid (chữ không bị co),
 * cột / đường / donut = SVG.
 * `focus` (câu đang hover trong lời tóm tắt, `lib/sentence-charts.ts`): điểm / đường câu nhắc tới giữ đậm, còn lại mờ.
 */
import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import type { DashChart, DashPoint, DashSeries } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import { axisScale, format } from "@/components/report/dashboardFormat";
import s from "./charts.module.css";

/** Độ đậm của từng chuỗi (theo thứ tự), dùng như màu: chuỗi chính đậm nhất. Từ chuỗi thứ 4 trở đi: nét đứt. */
const INK = [100, 42, 70, 24, 55, 14];
const ink = (i: number) =>
  `color-mix(in srgb, var(--chat-ink) ${INK[i % INK.length]}%, transparent)`;

export function MiniChart({
  chart,
  focus,
  height = H0,
}: {
  chart: DashChart;
  focus?: SentenceLink | null;
  /** Chiều cao (px) của biểu đồ cột / đường. */
  height?: number;
}) {
  const lit = useLit(chart, focus);
  return (
    <figure className={s.chart} data-focused={lit.any}>
      <figcaption className={s.caption}>
        <span className={s.title}>{chart.title}</span>
        {chart.note && <span className={s.note}>{chart.note}</span>}
      </figcaption>
      {chart.kind === "donut" ? (
        <Donut chart={chart} lit={lit} size={height === H0 ? 150 : Math.min(300, Math.round(height * 0.75))} />
      ) : chart.kind === "line" ? (
        <Lines chart={chart} lit={lit} H={height} />
      ) : chart.kind === "hbar" ? (
        <HBars chart={chart} lit={lit} />
      ) : (
        <Columns chart={chart} lit={lit} H={height} />
      )}
      {"series" in chart && chart.series.length > 1 && (
        <Legend series={chart.series} lit={lit} />
      )}
    </figure>
  );
}

/* ───────────── focus ───────────── */

type Lit = {
  any: boolean;
  point: (name: string) => boolean;
  series: (key: string) => boolean;
  reference: boolean;
};

/** Câu đang hover nhắc tới điểm nào / chuỗi nào. Câu chỉ khớp chủ đề (không tên điểm) → cả biểu đồ sáng như thường. */
function useLit(chart: DashChart, focus?: SentenceLink | null): Lit {
  return useMemo(() => {
    const on = focus?.chartId === chart.id;
    const points = new Set(on ? focus!.points : []);
    const names = new Set(on ? (focus!.series ?? []) : []);
    const keys = new Set(
      "series" in chart
        ? chart.series.filter((x) => names.has(x.name)).map((x) => x.key)
        : [],
    );
    return {
      any: points.size + keys.size > 0,
      point: (n) => !points.size || points.has(n),
      series: (k) => !keys.size || keys.has(k),
      reference: on && !!focus!.reference,
    };
  }, [chart, focus]);
}

type BarChart = Extract<DashChart, { kind: "hbar" | "column" }>;

const dim = (on: boolean) => ({ opacity: on ? 1 : 0.16 }) as CSSProperties;

/* ───────────── thanh ngang ───────────── */

function HBars({ chart, lit }: { chart: BarChart; lit: Lit }) {
  const keys = chart.series.map((x) => x.key);
  const scale = chart.unit === "VND" ? axisScale(chart.data, keys) : undefined;
  const values = chart.data.flatMap((d) =>
    keys.map((k) => num(d[k])).filter((v): v is number => v !== null),
  );
  const max = Math.max(0, ...values, chart.reference?.value ?? 0);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const zero = (-min / span) * 100; // % từ trái: vị trí trục 0 (diverging: giữa)
  const at = (v: number) => ((v - min) / span) * 100;
  return (
    <div className={s.hbars}>
      {chart.data.map((d) => (
        <div key={d.name} className={s.hrow} style={dim(lit.point(d.name))}>
          <span className={s.hlabel} title={d.name}>
            {d.name}
          </span>
          <span className={s.htrack}>
            {chart.series.map((sr, i) => {
              const v = num(d[sr.key]);
              if (v === null) return <span key={sr.key} className={s.hbar} />;
              const left = Math.min(at(v), zero);
              return (
                <span
                  key={sr.key}
                  className={s.hbar}
                  style={dim(lit.series(sr.key))}
                >
                  <i
                    style={{
                      left: `${left}%`,
                      width: `${Math.abs(at(v) - zero)}%`,
                      background: ink(i),
                    }}
                  />
                </span>
              );
            })}
            {chart.reference && (
              <span
                className={s.href}
                data-lit={lit.reference}
                style={{ left: `${at(chart.reference.value)}%` }}
              />
            )}
          </span>
          <span className={s.hvalue}>
            {chart.series.map((sr) => (
              <span key={sr.key} style={dim(lit.series(sr.key))}>
                {format(num(d[sr.key]), chart.unit, chart.diverging, scale)}
              </span>
            ))}
          </span>
        </div>
      ))}
      {chart.reference && (
        <p className={s.refNote} data-lit={lit.reference}>
          ┆ {chart.reference.label}: {format(chart.reference.value, chart.unit)}
        </p>
      )}
    </div>
  );
}

/* ───────────── cột ───────────── */

const H0 = 220; // chiều cao mặc định (chat); đĩa đã mở ở kệ t9 truyền cao hơn
const W0 = 640; // bề rộng tạm trước lần đo đầu

/** SVG vẽ đúng số px của khung (không scale theo viewBox → chữ luôn 11px, chiều cao luôn H). */
function useWidth() {
  const ref = useRef<SVGSVGElement>(null);
  const [w, setW] = useState(W0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) =>
      setW(Math.max(240, Math.round(e.contentRect.width))),
    );
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}
const PAD = { top: 22, right: 8, bottom: 30, left: 8 };

function Columns({ chart, lit, H }: { chart: BarChart; lit: Lit; H: number }) {
  const [ref, W] = useWidth();
  const keys = chart.series.map((x) => x.key);
  const scale = chart.unit === "VND" ? axisScale(chart.data, keys) : undefined;
  const values = chart.data.flatMap((d) => keys.map((k) => num(d[k]) ?? 0));
  const max = Math.max(0, ...values, chart.reference?.value ?? 0);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const innerH = H - PAD.top - PAD.bottom;
  const y = (v: number) => PAD.top + ((max - v) / span) * innerH;
  const band = (W - PAD.left - PAD.right) / Math.max(1, chart.data.length);
  const barW = Math.min(44, (band * 0.62) / keys.length);
  return (
    <svg
      ref={ref}
      className={s.svg}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={chart.title}
    >
      <line
        x1={PAD.left}
        x2={W - PAD.right}
        y1={y(0)}
        y2={y(0)}
        className={s.axis}
      />
      {chart.data.map((d, ci) => {
        const x0 = PAD.left + ci * band + (band - barW * keys.length) / 2;
        return (
          <g key={d.name} style={dim(lit.point(d.name))} className={s.fade}>
            {chart.series.map((sr, i) => {
              const v = num(d[sr.key]);
              if (v === null) return null;
              const top = Math.min(y(v), y(0));
              return (
                <g
                  key={sr.key}
                  style={dim(lit.series(sr.key))}
                  className={s.fade}
                >
                  <rect
                    x={x0 + i * barW + 1}
                    y={top}
                    width={barW - 2}
                    height={Math.max(1, Math.abs(y(v) - y(0)))}
                    rx={2}
                    fill={ink(i)}
                  />
                  <text
                    x={x0 + i * barW + barW / 2}
                    y={top - 6}
                    className={s.val}
                    textAnchor="middle"
                  >
                    {format(v, chart.unit, chart.diverging, scale)}
                  </text>
                </g>
              );
            })}
            <text
              x={PAD.left + ci * band + band / 2}
              y={H - 8}
              className={s.cat}
              textAnchor="middle"
            >
              {clip(d.name, Math.max(6, Math.floor(band / 7)))}
            </text>
          </g>
        );
      })}
      {chart.reference && (
        <line
          x1={PAD.left}
          x2={W - PAD.right}
          y1={y(chart.reference.value)}
          y2={y(chart.reference.value)}
          className={s.ref}
          data-lit={lit.reference}
        />
      )}
    </svg>
  );
}

/* ───────────── đường ───────────── */

function Lines({
  chart,
  lit,
  H,
}: {
  chart: Extract<DashChart, { kind: "line" }>;
  lit: Lit;
  H: number;
}) {
  const [ref, W] = useWidth();
  const keys = chart.series.map((x) => x.key);
  const scale = chart.unit === "VND" ? axisScale(chart.data, keys) : undefined;
  const values = chart.data.flatMap((d) =>
    keys.map((k) => num(d[k])).filter((v): v is number => v !== null),
  );
  const max = Math.max(...values);
  const min = Math.min(...values);
  const span = max - min || Math.abs(max) || 1;
  const right = 92; // chỗ cho nhãn số cuối mỗi đường
  const innerW = W - PAD.left - right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) =>
    PAD.left +
    24 +
    (chart.data.length > 1
      ? (i / (chart.data.length - 1)) * (innerW - 48)
      : innerW / 2);
  const y = (v: number) => PAD.top + ((max - v) / span) * innerH;
  return (
    <svg
      ref={ref}
      className={s.svg}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={chart.title}
    >
      <line
        x1={PAD.left}
        x2={W - right}
        y1={H - PAD.bottom}
        y2={H - PAD.bottom}
        className={s.axis}
      />
      {chart.data.map((d, i) => (
        <text
          key={d.name}
          x={x(i)}
          y={H - 8}
          className={s.cat}
          textAnchor="middle"
          style={dim(lit.point(d.name))}
        >
          {d.name}
        </text>
      ))}
      {chart.series.map((sr, si) => {
        const pts = chart.data
          .map((d, i) => [i, num(d[sr.key])] as const)
          .filter((p): p is readonly [number, number] => p[1] !== null);
        const last = pts.at(-1);
        return (
          <g key={sr.key} style={dim(lit.series(sr.key))} className={s.fade}>
            <polyline
              points={pts.map(([i, v]) => `${x(i)},${y(v)}`).join(" ")}
              fill="none"
              stroke={ink(si)}
              strokeWidth={si === 0 ? 2.4 : 1.8}
              strokeDasharray={sr.dashed || si >= 3 ? "5 4" : undefined}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {pts.map(([i, v]) => (
              <circle
                key={i}
                cx={x(i)}
                cy={y(v)}
                r={lit.point(chart.data[i].name) && lit.any ? 5 : 3}
                fill={ink(si)}
                className={s.dot}
              />
            ))}
            {last && (
              <text x={x(last[0]) + 10} y={y(last[1]) + 4} className={s.val}>
                {format(last[1], chart.unit, false, scale)}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/* ───────────── donut ───────────── */

function Donut({
  chart,
  lit,
  size,
}: {
  chart: Extract<DashChart, { kind: "donut" }>;
  lit: Lit;
  size: number;
}) {
  const total = chart.data.reduce((a, d) => a + Math.max(0, d.value), 0) || 1;
  const R = 62;
  const C = 2 * Math.PI * R;
  let acc = 0;
  return (
    <div className={s.donutWrap}>
      <svg
        className={s.donut}
        style={{ width: size, height: size }}
        viewBox="0 0 160 160"
        role="img"
        aria-label={chart.title}
      >
        <g transform="rotate(-90 80 80)">
          {chart.data.map((d, i) => {
            const len = (Math.max(0, d.value) / total) * C;
            const el = (
              <circle
                key={d.name}
                cx={80}
                cy={80}
                r={R}
                fill="none"
                stroke={ink(i)}
                strokeWidth={22}
                strokeDasharray={`${Math.max(0, len - 2)} ${C}`}
                strokeDashoffset={-acc}
                className={s.fade}
                style={dim(lit.point(d.name))}
              />
            );
            acc += len;
            return el;
          })}
        </g>
      </svg>
      <ul className={s.donutLegend}>
        {chart.data.map((d, i) => (
          <li key={d.name} className={s.fade} style={dim(lit.point(d.name))}>
            <i style={{ background: ink(i) }} />
            <span className={s.hlabel}>{d.name}</span>
            <span className={s.hvalue}>
              {format(d.value, chart.unit)} ·{" "}
              {Math.round((Math.max(0, d.value) / total) * 100)}%
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ───────────── bìa đĩa (kệ t9) ───────────── */

/**
 * Bìa đĩa: chỉ phần "vạch" của biểu đồ, không chữ, không trục, vẽ trong ô 100×100 (SVG co theo bìa vuông).
 * Màu = currentColor (bìa quyết định nền / mực), chuỗi phụ nhạt dần.
 */
export function CoverArt({ chart }: { chart: DashChart }) {
  const op = (i: number) => [1, 0.45, 0.7, 0.25][i % 4];
  if (chart.kind === "donut") {
    const total = chart.data.reduce((a, d) => a + Math.max(0, d.value), 0) || 1;
    const R = 28;
    const C = 2 * Math.PI * R;
    let acc = 0;
    return (
      <svg viewBox="0 0 100 100" className={s.cover} aria-hidden>
        <g transform="rotate(-90 50 50)">
          {chart.data.map((d, i) => {
            const len = (Math.max(0, d.value) / total) * C;
            const el = (
              <circle key={d.name} cx={50} cy={50} r={R} fill="none" stroke="currentColor" strokeOpacity={op(i)} strokeWidth={14}
                strokeDasharray={`${Math.max(0, len - 1.5)} ${C}`} strokeDashoffset={-acc} />
            );
            acc += len;
            return el;
          })}
        </g>
      </svg>
    );
  }
  const keys = chart.series.map((x) => x.key);
  const vals = chart.data.flatMap((d) => keys.map((k) => num(d[k]))).filter((v): v is number => v !== null);
  const max = Math.max(0, ...vals);
  const min = Math.min(0, ...vals);
  if (chart.kind === "line") {
    const lo = Math.min(...vals);
    const span = max - lo || 1;
    const x = (i: number) => 14 + (chart.data.length > 1 ? (i / (chart.data.length - 1)) * 72 : 36);
    const y = (v: number) => 78 - ((v - lo) / span) * 56;
    return (
      <svg viewBox="0 0 100 100" className={s.cover} aria-hidden>
        {chart.series.map((sr, si) => (
          <polyline key={sr.key} fill="none" stroke="currentColor" strokeOpacity={op(si)} strokeWidth={si === 0 ? 3 : 2}
            strokeLinejoin="round" strokeLinecap="round"
            points={chart.data.map((d, i) => [i, num(d[sr.key])] as const).filter((p) => p[1] !== null).map(([i, v]) => `${x(i)},${y(v!)}`).join(" ")} />
        ))}
      </svg>
    );
  }
  const span = max - min || 1;
  const n = chart.data.length * keys.length;
  if (chart.kind === "hbar") {
    const step = 64 / Math.max(1, n);
    return (
      <svg viewBox="0 0 100 100" className={s.cover} aria-hidden>
        {chart.data.flatMap((d, ci) =>
          keys.map((k, si) => {
            const v = num(d[k]) ?? 0;
            const w = (Math.abs(v) / span) * 72;
            const x0 = 14 + ((Math.min(v, 0) - min) / span) * 72;
            return <rect key={`${ci}${k}`} x={x0} y={18 + (ci * keys.length + si) * step} width={Math.max(0.8, w)} height={step * 0.62} rx={1} fill="currentColor" fillOpacity={op(si)} />;
          }),
        )}
      </svg>
    );
  }
  const step = 72 / Math.max(1, n);
  return (
    <svg viewBox="0 0 100 100" className={s.cover} aria-hidden>
      {chart.data.flatMap((d, ci) =>
        keys.map((k, si) => {
          const v = num(d[k]) ?? 0;
          const h = (Math.abs(v) / span) * 56;
          const base = 78 - ((0 - min) / span) * 56;
          return <rect key={`${ci}${k}`} x={14 + (ci * keys.length + si) * step} y={v >= 0 ? base - h : base} width={step * 0.7} height={Math.max(0.8, h)} rx={1} fill="currentColor" fillOpacity={op(si)} />;
        }),
      )}
    </svg>
  );
}

/* ───────────── chung ───────────── */

function Legend({ series, lit }: { series: DashSeries[]; lit: Lit }) {
  return (
    <ul className={s.legend}>
      {series.map((sr, i) => (
        <li key={sr.key} className={s.fade} style={dim(lit.series(sr.key))}>
          <i style={{ background: ink(i) }} data-dashed={sr.dashed || i >= 3} />
          {sr.name}
        </li>
      ))}
    </ul>
  );
}

function num(v: DashPoint[string] | undefined): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

const clip = (t: string, n: number) =>
  t.length > n ? `${t.slice(0, n - 1)}…` : t;
