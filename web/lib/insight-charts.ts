/**
 * Claim đã kiểm của "Nhận định kinh doanh" → phần dashboard làm bằng chứng (cùng kiểu SentenceLink của "Nghe báo cáo",
 * để DashboardCharts làm nổi đúng như khi đọc). Hàm thuần, tất định; dựa trên cấu trúc claim, không dò chữ.
 *
 *   claimLinks(claim, names, charts)  → các biểu đồ / ô mà 1 claim dựa vào
 *   insightLinks(claims, names, charts) → gộp mọi claim của 1 nhận định
 *
 * Luật cho từng operand:
 * - subject là campaign (có trong `names`) / kênh, chỉ số đo trực tiếp (metric_value) → ô [điểm = campaign, series = chỉ số]
 *   trên mọi biểu đồ cột / thanh / đường có cả hai; donut theo kênh / campaign → lát đó.
 * - uc03_flag (cờ chênh lệch ROAS) → cả hàng campaign trên biểu đồ có cờ "⚑".
 * - median → đường trung vị của biểu đồ có `reference` cùng chỉ số.
 * - Operand khác (low_ratio, đếm, tổng…) không có trên dashboard → bỏ qua.
 */
import type { DashChart } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import type { InsightEvidence } from "@/lib/contract";
import { metricLabel } from "@/lib/metric";

type Claim = InsightEvidence["verified_claims"][string];
type Operand = { subject: string; metric: string; kind?: string };

const FLAG = /^⚑\s*/u;
const bare = (name: string) => name.replace(FLAG, "");
/** Series "Reported ROAS (nền tảng báo)" khớp chỉ số reported_roas: tên series bắt đầu bằng nhãn chỉ số. */
const seriesOf = (c: DashChart, metric: string) => {
  if (c.kind === "donut") return undefined;
  const label = metricLabel(metric).toLowerCase();
  return c.series.find((s) => s.name.toLowerCase().startsWith(label))?.name;
};
const pointOf = (c: DashChart, subject: string) => c.data.find((d) => bare(d.name) === subject)?.name;

export function claimLinks(claim: Claim, names: ReadonlyMap<string, string>, charts: readonly DashChart[]): SentenceLink[] {
  const out = new Map<string, SentenceLink>();
  const at = (id: string) => {
    let l = out.get(id);
    if (!l) out.set(id, (l = { chartId: id, points: [], cells: [] }));
    return l;
  };
  for (const op of claim.operands as Operand[]) {
    const subject = names.get(op.subject) ?? op.subject;
    const kind = op.kind ?? "metric_value";
    for (const c of charts) {
      if (kind === "median") {
        if ("reference" in c && c.reference && seriesOf(c, op.metric)) at(c.id).reference = true;
        continue;
      }
      const point = pointOf(c, subject);
      if (!point) continue;
      if (kind === "uc03_flag") {
        if (FLAG.test(point)) at(c.id).points.push(point);
        continue;
      }
      if (kind !== "metric_value") continue;
      if (c.kind === "donut") {
        // Donut chỉ có 1 chỉ số: lấy theo tiêu đề không chắc → chỉ nhận khi đúng chỉ số trong tiêu đề.
        if (c.title.toLowerCase().includes(metricLabel(op.metric).toLowerCase())) at(c.id).points.push(point);
        continue;
      }
      const series = seriesOf(c, op.metric);
      if (series) at(c.id).cells!.push({ point, series });
    }
  }
  return [...out.values()].map((l) => tidy(l, charts)).filter(useful);
}

/** Gộp link của nhiều claim theo biểu đồ (giữ thứ tự xuất hiện đầu tiên). */
export function mergeLinks(groups: readonly (readonly SentenceLink[])[], charts: readonly DashChart[]): SentenceLink[] {
  const out = new Map<string, SentenceLink>();
  for (const links of groups)
    for (const l of links) {
      const m = out.get(l.chartId) ?? { chartId: l.chartId, points: [], cells: [] };
      m.points.push(...l.points);
      m.cells!.push(...(l.cells ?? []));
      if (l.reference) m.reference = true;
      out.set(l.chartId, m);
    }
  return [...out.values()].map((l) => tidy(l, charts)).filter(useful);
}

export function insightLinks(claims: readonly Claim[], names: ReadonlyMap<string, string>, charts: readonly DashChart[]): SentenceLink[] {
  return mergeLinks(claims.map((c) => claimLinks(c, names, charts)), charts);
}

/**
 * Bỏ trùng. Có cả điểm (cờ) lẫn ô: đổi điểm thành mọi ô của điểm đó (Dashboard ưu tiên `cells`, điểm sẽ bị bỏ qua).
 * Chỉ có điểm trên biểu đồ nhiều series → giữ `points` (cả hàng rõ).
 */
function tidy(l: SentenceLink, charts: readonly DashChart[]): SentenceLink {
  let points = [...new Set(l.points)];
  const key = (c: { point: string; series: string }) => `${c.point}\u0000${c.series}`;
  const cells = new Map((l.cells ?? []).map((c) => [key(c), c]));
  const chart = charts.find((c) => c.id === l.chartId);
  if (cells.size && points.length && chart && chart.kind !== "donut") {
    for (const point of points) for (const { name: series } of chart.series) cells.set(key({ point, series }), { point, series });
    points = [];
  }
  return { chartId: l.chartId, points, cells: [...cells.values()], ...(l.reference ? { reference: true } : {}) };
}
const useful = (l: SentenceLink) => l.points.length > 0 || (l.cells?.length ?? 0) > 0 || !!l.reference;
