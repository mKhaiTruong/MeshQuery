/**
 * Quy tắc dashboard kết quả của Manager: report → thẻ số + biểu đồ. Hàm thuần, không vẽ, không định dạng.
 * Biểu đồ đầu tiên là biểu đồ chính. Giá trị null không vẽ và không coi là 0.
 */
import type { Comparison, EvidenceRow, MetricName, MetricTable, MetricUnit, PublishedReport, TrendTable } from "./contract";
import { groupByPeriod, sortRows } from "./evidence";
import { decimalNumber, metricLabel } from "./metric";

export type DashUnit = MetricUnit | "count" | "percent";

/**
 * Cỡ chữ (px) trong biểu đồ SVG, theo thang cỡ chữ ở app/globals.css (--text-type-*): trục, nhãn giá trị, nhãn danh mục 11px
 * (không nhỏ hơn), tooltip 12px như legend.
 */
export const CHART_TYPE = { axis: 11, value: 11, category: 11, tooltip: 12 } as const;

export interface DashCard {
  label: string;
  value: number | null;
  unit: DashUnit;
  /** Hiện dấu + / − (thẻ "thay đổi"). */
  signed?: boolean;
  note?: string;
  /** Tooltip của dòng note khi note là bản rút gọn (vd đủ danh sách campaign bị gắn cờ). */
  noteTitle?: string;
  /** So với kỳ cũ. `good`: thay đổi này tốt / xấu / không phán xét (chi phí). */
  delta?: { value: number; unit: DashUnit; base: string; good: boolean | null };
  /** Thẻ "Cần chú ý". */
  attention?: boolean;
}

export interface DashSeries {
  key: string;
  name: string;
  color: string;
  /** Đường nét đứt: phân biệt khi hết màu. */
  dashed?: boolean;
}
export type DashPoint = { name: string } & Record<string, string | number | null>;

export type DashChart = { title: string; note?: string; unit: DashUnit } & (
  | { kind: "hbar" | "column"; data: DashPoint[]; series: DashSeries[]; reference?: { value: number; label: string }; diverging?: boolean }
  | { kind: "line"; data: DashPoint[]; series: DashSeries[] }
  | { kind: "donut"; data: { name: string; value: number }[]; color: string }
);

export interface Dashboard {
  cards: DashCard[];
  charts: DashChart[];
}

/** Số campaign tối đa trong một biểu đồ; bảng luôn đủ. */
const LIMIT = 10;

/** Một chỉ số một màu ở mọi biểu đồ. */
const METRIC_COLOR: Record<MetricName, string> = {
  ad_spend: "var(--color-domain-marketing)",
  attributed_revenue: "var(--color-info)",
  reconciled_revenue: "var(--color-domain-sales)",
  reported_roas: "var(--color-series-reported)",
  reconciled_roas: "var(--color-series-reconciled)",
};
const colorOf = (m: string) => METRIC_COLOR[m as MetricName] ?? "var(--color-primary)";
const unitOf = (m: string): MetricUnit => (m.endsWith("_roas") ? "ratio" : "VND");

/**
 * Màu theo campaign (biểu đồ đường), thứ tự cố định theo bảng màu dashboard (navy · cam · xám). Campaign thứ 9, 10: lặp màu + nét đứt.
 * Biến CSS (app/globals.css) → đổi theo chế độ sáng/tối. Sáng: #1E3A5F, #E8590C, #5B7493, #F59E6B, #A9B8CB, #71717A, #D4D4D8, #3F3F46.
 */
const CAMPAIGN_COLORS = [
  "var(--dash-navy)",
  "var(--dash-orange)",
  "var(--dash-navy2)",
  "var(--dash-orange2)",
  "var(--dash-navy3)",
  "var(--dash-axis)",
  "var(--dash-gray)",
  "var(--dash-ink)",
];

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const notNull = <T extends { value: number | null }>(x: T): x is T & { value: number } => x.value !== null;
const limitNote = (total: number, what = "campaign") => (total > LIMIT ? `${LIMIT}/${total} ${what}` : undefined);
const byValue = (a: { value: number }, b: { value: number }) => b.value - a.value;
const campaignName = (r: { campaign_name?: string | null; campaign_id: string }) => r.campaign_name ?? r.campaign_id;

type Item = { name: string; channel?: string | null; value: number };

/** Thanh ngang 1 chỉ số theo campaign. */
function campaignBars(items: Item[], metric: string, title: string): DashChart | null {
  if (items.length < 2) return null;
  return {
    kind: "hbar",
    title,
    unit: unitOf(metric),
    note: limitNote(items.length),
    data: items.slice(0, LIMIT).map(({ name, value }) => ({ name, value })),
    series: [{ key: "value", name: metricLabel(metric), color: colorOf(metric) }],
  };
}

/**
 * Tiền theo kênh: 2–5 kênh → donut, nhiều hơn (hoặc có số âm) → thanh ngang.
 * Mỗi kênh chỉ có 1 campaign → bỏ, vì trùng ý với biểu đồ theo campaign.
 */
function channelChart(all: Item[], metric: string, period: string): DashChart | null {
  const items = all.filter((x) => x.value !== 0);
  const totals = new Map<string, number>();
  for (const x of items) totals.set(x.channel ?? "Không rõ kênh", (totals.get(x.channel ?? "Không rõ kênh") ?? 0) + x.value);
  const data = [...totals].map(([name, value]) => ({ name, value })).sort(byValue);
  if (data.length < 2 || data.length === items.length) return null;
  const base = { title: `${metricLabel(metric)} theo kênh — ${period}`, unit: "VND" as const };
  if (data.length <= 5 && data.every((d) => d.value > 0)) return { ...base, kind: "donut", data, color: colorOf(metric) };
  return {
    ...base,
    kind: "hbar",
    note: limitNote(data.length, "kênh"),
    data: data.slice(0, LIMIT),
    series: [{ key: "value", name: metricLabel(metric), color: colorOf(metric) }],
  };
}

const present = (charts: (DashChart | null)[]) => charts.filter((c): c is DashChart => c !== null);

/* ───────────── ROAS 1 kỳ / so sánh 2 kỳ ───────────── */

/** ROAS chung = tổng doanh thu / tổng chi phí (không lấy trung bình các ROAS). */
function totalsOf(rows: EvidenceRow[]) {
  const spend = sum(rows.map((r) => r.ad_spend));
  const attributed = sum(rows.map((r) => r.attributed_revenue));
  const reconciled = sum(rows.map((r) => r.reconciled_revenue));
  return { spend, reconciled, reportedRoas: spend > 0 ? attributed / spend : null, reconciledRoas: spend > 0 ? reconciled / spend : null };
}

/** Lý do gắn cờ từ 2 cờ con của dòng (plan có flag_roas_gap); thiếu cả 2 → không ghi lý do. */
function flagWhy(r: EvidenceRow): string | null {
  if (r.reported_high && r.reconciled_low) return "ROAS báo cáo cao, đối soát thấp";
  if (r.reported_high) return "ROAS báo cáo cao";
  if (r.reconciled_low) return "ROAS đối soát thấp";
  return null;
}

/** Thẻ "Cần chú ý": 1 campaign → tên campaign; nhiều → "Tên đầu và N campaign khác". Tooltip liệt kê đủ "Tên · kênh · lý do". */
function flaggedNote(flagged: EvidenceRow[]): Pick<DashCard, "note" | "noteTitle"> {
  const line = (r: EvidenceRow) => [r.campaign_name, r.channel, flagWhy(r)].filter(Boolean).join(" · ");
  const noteTitle = flagged.map(line).join("\n");
  if (flagged.length === 1) return { note: flagged[0].campaign_name, noteTitle };
  return { note: `${flagged[0].campaign_name} và ${flagged.length - 1} campaign khác`, noteTitle };
}

function roasCards(rows: EvidenceRow[], baseRows: EvidenceRow[], base: string): DashCard[] {
  const now = totalsOf(rows);
  const before = baseRows.length ? totalsOf(baseRows) : null;
  const card = (label: string, key: keyof typeof now, unit: MetricUnit, judged: boolean): DashCard => {
    const [value, old] = [now[key], before?.[key] ?? null];
    if (value === null || old === null) return { label, value, unit };
    const diff = value - old;
    const good = judged && diff !== 0 ? diff > 0 : null;
    // Tiền so bằng %, ROAS so bằng số lần.
    const delta = unit === "VND" && old > 0 ? { value: (diff / old) * 100, unit: "percent" as const } : { value: diff, unit };
    return { label, value, unit, delta: { ...delta, base, good } };
  };
  const flagged = rows.filter((r) => r.flagged);
  return [
    card("Chi phí", "spend", "VND", false),
    card("Doanh thu đối soát", "reconciled", "VND", true),
    card("Reported ROAS", "reportedRoas", "ratio", true),
    card("Reconciled ROAS", "reconciledRoas", "ratio", true),
    ...(flagged.length ? [{ label: "Cần chú ý", value: flagged.length, unit: "count" as const, attention: true, ...flaggedNote(flagged) }] : []),
  ];
}

const spendItems = (rows: EvidenceRow[]): Item[] => rows.map((r) => ({ name: r.campaign_name, channel: r.channel, value: r.ad_spend }));

function roasCharts(rows: EvidenceRow[], period: string, median?: number): DashChart[] {
  if (rows.length < 2) return [];
  const pairs = sortRows(rows).filter((r) => r.reported_roas !== null || r.reconciled_roas !== null);
  const money = [...rows].sort((a, b) => b.ad_spend - a.ad_spend);
  return present([
    pairs.length < 2
      ? null
      : {
          kind: "hbar",
          title: `Reported và Reconciled ROAS theo campaign — ${period}`,
          unit: "ratio",
          note: limitNote(pairs.length),
          data: pairs.slice(0, LIMIT).map((r) => ({ name: `${r.flagged ? "⚑ " : ""}${r.campaign_name}`, reported: r.reported_roas, reconciled: r.reconciled_roas })),
          series: [
            { key: "reported", name: "Reported ROAS (nền tảng báo)", color: METRIC_COLOR.reported_roas },
            { key: "reconciled", name: "Reconciled ROAS (đối soát)", color: METRIC_COLOR.reconciled_roas },
          ],
          reference: median === undefined ? undefined : { value: median, label: "Trung vị Reported ROAS" },
        },
    {
      kind: "column",
      title: `Chi phí và doanh thu đối soát — ${period}`,
      unit: "VND",
      note: limitNote(money.length),
      data: money.slice(0, LIMIT).map((r) => ({ name: r.campaign_name, spend: r.ad_spend, revenue: r.reconciled_revenue })),
      series: [
        { key: "spend", name: "Chi phí", color: METRIC_COLOR.ad_spend },
        { key: "revenue", name: "Doanh thu đối soát", color: METRIC_COLOR.reconciled_revenue },
      ],
    },
    channelChart(spendItems(rows), "ad_spend", period),
  ]);
}

function comparisonCharts(all: Comparison[], rows: EvidenceRow[], targetRows: EvidenceRow[]): DashChart[] {
  // Backend có thể so nhiều chỉ số cùng lúc → biểu đồ lấy Reconciled ROAS, không có thì chỉ số đầu tiên.
  const metric = all.some((c) => c.metric === "reconciled_roas") ? "reconciled_roas" : all[0].metric;
  const names = new Map(rows.map((r) => [r.campaign_id, r.campaign_name]));
  const items = all
    .filter((c) => c.metric === metric && (c.base_value !== null || c.target_value !== null))
    .sort((a, b) => (b.target_value ?? -Infinity) - (a.target_value ?? -Infinity));
  if (!items.length) return [];
  const { base_period: base, target_period: target } = items[0];
  const name = (c: Comparison) => names.get(c.campaign_id) ?? c.campaign_id;
  const diffs = items.filter((c) => c.diff !== null).sort((a, b) => b.diff! - a.diff!);
  // Quá giới hạn → giữ các campaign thay đổi nhiều nhất.
  const biggest = new Set([...diffs].sort((a, b) => Math.abs(b.diff!) - Math.abs(a.diff!)).slice(0, LIMIT));
  return present([
    {
      kind: "column",
      title: `${metricLabel(metric)} theo campaign — ${base} và ${target}`,
      unit: unitOf(metric),
      note: limitNote(items.length),
      data: items.slice(0, LIMIT).map((c) => ({ name: name(c), base: c.base_value, target: c.target_value })),
      series: [
        { key: "base", name: base, color: `color-mix(in srgb, ${colorOf(metric)} 45%, white)` },
        { key: "target", name: target, color: colorOf(metric) },
      ],
    },
    diffs.length < 2
      ? null
      : {
          kind: "hbar",
          title: `Chênh lệch ${metricLabel(metric)}`,
          unit: unitOf(metric),
          note: limitNote(diffs.length),
          diverging: true,
          data: diffs.filter((c) => biggest.has(c)).map((c) => ({ name: name(c), diff: c.diff })),
          series: [{ key: "diff", name: `${target} so với ${base}`, color: colorOf(metric) }],
        },
    channelChart(spendItems(targetRows), "ad_spend", target),
  ]);
}

/* ───────────── metric_table ───────────── */

/** Bảng đã xếp theo giá trị (xếp hạng, lọc) → giữ thứ tự; chưa xếp → cao xuống thấp. */
function ordered(items: Item[]): Item[] {
  const sorted = (dir: 1 | -1) => items.every((x, i) => i === 0 || (x.value - items[i - 1].value) * dir >= 0);
  return sorted(1) || sorted(-1) ? items : [...items].sort(byValue);
}

/** Số campaign theo mức ROAS: tối đa 6 mức đều nhau. */
function histogram(items: Item[], metric: string): DashChart | null {
  if (items.length < 6) return null;
  const values = items.map((x) => x.value);
  const bucket = (v: number, step: number) => Math.floor(v / step + 1e-9);
  const [min, max] = [Math.min(...values), Math.max(...values)];
  const step = [0.5, 1, 2, 5, 10, 20, 50, 100].find((s) => bucket(max, s) - bucket(min, s) < 6) ?? (max - min) / 5;
  const first = bucket(min, step);
  const count = bucket(max, step) - first + 1;
  if (count < 2) return null;
  const text = (n: number) => String(Math.round(n * 100) / 100).replace(".", ",");
  return {
    kind: "column",
    title: `Số campaign theo mức ${metricLabel(metric)}`,
    unit: "count",
    note: "Mỗi mức tính cả số đầu, không tính số cuối",
    data: Array.from({ length: count }, (_, i) => ({
      name: `${text((first + i) * step)}–${text((first + i + 1) * step)}`,
      value: values.filter((v) => bucket(v, step) === first + i).length,
    })),
    series: [{ key: "value", name: "Số campaign", color: colorOf(metric) }],
  };
}

function metricDashboard(t: MetricTable): Dashboard {
  const items = t.rows.map((r) => ({ name: campaignName(r), channel: r.channel, value: decimalNumber(r.value) })).filter(notNull);
  const missing = t.rows.length - items.length;
  const count: DashCard = { label: "Số campaign", value: t.rows.length, unit: "count", note: missing ? `${missing} campaign không tính được` : "trong bảng" };
  if (items.length === 0) return { cards: t.rows.length ? [count] : [], charts: [] };
  const sorted = [...items].sort(byValue);
  const [top, low] = [sorted[0], sorted[sorted.length - 1]];
  if (items.length === 1) return { cards: [{ label: metricLabel(t.metric), value: top.value, unit: t.unit, note: top.name }, count], charts: [] };
  return {
    cards: [
      // Bảng có thể chỉ là top N hoặc đã lọc → mọi thẻ chỉ nói về "trong bảng".
      { label: "Cao nhất trong bảng", value: top.value, unit: t.unit, note: top.name },
      { label: "Thấp nhất trong bảng", value: low.value, unit: t.unit, note: low.name },
      count,
      ...(t.unit === "VND" ? [{ label: "Tổng trong bảng", value: sum(items.map((x) => x.value)), unit: t.unit, note: metricLabel(t.metric) }] : []),
    ],
    charts: present([
      campaignBars(ordered(items), t.metric, `${metricLabel(t.metric)} theo campaign — ${t.period}`),
      t.unit === "VND" ? channelChart(items, t.metric, t.period) : histogram(items, t.metric),
    ]),
  };
}

/* ───────────── trend_table ───────────── */

function trendDashboard(t: TrendTable): Dashboard {
  const last = t.periods.length - 1;
  if (last < 0 || !t.rows.length) return { cards: [], charts: [] };
  const label = metricLabel(t.metric);
  const totals = t.totals.map(decimalNumber);
  const [now, before] = [totals[last] ?? null, last > 0 ? (totals[last - 1] ?? null) : null];
  const best = totals.reduce<number | null>((b, v, i) => (v !== null && (b === null || v > totals[b]!) ? i : b), null);
  const diff = now !== null && before !== null ? now - before : null;

  const latest = t.rows
    .map((r) => ({ name: campaignName(r), channel: r.channel, value: decimalNumber(r.values[last]) }))
    .filter(notNull)
    .sort(byValue);
  // Quá giới hạn → vẽ các campaign cao nhất ở kỳ mới nhất, giữ thứ tự bảng để màu không đổi theo hạng.
  const rank = [...t.rows].sort((a, b) => (decimalNumber(b.values[last]) ?? -Infinity) - (decimalNumber(a.values[last]) ?? -Infinity));
  const chosen = new Set(rank.slice(0, LIMIT));
  const lines = t.rows.filter((r) => chosen.has(r));

  return {
    cards: [
      { label: `Kỳ mới nhất (${t.periods[last]})`, value: now, unit: t.unit, note: label },
      ...(last > 0
        ? [
            {
              label: "Thay đổi so với kỳ trước",
              value: diff,
              unit: t.unit,
              signed: true,
              ...(diff !== null && before! > 0
                ? { delta: { value: (diff / before!) * 100, unit: "percent" as const, base: t.periods[last - 1], good: t.metric === "ad_spend" || diff === 0 ? null : diff > 0 } }
                : { note: `so với ${t.periods[last - 1]}` }),
            },
          ]
        : []),
      ...(best !== null && last > 0 ? [{ label: "Kỳ cao nhất", value: totals[best], unit: t.unit, note: t.periods[best] }] : []),
    ],
    charts: present([
      last === 0
        ? null
        : {
            kind: "line",
            title: `${label} theo campaign`,
            unit: t.unit,
            note: limitNote(t.rows.length),
            data: t.periods.map((p, i) => ({ name: p, ...Object.fromEntries(lines.map((r, k) => [`c${k}`, decimalNumber(r.values[i])])) })),
            series: lines.map((r, k) => ({
              key: `c${k}`,
              name: campaignName(r),
              color: CAMPAIGN_COLORS[k % CAMPAIGN_COLORS.length],
              dashed: k >= CAMPAIGN_COLORS.length,
            })),
          },
      // 1 campaign: cột tổng trùng ý với đường.
      last === 0 || t.rows.length < 2 || totals.filter((v) => v !== null).length < 2
        ? null
        : {
            kind: "column",
            title: t.unit === "VND" ? `Tổng ${label.toLowerCase()} mỗi kỳ` : `${label} chung mỗi kỳ`,
            unit: t.unit,
            data: t.periods.map((name, i) => ({ name, value: totals[i] })),
            series: [{ key: "value", name: label, color: colorOf(t.metric) }],
          },
      t.unit === "VND" ? channelChart(latest, t.metric, t.periods[last]) : campaignBars(latest, t.metric, `${label} — ${t.periods[last]}`),
    ]),
  };
}

/* ───────────── chọn theo dữ liệu ───────────── */

/** Báo cáo đã gửi, hoặc số liệu của bản nháp Gate 2 (`draft_report.evidence`). */
export function buildDashboard(r: Pick<PublishedReport, "rows" | "comparisons" | "thresholds" | "metric_table" | "trend_table">): Dashboard {
  if (r.trend_table) return trendDashboard(r.trend_table);
  if (r.metric_table) return metricDashboard(r.metric_table);
  const comparison = r.comparisons?.[0];
  const period = comparison?.target_period ?? groupByPeriod(r.rows)[0]?.[0];
  if (!period) return { cards: [], charts: [] };
  const rows = r.rows.filter((x) => x.period === period);
  const baseRows = comparison ? r.rows.filter((x) => x.period === comparison.base_period) : [];
  return {
    cards: rows.length ? roasCards(rows, baseRows, comparison?.base_period ?? "") : [],
    charts: comparison ? comparisonCharts(r.comparisons!, r.rows, rows) : roasCharts(rows, period, r.thresholds?.[period]?.reported_roas_median),
  };
}
