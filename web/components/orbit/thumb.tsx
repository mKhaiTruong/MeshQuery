/**
 * Biểu đồ thu nhỏ trên mặt card t9: chỉ hình + màu, không chữ (chữ và số nằm ở biểu đồ mở ra). Cùng số liệu, cùng màu, cùng
 * chỗ đậm / nhạt với MiniChart (charts.tsx) → mở card ra là nhận ra ngay hình vừa thấy.
 */
import type { CSSProperties } from "react";
import type { DashChart } from "@/lib/dashboard-rules";
import { REST, channelColors, num, seriesColor } from "./charts";
import s from "./thumb.module.css";

export function Thumb({ chart }: { chart: DashChart }) {
  const size = { "--n": chart.data.length, "--k": "series" in chart ? chart.series.length : 1 } as CSSProperties;
  return (
    <span className={s.thumb} data-kind={chart.kind} style={size} aria-hidden>
      {chart.kind === "donut" ? <Ring chart={chart} /> : chart.kind === "line" ? <Strokes chart={chart} /> : <Bars chart={chart} />}
    </span>
  );
}

/** Khoảng giá trị luôn chứa 0 (cột / đường bắt đầu từ 0, như biểu đồ lớn). */
function rangeOf(chart: Extract<DashChart, { series: unknown }>) {
  const values = chart.data.flatMap((d) => chart.series.map((sr) => num(d[sr.key]) ?? 0));
  const [min, max] = [Math.min(0, ...values), Math.max(0, ...values)];
  const at = (v: number) => ((v - min) / (max - min || 1)) * 100;
  return at;
}

/** Thanh ngang và cột là 1 hình xoay 90°: `--from` / `--size` (%) đo dọc theo chiều dài thanh. */
function Bars({ chart }: { chart: Extract<DashChart, { kind: "hbar" | "column" }> }) {
  const at = rangeOf(chart);
  const flagged = chart.data.some((d) => d.name.startsWith("⚑"));
  return (
    <>
      {chart.data.map((d, i) => (
        <span key={d.name} className={s.group} style={{ "--i": i, opacity: flagged && !d.name.startsWith("⚑") ? REST : 1 } as CSSProperties}>
          {chart.series.map((sr, k) => {
            const v = num(d[sr.key]) ?? 0;
            const [from, to] = [at(v), at(0)].sort((a, b) => a - b);
            return (
              <span key={sr.key} className={s.lane}>
                <i style={{ "--from": `${from}%`, "--size": `${to - from}%`, "--root": v < 0 ? "100%" : "0%", background: seriesColor(chart.series, k) } as CSSProperties} />
              </span>
            );
          })}
        </span>
      ))}
    </>
  );
}

function Strokes({ chart }: { chart: Extract<DashChart, { kind: "line" }> }) {
  const at = rangeOf(chart);
  const x = (i: number) => (chart.data.length > 1 ? (i / (chart.data.length - 1)) * 100 : 50);
  return (
    <>
      {chart.series.map((sr, k) => {
        const pts = chart.data.map((d, i) => [x(i), num(d[sr.key])] as const).flatMap(([px, v]) => (v === null ? [] : [[px, 100 - at(v)] as const]));
        const last = pts.at(-1);
        const color = seriesColor(chart.series, k);
        const line = pts.map((p) => p.join(",")).join(" ");
        const floor = 100 - at(0);
        return (
          <span key={sr.key} className={s.stroke} style={{ "--i": k } as CSSProperties}>
            <svg viewBox="0 0 100 100" preserveAspectRatio="none">
              {chart.series.length === 1 && last && <polygon points={`${pts[0][0]},${floor} ${line} ${last[0]},${floor}`} fill={color} opacity={0.12} />}
              <polyline points={line} fill="none" stroke={color} vectorEffect="non-scaling-stroke" />
            </svg>
            {last && <i style={{ left: `${last[0]}%`, top: `${last[1]}%`, background: color }} />}
          </span>
        );
      })}
    </>
  );
}

function Ring({ chart }: { chart: Extract<DashChart, { kind: "donut" }> }) {
  const total = chart.data.reduce((a, d) => a + Math.max(0, d.value), 0) || 1;
  const colors = channelColors(chart.data.map((d) => d.name));
  let done = 0;
  return (
    <svg viewBox="0 0 100 100" className={s.ring}>
      {chart.data.map((d, i) => {
        const share = (Math.max(0, d.value) / total) * 100;
        const el = <circle key={d.name} cx={50} cy={50} r={38} pathLength={100} fill="none" stroke={colors[i]} strokeWidth={22} strokeDasharray={`${Math.max(0, share - 1)} 100`} strokeDashoffset={-done} />;
        done += share;
        return el;
      })}
    </svg>
  );
}
