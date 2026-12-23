/**
 * Biểu đồ thu nhỏ trên mặt card t9. Cùng số liệu, cùng màu với biểu đồ mở ra (charts.tsx) nhưng chỉ kể 1 ý: campaign mà
 * Overview đang nói tới (`stars`) đậm + có số, các campaign khác nhạt lùi ra sau (Khuê 2026-12-23: bản chỉ có khối màu
 * cao kín card "hơi off"). Không có campaign nào như vậy (số tổng, xu hướng) → mọi thứ đậm như nhau.
 * Dưới hình luôn có chú thích màu: không màu nào trên mặt card mà không nói là gì.
 */
import type { CSSProperties } from "react";
import type { DashChart, DashPoint, DashSeries } from "@/lib/dashboard-rules";
import { format } from "@/lib/dash-format";
import { sayPeriods } from "@/lib/period-text";
import { channelColors, num, seriesColor } from "./charts";
import s from "./thumb.module.css";

type BarChart = Extract<DashChart, { kind: "hbar" | "column" }>;
type LineChart = Extract<DashChart, { kind: "line" }>;
type DonutChart = Extract<DashChart, { kind: "donut" }>;

const MAX_ROWS = 4; // campaign trên mặt card; đông hơn thì mặt card ghi "4/10 campaign"

export const bare = (name: string) => name.replace(/^⚑\s*/, "");
/** Campaign Overview nói tới + mọi campaign bị ⚑ trên các biểu đồ. */
export function starsOf(charts: DashChart[], answer?: string): Set<string> {
  const flagged = charts.flatMap((c) => c.data.map((d) => d.name).filter((n) => n.startsWith("⚑")).map(bare));
  return new Set(answer ? [answer, ...flagged] : flagged);
}

/** Các campaign lên mặt card: MAX_ROWS đầu, nhưng campaign đang được nói tới thì luôn có mặt. */
export function facePoints(chart: BarChart, stars: Set<string>): DashPoint[] {
  if (chart.data.length <= MAX_ROWS) return chart.data;
  const starred = chart.data.filter((d) => stars.has(bare(d.name))).slice(0, MAX_ROWS);
  const rest = chart.data.filter((d) => !starred.includes(d)).slice(0, MAX_ROWS - starred.length);
  return chart.data.filter((d) => starred.includes(d) || rest.includes(d));
}

export function Thumb({ chart, stars }: { chart: DashChart; stars: Set<string> }) {
  return (
    <span className={s.thumb}>
      {chart.kind === "donut" ? (
        <Ring chart={chart} />
      ) : chart.kind === "line" ? (
        <Strokes chart={chart} />
      ) : chart.kind === "hbar" ? (
        <Rows chart={chart} stars={stars} />
      ) : (
        <Cols chart={chart} stars={stars} />
      )}
    </span>
  );
}

/** Khoảng giá trị luôn chứa 0 (cột / đường bắt đầu từ 0, như biểu đồ lớn). */
function rangeOf(data: DashPoint[], series: DashSeries[]) {
  const values = data.flatMap((d) => series.map((sr) => num(d[sr.key]) ?? 0));
  const [min, max] = [Math.min(0, ...values), Math.max(0, ...values)];
  return (v: number) => ((v - min) / (max - min || 1)) * 100;
}

/** Campaign nào đậm; biểu đồ không có campaign đang được nói tới → tất cả. */
function litIn(data: DashPoint[], stars: Set<string>) {
  const some = data.some((d) => stars.has(bare(d.name)));
  return (d: DashPoint) => !some || stars.has(bare(d.name));
}

/** Thanh ngang: tên trên thanh, số ở đầu thanh của campaign đậm. */
function Rows({ chart, stars }: { chart: BarChart; stars: Set<string> }) {
  const data = facePoints(chart, stars);
  const at = rangeOf(data, chart.series);
  const lit = litIn(data, stars);
  const text = (v: number) => format(v, chart.unit, chart.diverging);
  const size = { "--n": data.length, "--k": chart.series.length, "--lit": data.filter(lit).length, "--fat": chart.series.length > 1 ? "18px" : "28px" };
  const tip = Math.max(...data.filter(lit).flatMap((d) => chart.series.map((sr) => text(num(d[sr.key]) ?? 0).length)));
  return (
    <>
      <span className={s.rows} style={{ ...size, "--tip": `${tip + 1}ch` } as CSSProperties}>
        {data.map((d) => (
          <span key={d.name} className={s.row} data-lit={lit(d)}>
            <span className={s.name}>{bare(d.name)}</span>
            {chart.series.map((sr, k) => {
              const v = num(d[sr.key]);
              if (v === null) return null;
              const [from, to] = [at(v), at(0)].sort((a, b) => a - b);
              return (
                <span key={sr.key} className={s.lane}>
                  <i style={{ left: `${from}%`, width: `${to - from}%`, background: seriesColor(chart.series, k) }} />
                  {lit(d) && <b style={{ left: `${to}%` }}>{text(v)}</b>}
                </span>
              );
            })}
          </span>
        ))}
      </span>
      {chart.series.length > 1 && <Key items={chart.series.map((sr, k) => ({ color: seriesColor(chart.series, k), name: shortName(sr) }))} />}
    </>
  );
}

/** Card hẹp: không đủ chỗ ghi tên / số → tên + số của campaign đậm nằm ở chú thích màu bên dưới. Card rộng (báo cáo chỉ có
 *  1 biểu đồ) mà không có campaign nào được nói riêng → tên dưới cột, số trên cột (thumb.module.css `.wide`). */
function Cols({ chart, stars }: { chart: BarChart; stars: Set<string> }) {
  const data = facePoints(chart, stars);
  const at = rangeOf(data, chart.series);
  const lit = litIn(data, stars);
  const star = data.filter((d) => stars.has(bare(d.name)));
  const one = star.length === 1 ? star[0] : undefined;
  const size = { "--n": data.length, "--k": chart.series.length } as CSSProperties;
  return (
    <>
      <span className={s.cols} style={size}>
        {data.map((d) => (
          <span key={d.name} className={s.col} data-lit={lit(d)}>
            {chart.series.map((sr, k) => {
              const v = num(d[sr.key]);
              if (v === null) return null; // không chạy kỳ đó: không chừa lỗ trống
              const [from, to] = [at(v), at(0)].sort((a, b) => a - b);
              return <i key={sr.key} style={{ bottom: `${from}%`, height: `${to - from}%`, background: seriesColor(chart.series, k) }}>{!one && <b className={s.wide}>{format(v, chart.unit)}</b>}</i>;
            })}
          </span>
        ))}
      </span>
      {!one && (
        <span className={`${s.feet} ${s.wide}`} style={size}>
          {data.map((d) => (
            <span key={d.name}>{bare(d.name)}</span>
          ))}
        </span>
      )}
      {(chart.series.length > 1 || one) && (
        <Key
          title={one && bare(one.name)}
          items={chart.series.map((sr, k) => ({ color: seriesColor(chart.series, k), name: shortName(sr), value: one && format(num(one[sr.key]), chart.unit) }))}
        />
      )}
    </>
  );
}

function Strokes({ chart }: { chart: LineChart }) {
  const at = rangeOf(chart.data, chart.series);
  const x = (i: number) => (chart.data.length > 1 ? (i / (chart.data.length - 1)) * 100 : 50);
  const alone = chart.series.length === 1;
  return (
    <>
      <span className={s.lines}>
        {chart.series.map((sr, k) => {
          const pts = chart.data.map((d, i) => [x(i), num(d[sr.key])] as const).flatMap(([px, v]) => (v === null ? [] : [[px, 100 - at(v)] as const]));
          const last = pts.at(-1);
          const color = seriesColor(chart.series, k);
          const line = pts.map((p) => p.join(",")).join(" ");
          const floor = 100 - at(0);
          return (
            <span key={sr.key} className={s.stroke}>
              <svg viewBox="0 0 100 100" preserveAspectRatio="none">
                {alone && last && <polygon points={`${pts[0][0]},${floor} ${line} ${last[0]},${floor}`} fill={color} opacity={0.12} />}
                <polyline points={line} fill="none" stroke={color} vectorEffect="non-scaling-stroke" />
              </svg>
              {last && <i style={{ left: `${last[0]}%`, top: `${last[1]}%`, background: color }} />}
            </span>
          );
        })}
      </span>
      {alone ? (
        <span className={s.ends}>
          <span>{sayName(chart.data[0].name)}</span>
          <span>{sayName(chart.data[chart.data.length - 1].name)}</span>
        </span>
      ) : (
        <Key items={chart.series.map((sr, k) => ({ color: seriesColor(chart.series, k), name: sr.name }))} />
      )}
    </>
  );
}

function Ring({ chart }: { chart: DonutChart }) {
  const total = chart.data.reduce((a, d) => a + Math.max(0, d.value), 0) || 1;
  const colors = channelColors(chart.data.map((d) => d.name));
  let done = 0;
  return (
    <>
      <span className={s.ring}>
        <svg viewBox="0 0 100 100">
          {chart.data.map((d, i) => {
            const share = (Math.max(0, d.value) / total) * 100;
            const el = <circle key={d.name} cx={50} cy={50} r={39} pathLength={100} fill="none" stroke={colors[i]} strokeWidth={20} strokeDasharray={`${Math.max(0, share - 1)} 100`} strokeDashoffset={-done} />;
            done += share;
            return el;
          })}
        </svg>
      </span>
      <Key items={chart.data.map((d, i) => ({ color: colors[i], name: sayName(d.name), value: `${Math.round((d.value / total) * 100)}%` }))} />
    </>
  );
}

/** Chú thích màu; `title` = các số là của campaign nào. */
function Key({ title, items }: { title?: string; items: { color: string; name: string; value?: string }[] }) {
  return (
    <span className={s.key}>
      {title && <span className={s.name}>{title}</span>}
      {items.map((x) => (
        <span key={x.name} className={s.keyItem}>
          <i style={{ background: x.color }} />
          <span>{x.name}</span>
          {x.value && <b>{x.value}</b>}
        </span>
      ))}
    </span>
  );
}

/** Tên chuỗi rút gọn cho mặt card hẹp (tên đủ nằm ở biểu đồ mở ra). */
const SHORT: Record<string, string> = { reported: "Reported", reconciled: "Reconciled", spend: "Chi phí", revenue: "Doanh thu" };
const shortName = (sr: DashSeries) => SHORT[sr.key] ?? sayName(sr.name);
const sayName = (t: string) => {
  const said = sayPeriods(t);
  return said[0].toUpperCase() + said.slice(1);
};
