"use client";
/**
 * Biểu đồ tối giản cho chat-div / result-div (Khuê 2026-12-22: biểu đồ của báo cáo Ready nằm ngay trong chat).
 * Dữ liệu + luật chọn biểu đồ: `lib/dashboard-rules.ts` (dùng chung với màn báo cáo cũ). Ở đây chỉ vẽ lại theo tông
 * chat-div: chữ + trục là mực, số liệu là màu cơ bản (Khuê 2026-12-23: nền trắng đen thì màu cơ bản mới nổi).
 * Thanh ngang = HTML grid (chữ không bị co), cột / đường / donut = SVG.
 * Thanh mập, cách xa nhau, số sát đầu thanh, mọc ra lúc mở: Khuê chốt bằng design/labs/bars-lab.html (2026-12-23).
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
import { axisNames, sayName, sayPeriods } from "@/lib/period-text";
import s from "./charts.module.css";

/* ───────────── màu (mã màu + kết quả kiểm mù màu: --c-* ở orbit.module.css) ───────────── */

const [BLUE, RED, YELLOW, GREEN, INK] = ["var(--c-blue)", "var(--c-red)", "var(--c-yellow)", "var(--c-green)", "var(--chat-ink)"];
/** Campaign trên biểu đồ đường, theo thứ tự bảng (fb, fb, google, tiktok → khớp màu kênh ở donut). Đường thứ 6 = lặp lại, nét đứt. */
const SLOTS = [BLUE, GREEN, YELLOW, RED, INK];

/** Màu đi theo chỉ số, không theo thứ tự chuỗi (khoá = màu mà dashboard-rules gắn cho chỉ số đó). */
const METRIC: Record<string, string> = {
  "var(--color-series-reported)": RED, // Reported ROAS (nền tảng báo)
  "var(--color-info)": RED, // doanh thu nền tảng báo
  "var(--color-series-reconciled)": BLUE, // Reconciled ROAS (đối soát)
  "var(--color-domain-sales)": BLUE, // doanh thu đối soát
  "var(--color-domain-marketing)": YELLOW, // chi phí
};
/** Màu theo việc của số, cho hình kể chuyện ở card Overview (overview.tsx). Cùng màu với METRIC. */
export const TONE = { spend: YELLOW, reported: RED, reconciled: BLUE, plain: BLUE, down: RED };
/** Kỳ cũ: cùng màu, nhạt. */
export const faded = (color: string) => `color-mix(in srgb, ${color} 45%, transparent)`;
/** 1 chuỗi = xanh dương. So 2 kỳ = cùng màu, kỳ cũ nhạt. Mặt card t9 (thumb.tsx, overview.tsx) lấy màu ở đây luôn. */
export function seriesColor(series: DashSeries[], i: number): string {
  const { key, color } = series[i];
  if (key === "base") return faded(BLUE);
  if (key === "target" || series.length === 1) return BLUE;
  return METRIC[color] ?? SLOTS[i % SLOTS.length];
}
const dashed = (sr: DashSeries, i: number) => sr.dashed || i >= SLOTS.length;

/** Kênh quen giữ 1 màu ở mọi ticket (không đổi theo hạng); kênh lạ lấy màu còn trống. Donut tối đa 5 phần = đủ màu. */
const CHANNEL: Record<string, string> = { facebook: BLUE, google: YELLOW, tiktok: RED, email: GREEN, zalo: INK };
export function channelColors(names: string[]): string[] {
  const known = names.map((n) => CHANNEL[n.toLowerCase()]);
  const free = SLOTS.filter((c) => !known.includes(c));
  return known.map((c) => c ?? free.shift() ?? INK);
}

export function MiniChart({
  chart,
  focus,
  room,
}: {
  chart: DashChart;
  focus?: SentenceLink | null;
  /** Chiều cao (px) card t9 dành cho cả biểu đồ. Bỏ trống (chat) → cột / đường cao H0, thanh ngang tối đa 2 × H0. */
  room?: number;
}) {
  const lit = useLit(chart, focus);
  const H = room ? Math.max(H0, Math.round(room * 0.6)) : H0;
  return (
    <figure className={s.chart} data-focused={lit.any}>
      <figcaption className={s.caption}>
        <span className={s.title}>{sayPeriods(chart.title)}</span>
        {chart.note && <span className={s.note}>{chart.note}</span>}
      </figcaption>
      {chart.kind === "donut" ? (
        <Donut chart={chart} lit={lit} size={room ? Math.min(300, Math.round(H * 0.75)) : 150} />
      ) : chart.kind === "line" ? (
        <Lines chart={chart} lit={lit} H={H} />
      ) : chart.kind === "hbar" ? (
        <HBars chart={chart} lit={lit} room={room ? room - 150 : 2 * H0} /> // 150 = tiêu đề + trung vị + chú thích
      ) : (
        <Columns chart={chart} lit={lit} H={H} />
      )}
      {"series" in chart && chart.series.length > 1 && (
        <Legend series={chart.series} lit={lit} line={chart.kind === "line"} />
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
/** Campaign thứ i mọc trễ hơn campaign trước (nhịp ở .grow / .show, charts.module.css). */
const late = (i: number) => ({ "--i": i }) as CSSProperties;

/* ───────────── thanh ngang ───────────── */

const HBAR = { bar: 25, pair: 2, row: 25 }; // px: dày 1 thanh, khe 2 thanh cùng campaign, khe giữa 2 campaign
const REST = 0.5; // có campaign ⚑ thì các campaign khác nhạt còn chừng này

function HBars({ chart, lit, room }: { chart: BarChart; lit: Lit; room: number }) {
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
  // Đông campaign quá chỗ vẽ → thanh + khe co đều cho vừa.
  const n = chart.data.length;
  const natural = n * (keys.length * (HBAR.bar + HBAR.pair) - HBAR.pair) + (n - 1) * HBAR.row;
  const k = Math.min(1, room / natural);
  const px = { "--bar": `${HBAR.bar * k}px`, "--pair": `${HBAR.pair}px`, "--row": `${HBAR.row * k}px` } as CSSProperties;
  const flagged = chart.data.some((d) => d.name.startsWith("⚑"));
  return (
    <div className={s.hbars} style={px}>
      {chart.data.map((d, ri) => (
        <div
          key={d.name}
          className={s.hrow}
          style={{ ...(lit.any || !flagged || d.name.startsWith("⚑") ? dim(lit.point(d.name)) : { opacity: REST }), ...late(ri) }}
        >
          <span className={s.hlabel} title={d.name}>
            {d.name}
          </span>
          <span className={s.htrack}>
            {chart.series.map((sr, i) => {
              const v = num(d[sr.key]);
              const down = v !== null && v < 0;
              const [left, right] = [at(v ?? 0), zero].sort((a, b) => a - b);
              return (
                <span
                  key={sr.key}
                  className={s.hbar}
                  style={dim(lit.series(sr.key))}
                >
                  <i
                    className={s.grow}
                    style={{
                      left: `${left}%`,
                      width: `${right - left}%`,
                      background: chart.diverging && down && keys.length === 1 ? RED : seriesColor(chart.series, i), // 2 chuỗi: màu nói chuỗi nào, hướng nói tăng / giảm
                      transformOrigin: down ? "right" : "left",
                    }}
                  />
                  <em className={s.tip} style={{ left: `${right}%` }}>
                    {format(v, chart.unit, chart.diverging, scale)}
                  </em>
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
const PAD = { top: 26, right: 8, bottom: 34, left: 8 };
/** Cột cùng gu thanh ngang: mập tối đa `bar` px, nhóm chiếm `group` chỗ của campaign, phần còn lại là khoảng cách. */
const COL = { bar: 64, group: 0.66, pair: 2 };
/** Cỡ chữ (px) để `chars` ký tự nằm vừa `width`, trong khoảng 11–15 (em = bề rộng trung bình 1 ký tự). */
const fitText = (width: number, chars: number, em: number) => Math.max(11, Math.min(15, width / (chars * em)));
const VAL_EM = 0.54; // số
const CAT_EM = 0.56; // tên campaign

function Columns({ chart, lit, H }: { chart: BarChart; lit: Lit; H: number }) {
  const [ref, W] = useWidth();
  const keys = chart.series.map((x) => x.key);
  const scale = chart.unit === "VND" ? axisScale(chart.data, keys) : undefined;
  const values = chart.data.flatMap((d) => keys.map((k) => num(d[k]) ?? 0));
  const max = Math.max(0, ...values, chart.reference?.value ?? 0);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const band = (W - PAD.left - PAD.right) / Math.max(1, chart.data.length);
  const barW = Math.min(COL.bar, (band * COL.group) / keys.length);
  // Chật quá, "0,38 tỷ" rộng hơn cột → mỗi cột chỉ ghi số, đơn vị ghi 1 lần ở góc trái trên.
  const full = (v: number) => format(v, chart.unit, chart.diverging, scale);
  const longest = Math.max(...values.map((v) => full(v).length));
  const crowded = chart.unit === "VND" && longest * 11 * VAL_EM > barW;
  const text = (v: number) => (crowded ? full(v).split(/\s/)[0] : full(v));
  const valPx = fitText(barW, crowded ? longest - 3 : longest, VAL_EM);
  const top0 = PAD.top + (crowded ? 20 : 0);
  const innerH = H - top0 - PAD.bottom;
  const y = (v: number) => top0 + ((max - v) / span) * innerH;
  const catPx = fitText(band - 14, Math.max(...chart.data.map((d) => sayName(d.name).length)), CAT_EM);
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
      {crowded && (
        <text x={PAD.left} y={12} className={s.cat}>
          Đơn vị: {scale === "ty" ? "tỷ đồng" : "triệu đồng"}
        </text>
      )}
      {chart.data.map((d, ci) => {
        const x0 = PAD.left + ci * band + (band - barW * keys.length) / 2;
        return (
          <g key={d.name} style={{ ...dim(lit.point(d.name)), ...late(ci) }} className={s.fade}>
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
                    x={x0 + i * barW + COL.pair / 2}
                    y={top}
                    width={barW - COL.pair}
                    height={Math.max(1, Math.abs(y(v) - y(0)))}
                    rx={2}
                    fill={seriesColor(chart.series, i)}
                    className={`${s.grow} ${s.up}`}
                  />
                  <text
                    x={x0 + i * barW + barW / 2}
                    y={top - 8}
                    className={`${s.val} ${s.show}`}
                    style={{ fontSize: valPx }}
                    textAnchor="middle"
                  >
                    {text(v)}
                  </text>
                </g>
              );
            })}
            <text
              x={PAD.left + ci * band + band / 2}
              y={H - 8}
              className={s.cat}
              style={{ fontSize: catPx }}
              textAnchor="middle"
            >
              <title>{d.name}</title>
              {clip(sayName(d.name), Math.max(6, Math.floor((band - 4) / (catPx * CAT_EM))))}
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

/** Nhãn cuối các đường cách nhau ít nhất `gap` px: đẩy dần xuống, chạm đáy thì dồn ngược lên. */
function spread(ys: number[], gap: number, bottom: number): number[] {
  const out = [...ys];
  const order = ys.map((_, i) => i).sort((a, b) => ys[a] - ys[b]);
  order.forEach((i, k) => {
    if (k) out[i] = Math.max(out[i], out[order[k - 1]] + gap);
  });
  let limit = bottom;
  for (const i of order.reverse()) {
    out[i] = Math.min(out[i], limit);
    limit = out[i] - gap;
  }
  return out;
}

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
  // Từ 0 như cột và như màn báo cáo cũ: ở đây không có trục số, điểm thấp nhất mà nằm trên đáy thì trông như 0đ.
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const single = chart.series.length === 1; // 1 đường → đủ chỗ ghi số ở mọi điểm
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
  const lines = chart.series.map((sr) =>
    chart.data
      .map((d, i) => [i, num(d[sr.key])] as const)
      .filter((p): p is readonly [number, number] => p[1] !== null),
  );
  const names = axisNames(chart.data.map((d) => d.name), (innerW - 48) / Math.max(1, chart.data.length - 1));
  const ends = spread(lines.map((pts) => (pts.length ? y(pts.at(-1)![1]) : 0)), 16, H - PAD.bottom);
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
        y1={y(0)}
        y2={y(0)}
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
          {names[i]}
        </text>
      ))}
      {chart.series.map((sr, si) => {
        const pts = lines[si];
        const last = pts.at(-1);
        // Kỳ trống nằm giữa 2 điểm: nối bằng nét đứt mảnh, nét liền trông như kỳ đó vẫn có số.
        const legs = pts.slice(1).map((to, i) => ({ from: pts[i], to, gap: to[0] - pts[i][0] > 1 }));
        return (
          <g key={sr.key} style={dim(lit.series(sr.key))} className={s.fade}>
            {legs.map(({ from, to, gap }) => (
              <line
                key={`l${to[0]}`}
                x1={x(from[0])}
                y1={y(from[1])}
                x2={x(to[0])}
                y2={y(to[1])}
                stroke={seriesColor(chart.series, si)}
                strokeWidth={gap ? 1.5 : 3}
                strokeDasharray={gap ? "2 7" : dashed(sr, si) ? "6 6" : undefined}
                strokeLinecap="round"
              />
            ))}
            {pts.map(([i, v]) => (
              <circle
                key={i}
                cx={x(i)}
                cy={y(v)}
                r={lit.point(chart.data[i].name) && lit.any ? 6.5 : 4.5}
                fill={seriesColor(chart.series, si)}
                className={s.dot}
              />
            ))}
            {single
              ? pts.map(([i, v]) => (
                  <text key={`v${i}`} x={x(i)} y={y(v) - 13} className={s.val} style={{ fontSize: 15 }} textAnchor="middle">
                    {format(v, chart.unit, false, scale)}
                  </text>
                ))
              : last && (
                  <text x={x(last[0]) + 10} y={ends[si] + 4} className={s.val}>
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
  const colors = channelColors(chart.data.map((d) => d.name));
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
                stroke={colors[i]}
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
            <i style={{ background: colors[i] }} />
            <span className={s.hlabel}>{d.name}</span>
            <span className={s.share}>
              {format(d.value, chart.unit)} ·{" "}
              {Math.round((Math.max(0, d.value) / total) * 100)}%
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ───────────── chung ───────────── */

function Legend({ series, lit, line }: { series: DashSeries[]; lit: Lit; line: boolean }) {
  return (
    <ul className={s.legend} data-line={line}>
      {series.map((sr, i) => (
        <li key={sr.key} className={s.fade} style={dim(lit.series(sr.key))}>
          <i style={{ color: seriesColor(series, i) }} data-dashed={dashed(sr, i)} />
          {sayName(sr.name)}
        </li>
      ))}
    </ul>
  );
}

export function num(v: DashPoint[string] | undefined): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

const clip = (t: string, n: number) =>
  t.length > n ? `${t.slice(0, n - 1)}…` : t;
