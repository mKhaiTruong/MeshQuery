/**
 * Quy tắc dashboard kết quả của Manager: report → thẻ số + biểu đồ. Hàm thuần, không vẽ, không định dạng.
 * Tối đa 2 biểu đồ (docs/chart-rules.md mục 9): biểu đồ 1 trả lời câu hỏi, biểu đồ 2 cho biết vì sao / bao nhiêu tiền;
 * không vẽ lại cùng số liệu bằng hình khác. Giá trị null không vẽ và không coi là 0.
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
  /** So với kỳ cũ. `good`: thay đổi này tốt / xấu / không phán xét (chi phí). */
  delta?: { value: number; unit: DashUnit; base: string; good: boolean | null };
  /** Thẻ "Campaign cần chú ý". */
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

/** `id`: khóa ổn định theo docs/chart-rules.md mục 8, để khớp với chart_choice.id backend chọn. */
export type DashChart = { id: string; title: string; note?: string; unit: DashUnit } & (
  | { kind: "hbar" | "column"; data: DashPoint[]; series: DashSeries[]; reference?: { value: number; label: string }; diverging?: boolean }
  | { kind: "line"; data: DashPoint[]; series: DashSeries[] }
  | { kind: "donut"; data: { name: string; value: number }[]; color: string }
);

/** Các thẻ số nói về cái gì: chỉ số (bảng 1 chỉ số), kỳ nào, bao nhiêu campaign. */
export interface DashScope {
  metric?: string;
  /** 1 kỳ, hoặc [kỳ đầu, kỳ cuối] của xu hướng. */
  periods: string[];
  /** So sánh: kỳ gốc. */
  base?: string;
  /** Bỏ trống khi đã có thẻ "Số campaign". `rows`: các dòng đó là gì (vắng = campaign). */
  rows?: string;
  campaigns?: number;
}

export interface Dashboard {
  cards: DashCard[];
  charts: DashChart[];
  scope: DashScope | null;
}

/*
 * Luật cứng chọn biểu đồ. Nguồn chuẩn: docs/chart-rules.md (backend làm theo để lọc biểu đồ hợp lệ cho LLM);
 * đây là bản cài đặt cho dashboard dự phòng — đổi ngưỡng ở tài liệu thì đổi cả ở đây.
 */
/** Số nhóm tối đa trong một biểu đồ cột / thanh; bảng luôn đủ. */
const LIMIT = 10;
/** Dưới 2 nhóm → thẻ số, không vẽ biểu đồ. */
const MIN_CATEGORIES = 2;
/** Line cần ≥ 3 kỳ; 2 kỳ thì cột tổng mỗi kỳ đã đủ. */
const LINE_MIN_POINTS = 3;
/** Quá 6 đường thì rối → vẽ 6 campaign cao nhất ở kỳ mới nhất. */
const LINE_MAX_SERIES = 6;
/** Donut 2–5 phần; nhiều hơn → thanh ngang. */
const DONUT_MAX_SLICES = 5;
/** Histogram cần ≥ 6 giá trị, tối đa 6 khoảng. */
const HISTOGRAM_MIN_VALUES = 6;
const HISTOGRAM_MAX_BINS = 6;

/**
 * Cộng được: tổng có nghĩa → được dùng donut, thẻ "Tổng", tổng theo kênh. ROAS là tỷ số → không cộng được
 * (ROAS chung = Σ doanh thu / Σ chi phí). Chỉ số lạ coi là không cộng được.
 */
const ADDITIVE_METRICS: ReadonlySet<string> = new Set<MetricName>(["ad_spend", "attributed_revenue", "reconciled_revenue"]);
export const isAdditive = (metric: string) => ADDITIVE_METRICS.has(metric);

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
/** 1 dòng của bảng là gì: hỏi "từng kênh" thì mỗi dòng là 1 kênh. */
export const rowWord = (t: Pick<MetricTable | TrendTable, "group">) => (t.group === "channel" ? "kênh" : "campaign");
const campaignName = (r: { campaign_name?: string | null; campaign_id: string }) => r.campaign_name ?? r.campaign_id;

type Item = { name: string; channel?: string | null; value: number };

/**
 * Biểu đồ của một nhánh dữ liệu. `charts`: dashboard mặc định (biểu đồ chính trước). `extra`: cũng hợp lệ theo
 * docs/chart-rules.md mục 8 nhưng không hiện mặc định — chỉ hiện khi backend chọn (chart_choice).
 */
interface Built extends Dashboard {
  extra: DashChart[];
}
const EMPTY: Built = { cards: [], charts: [], extra: [], scope: null };

/** Số biểu đồ tối đa trên dashboard. */
const MAX_PANELS = 2;

/** Thanh ngang 1 chỉ số theo campaign. */
function campaignBars(id: string, items: Item[], metric: string, title: string): DashChart | null {
  if (items.length < MIN_CATEGORIES) return null;
  return {
    id,
    kind: "hbar",
    title,
    unit: unitOf(metric),
    note: limitNote(items.length),
    data: items.slice(0, LIMIT).map(({ name, value }) => ({ name, value })),
    series: [{ key: "value", name: metricLabel(metric), color: colorOf(metric) }],
  };
}

/**
 * Tỷ trọng theo kênh, chỉ với chỉ số cộng được: [donut (2–5 kênh, mọi kênh > 0)?, thanh ngang]. Phần tử đầu là bản mặc định.
 * Mỗi kênh chỉ có 1 campaign → bỏ, vì trùng ý với biểu đồ theo campaign.
 */
function channelCharts(all: Item[], metric: string, period: string): DashChart[] {
  if (!isAdditive(metric)) return [];
  const items = all.filter((x) => x.value !== 0);
  const totals = new Map<string, number>();
  for (const x of items) totals.set(x.channel ?? "Không rõ kênh", (totals.get(x.channel ?? "Không rõ kênh") ?? 0) + x.value);
  const data = [...totals].map(([name, value]) => ({ name, value })).sort(byValue);
  if (data.length < MIN_CATEGORIES || data.length === items.length) return [];
  const base = { title: `${metricLabel(metric)} theo kênh — ${period}`, unit: "VND" as const };
  const bars: DashChart = {
    ...base,
    id: `${metric}_by_channel:hbar`,
    kind: "hbar",
    note: limitNote(data.length, "kênh"),
    data: data.slice(0, LIMIT),
    series: [{ key: "value", name: metricLabel(metric), color: colorOf(metric) }],
  };
  if (data.length <= DONUT_MAX_SLICES && data.every((d) => d.value > 0)) return [{ ...base, id: `${metric}_by_channel:donut`, kind: "donut", data, color: colorOf(metric) }, bars];
  return [bars];
}

/** Donut của bảng đã chia sẵn theo kênh: bỏ kênh 0 đồng, cần 2–5 kênh cùng dương. */
function shareDonut(items: Item[], metric: string, period: string): DashChart[] {
  const data = items.filter((x) => x.value !== 0).map(({ name, value }) => ({ name, value })).sort(byValue);
  if (!isAdditive(metric) || data.length < MIN_CATEGORIES || data.length > DONUT_MAX_SLICES || data.some((d) => d.value < 0)) return [];
  return [{ id: `${metric}_by_channel:donut`, kind: "donut", title: `${metricLabel(metric)} theo kênh — ${period}`, unit: "VND", data, color: colorOf(metric) }];
}

const present = (charts: (DashChart | null)[]) => charts.filter((c): c is DashChart => c !== null);

/** Số campaign theo mức của 1 chỉ số: tối đa 6 mức đều nhau. */
function histogram(id: string, items: Item[], metric: string): DashChart | null {
  if (items.length < HISTOGRAM_MIN_VALUES) return null;
  const values = items.map((x) => x.value);
  const bucket = (v: number, step: number) => Math.floor(v / step + 1e-9);
  const [min, max] = [Math.min(...values), Math.max(...values)];
  const step = [0.5, 1, 2, 5, 10, 20, 50, 100].find((s) => bucket(max, s) - bucket(min, s) < HISTOGRAM_MAX_BINS) ?? (max - min) / (HISTOGRAM_MAX_BINS - 1);
  const first = bucket(min, step);
  const count = bucket(max, step) - first + 1;
  if (count < MIN_CATEGORIES) return null;
  const text = (n: number) => String(Math.round(n * 100) / 100).replace(".", ",");
  return {
    id,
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

/** Nội dung thẻ "Cần chú ý", mỗi campaign một dòng. */
function flaggedNote(flagged: EvidenceRow[]): string {
  return flagged.map((r) => [r.campaign_name, r.channel, flagWhy(r)].filter(Boolean).join(" · ")).join("\n");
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
    card(metricLabel("ad_spend"), "spend", "VND", false),
    card("Doanh thu đối soát", "reconciled", "VND", true),
    card("Reported ROAS", "reportedRoas", "ratio", true),
    card("Reconciled ROAS", "reconciledRoas", "ratio", true),
    ...(flagged.length ? [{ label: "Campaign cần chú ý", value: flagged.length, unit: "count" as const, attention: true, note: flaggedNote(flagged) }] : []),
  ];
}

const spendItems = (rows: EvidenceRow[]): Item[] => rows.map((r) => ({ name: r.campaign_name, channel: r.channel, value: r.ad_spend }));

function roasCharts(rows: EvidenceRow[], period: string, median?: number): Pick<Built, "charts" | "extra"> {
  if (rows.length < MIN_CATEGORIES) return { charts: [], extra: [] };
  const pairs = sortRows(rows).filter((r) => r.reported_roas !== null || r.reconciled_roas !== null);
  const money = [...rows].sort((a, b) => b.ad_spend - a.ad_spend);
  const channel = channelCharts(spendItems(rows), "ad_spend", period);
  const roas = rows.map((r) => ({ name: r.campaign_name, channel: r.channel, value: r.reconciled_roas })).filter(notNull);
  return {
    // Theo kênh = cộng lại chi phí đã có ở biểu đồ 2 → chỉ hiện khi được chọn.
    charts: present([
      pairs.length < MIN_CATEGORIES
        ? null
        : {
            id: "roas_by_campaign:hbar_grouped",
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
        id: "spend_revenue_by_campaign:column_grouped",
        kind: "column",
        title: `${metricLabel("ad_spend")} và doanh thu đối soát — ${period}`,
        unit: "VND",
        note: limitNote(money.length),
        data: money.slice(0, LIMIT).map((r) => ({ name: r.campaign_name, spend: r.ad_spend, revenue: r.reconciled_revenue })),
        series: [
          { key: "spend", name: metricLabel("ad_spend"), color: METRIC_COLOR.ad_spend },
          { key: "revenue", name: metricLabel("reconciled_revenue"), color: METRIC_COLOR.reconciled_revenue },
        ],
      },
    ]),
    extra: present([channel[0] ?? null, histogram("roas_distribution:histogram", roas, "reconciled_roas"), ...channel.slice(1)]),
  };
}

/** ROAS = doanh thu / chi phí: doanh thu nào nằm trong ROAS nào. */
const ROAS_REVENUE: Record<string, "attributed_revenue" | "reconciled_revenue"> = { reported_roas: "attributed_revenue", reconciled_roas: "reconciled_revenue" };

/**
 * Vì sao ROAS đổi: chi phí và doanh thu của từng campaign tăng / giảm bao nhiêu tiền giữa 2 kỳ. Cùng thứ tự campaign với
 * biểu đồ so sánh. Campaign chỉ chạy 1 trong 2 kỳ → không vẽ (kỳ thiếu không phải 0), ghi ở chú thích.
 */
function roasDrivers(ids: string[], rows: EvidenceRow[], metric: string, base: string, target: string): DashChart | null {
  const revenue = ROAS_REVENUE[metric];
  if (!revenue) return null;
  const at = (id: string, period: string) => rows.find((r) => r.campaign_id === id && r.period === period);
  const pairs = ids.map((id) => [at(id, base), at(id, target)] as const);
  const both = pairs.flatMap(([b, t]) => (b && t ? [{ name: t.campaign_name, spend: t.ad_spend - b.ad_spend, revenue: t[revenue] - b[revenue] }] : []));
  if (both.length < MIN_CATEGORIES) return null;
  const single = pairs.flatMap(([b, t]) => (b && t ? [] : ((b ?? t)?.campaign_name ?? [])));
  return {
    id: "comparison_drivers:diverging_bar",
    kind: "hbar",
    title: `Vì sao ${metricLabel(metric)} đổi — ${base} và ${target}`,
    unit: "VND",
    note: [limitNote(both.length), single.length ? `Không gồm ${single.join(", ")}: chỉ chạy 1 trong 2 kỳ` : null].filter(Boolean).join(" · ") || undefined,
    diverging: true,
    data: both.slice(0, LIMIT),
    // Tên không mở đầu bằng tên chỉ số: insight-charts.ts nối "Chi phí quảng cáo …" vào cột giá trị, không phải cột thay đổi.
    series: [
      { key: "spend", name: `Thay đổi ${metricLabel("ad_spend").toLowerCase()}`, color: METRIC_COLOR.ad_spend },
      { key: "revenue", name: `Thay đổi ${metricLabel(revenue).toLowerCase()}`, color: METRIC_COLOR[revenue] },
    ],
  };
}

function comparisonCharts(all: Comparison[], rows: EvidenceRow[], targetRows: EvidenceRow[]): Pick<Built, "charts" | "extra"> {
  // Backend có thể so nhiều chỉ số cùng lúc → biểu đồ lấy Reconciled ROAS, không có thì chỉ số đầu tiên.
  const metric = all.some((c) => c.metric === "reconciled_roas") ? "reconciled_roas" : all[0].metric;
  const names = new Map(rows.map((r) => [r.campaign_id, r.campaign_name]));
  const items = all
    .filter((c) => c.metric === metric && (c.base_value !== null || c.target_value !== null))
    .sort((a, b) => (b.target_value ?? -Infinity) - (a.target_value ?? -Infinity));
  if (!items.length) return { charts: [], extra: [] };
  const { base_period: base, target_period: target } = items[0];
  const name = (c: Comparison) => names.get(c.campaign_id) ?? c.campaign_id;
  const diffs = items.filter((c) => c.diff !== null).sort((a, b) => b.diff! - a.diff!);
  // Quá giới hạn → giữ các campaign thay đổi nhiều nhất.
  const biggest = new Set([...diffs].sort((a, b) => Math.abs(b.diff!) - Math.abs(a.diff!)).slice(0, LIMIT));
  const channel = channelCharts(spendItems(targetRows), "ad_spend", target);
  const byCampaign: DashChart = {
    id: "comparison_by_campaign:column_grouped",
    kind: "column",
    title: `${metricLabel(metric)} theo campaign — ${base} và ${target}`,
    unit: unitOf(metric),
    note: limitNote(items.length),
    data: items.slice(0, LIMIT).map((c) => ({ name: name(c), base: c.base_value, target: c.target_value })),
    series: [
      { key: "base", name: base, color: `color-mix(in srgb, ${colorOf(metric)} 45%, white)` },
      { key: "target", name: target, color: colorOf(metric) },
    ],
  };
  const diff: DashChart | null =
    diffs.length < MIN_CATEGORIES
      ? null
      : {
          id: "comparison_diff:diverging_bar",
          kind: "hbar",
          title: `Chênh lệch ${metricLabel(metric)}`,
          unit: unitOf(metric),
          note: limitNote(diffs.length),
          diverging: true,
          data: diffs.filter((c) => biggest.has(c)).map((c) => ({ name: name(c), diff: c.diff })),
          series: [{ key: "diff", name: `${target} so với ${base}`, color: colorOf(metric) }],
        };
  const drivers = roasDrivers(items.map((c) => c.campaign_id), rows, metric, base, target);
  // Chênh lệch = hiệu 2 cột đã vẽ ở biểu đồ 1 → chỉ là mặc định khi không dựng được "vì sao đổi".
  return drivers
    ? { charts: [byCampaign, drivers], extra: present([diff, ...channel]) }
    : { charts: present([byCampaign, diff]), extra: channel };
}

/* ───────────── metric_table ───────────── */

/** Bảng đã xếp theo giá trị (xếp hạng, lọc) → giữ thứ tự; chưa xếp → cao xuống thấp. */
function ordered(items: Item[]): Item[] {
  const sorted = (dir: 1 | -1) => items.every((x, i) => i === 0 || (x.value - items[i - 1].value) * dir >= 0);
  return sorted(1) || sorted(-1) ? items : [...items].sort(byValue);
}

/** query_metric xếp theo campaign_id = đủ mọi campaign; xếp hạng / lọc xếp theo giá trị = chỉ một phần (docs/chart-rules.md 8.2).
 *  Theo kênh chỉ có vài dòng nên thứ tự dễ trùng: bảng đủ mọi kênh là bảng có số chung (`total`). */
export const isWholeTable = (t: MetricTable) => (t.group === "channel" ? t.total != null : true) && t.rows.every((r, i) => i === 0 || t.rows[i - 1].campaign_id <= r.campaign_id);

function metricDashboard(t: MetricTable): Built {
  const scope: DashScope = { metric: t.metric, periods: [t.period] };
  const items = t.rows.map((r) => ({ name: campaignName(r), channel: r.channel, value: decimalNumber(r.value) })).filter(notNull);
  const missing = t.rows.length - items.length;
  const word = rowWord(t);
  const count: DashCard = { label: `Số ${word}`, value: t.rows.length, unit: "count", note: missing ? `${missing} ${word} không tính được` : "trong bảng" };
  if (items.length === 0) return { ...EMPTY, cards: t.rows.length ? [count] : [], scope };
  const sorted = [...items].sort(byValue);
  const [top, low] = [sorted[0], sorted[sorted.length - 1]];
  if (items.length === 1) return { cards: [{ label: metricLabel(t.metric), value: top.value, unit: t.unit, note: top.name }, count], charts: [], extra: [], scope };
  // Bảng theo kênh: 1 biểu đồ thanh, kể cả kênh 0 đồng; donut vẽ lại đúng số đó nên chỉ hiện khi được chọn. Id như biểu đồ theo kênh của bảng campaign.
  const byChannel = t.group === "channel";
  const channel = byChannel ? shareDonut(items, t.metric, t.period) : channelCharts(items, t.metric, t.period);
  const spread = byChannel ? null : histogram("metric_distribution:histogram", items, t.metric);
  // Tỷ trọng theo kênh chỉ đúng khi bảng có đủ campaign; bảng top N / đã lọc → chỉ hiện khi được chọn.
  const second = isWholeTable(t) && !byChannel ? 1 : 0;
  return {
    scope,
    cards: [
      // Bảng có thể chỉ là top N hoặc đã lọc → mọi thẻ chỉ nói về "trong bảng".
      { label: "Cao nhất trong bảng", value: top.value, unit: t.unit, note: top.name },
      { label: "Thấp nhất trong bảng", value: low.value, unit: t.unit, note: low.name },
      count,
      ...(isAdditive(t.metric) ? [{ label: "Tổng trong bảng", value: sum(items.map((x) => x.value)), unit: t.unit, note: metricLabel(t.metric) }] : []),
    ],
    charts: present([campaignBars(byChannel ? `${t.metric}_by_channel:hbar` : "metric_by_campaign:hbar", byChannel ? sorted : ordered(items), t.metric, `${metricLabel(t.metric)} theo ${word} — ${t.period}`), ...channel.slice(0, second)]),
    extra: present([...channel.slice(second), spread]),
  };
}

/* ───────────── trend_table ───────────── */

/** Cột nhóm kỳ cũ (nhạt) cạnh kỳ mới (đậm), campaign có số kỳ mới cao nhất trước; không chạy kỳ nào thì kỳ đó không có cột. */
function twoPeriods(rows: { row: TrendTable["rows"][number]; values: (number | null)[] }[], t: TrendTable, label: string): DashChart {
  const [base, target] = t.periods;
  const items = [...rows].sort((a, b) => (b.values[1] ?? -Infinity) - (a.values[1] ?? -Infinity));
  return {
    id: "trend_by_campaign:column_grouped",
    kind: "column",
    title: `${label} theo ${rowWord(t)} — ${base} và ${target}`,
    unit: t.unit,
    note: limitNote(items.length, rowWord(t)),
    data: items.slice(0, LIMIT).map(({ row, values }) => ({ name: campaignName(row), base: values[0], target: values[1] })),
    series: [
      { key: "base", name: base, color: `color-mix(in srgb, ${colorOf(t.metric)} 45%, white)` },
      { key: "target", name: target, color: colorOf(t.metric) },
    ],
  };
}

function trendDashboard(t: TrendTable): Built {
  const last = t.periods.length - 1;
  if (last < 0 || !t.rows.length) return EMPTY;
  const label = metricLabel(t.metric);
  const totals = t.totals.map(decimalNumber);
  const [now, before] = [totals[last] ?? null, last > 0 ? (totals[last - 1] ?? null) : null];
  const best = totals.reduce<number | null>((b, v, i) => (v !== null && (b === null || v > totals[b]!) ? i : b), null);
  const diff = now !== null && before !== null ? now - before : null;
  const knownTotals = totals.filter((v) => v !== null).length;
  const drawable = t.rows
    .map((row) => {
      const values = row.values.map(decimalNumber);
      return { row, values, lastKnown: values.findLastIndex((value) => value !== null) };
    })
    .filter((series) => series.lastKnown !== -1);
  if (!drawable.length && !knownTotals) return EMPTY;

  const latest = t.rows
    .map((r) => ({ name: campaignName(r), channel: r.channel, value: decimalNumber(r.values[last]) }))
    .filter(notNull)
    .sort(byValue);
  // Ưu tiên kỳ gần nhất có số rồi xếp theo giá trị. Giữ thứ tự bảng để màu không đổi theo hạng.
  const rank = [...drawable].sort((a, b) => b.lastKnown - a.lastKnown || b.values[b.lastKnown]! - a.values[a.lastKnown]!);
  const chosen = new Set(rank.slice(0, LINE_MAX_SERIES));
  const lines = drawable.filter((series) => chosen.has(series));

  // Tổng mỗi kỳ: 1 campaign thì trùng ý với đường theo campaign → bỏ.
  const totalTitle = isAdditive(t.metric) ? `Tổng ${label.toLowerCase()} mỗi kỳ` : `${label} chung mỗi kỳ`;
  const totalData = t.periods.map((name, i) => ({ name, value: totals[i] }));
  const totalSeries = [{ key: "value", name: label, color: colorOf(t.metric) }];
  const hasTotals = t.rows.length >= MIN_CATEGORIES;
  const channel = channelCharts(latest, t.metric, t.periods[last]);
  const byCampaign = campaignBars("trend_latest_by_campaign:hbar", latest, t.metric, `${label} — ${t.periods[last]}`);
  // Không có line (< 3 kỳ) thì biểu đồ 2 là kỳ mới nhất: tỷ trọng theo kênh, hoặc theo campaign khi chỉ số không cộng được.
  const [latestView, ...rest] = isAdditive(t.metric) ? [channel[0] ?? null, ...channel.slice(1), byCampaign] : [byCampaign];
  const hasLines = t.periods.length >= LINE_MIN_POINTS && lines.length > 0;
  // Đúng 2 kỳ = so sánh: từng campaign, kỳ cũ cạnh kỳ mới. 2 cột tổng chỉ lặp lại số ở Overview (Khuê 2026-12-23: "hơi off").
  const pairs = t.periods.length === 2 && drawable.length >= MIN_CATEGORIES ? twoPeriods(drawable, t, label) : null;

  const totalColumns: DashChart | null =
    last === 0 || !hasTotals || knownTotals < MIN_CATEGORIES
      ? null
      : { id: "trend_total:column", kind: "column", title: totalTitle, unit: t.unit, data: totalData, series: totalSeries };
  // Chỉ số không cộng được: "theo campaign kỳ mới nhất" = đúng nửa số cột của `pairs` → không vẽ lại.
  const repeats = pairs !== null && !isAdditive(t.metric);

  return {
    scope: { metric: t.metric, periods: last > 0 ? [t.periods[0], t.periods[last]] : [t.periods[0]], campaigns: t.rows.length, rows: rowWord(t) },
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
      ...(best !== null && last > 1 ? [{ label: "Kỳ cao nhất", value: totals[best], unit: t.unit, note: t.periods[best] }] : []),
    ],
    charts: present([
      pairs,
      // Line cần ≥ 3 kỳ; ít hơn thì cột tổng mỗi kỳ đã đủ.
      !hasLines
        ? null
        : {
            id: "trend_by_campaign:line",
            kind: "line",
            title: `${label} theo ${rowWord(t)}`,
            unit: t.unit,
            note: drawable.length > LINE_MAX_SERIES ? `${LINE_MAX_SERIES}/${drawable.length} ${rowWord(t)}` : undefined,
            data: t.periods.map((p, i) => ({ name: p, ...Object.fromEntries(lines.map((series, k) => [`c${k}`, series.values[i]])) })),
            series: lines.map(({ row }, k) => ({
              key: `c${k}`,
              name: campaignName(row),
              color: CAMPAIGN_COLORS[k % CAMPAIGN_COLORS.length],
              dashed: k >= CAMPAIGN_COLORS.length,
            })),
          },
      pairs ? null : totalColumns,
      hasLines || repeats ? null : latestView,
    ]),
    extra: present([
      pairs ? totalColumns : null,
      hasLines || repeats ? latestView : null,
      t.periods.length < LINE_MIN_POINTS || !hasTotals || knownTotals < LINE_MIN_POINTS
        ? null
        : { id: "trend_total:line", kind: "line", title: totalTitle, unit: t.unit, data: totalData, series: totalSeries },
      ...rest,
    ]),
  };
}

/* ───────────── chọn theo dữ liệu ───────────── */

type ReportData = Pick<PublishedReport, "rows" | "comparisons" | "thresholds" | "metric_table" | "trend_table">;

/** Kỳ mà thẻ số, biểu đồ và câu kết luận nói về: kỳ đích khi so sánh (`rows` có dòng của cả 2 kỳ), không thì kỳ mới nhất. */
export const mainPeriod = (r: Pick<PublishedReport, "rows" | "comparisons">): string | undefined =>
  r.comparisons?.[0]?.target_period ?? groupByPeriod(r.rows)[0]?.[0];

function build(r: ReportData): Built {
  if (r.trend_table) return trendDashboard(r.trend_table);
  if (r.metric_table) return metricDashboard(r.metric_table);
  const comparison = r.comparisons?.[0];
  const period = mainPeriod(r);
  if (!period) return EMPTY;
  const rows = r.rows.filter((x) => x.period === period);
  const baseRows = comparison ? r.rows.filter((x) => x.period === comparison.base_period) : [];
  return {
    scope: rows.length ? { periods: [period], base: comparison?.base_period, campaigns: rows.length } : null,
    cards: rows.length ? roasCards(rows, baseRows, comparison?.base_period ?? "") : [],
    ...(comparison ? comparisonCharts(r.comparisons!, r.rows, rows) : roasCharts(rows, period, r.thresholds?.[period]?.reported_roas_median)),
  };
}

/** Mọi biểu đồ frontend dựng được cho report này — khớp danh sách ở docs/chart-rules.md mục 8 (trừ `kpi`, `detail:table`). */
export function allowedCharts(r: ReportData): DashChart[] {
  const { charts, extra } = build(r);
  return [...charts, ...extra];
}

/** Phần trước dấu ":" của id: cùng dữ liệu, khác cách vẽ (vd `ad_spend_by_channel:donut` / `:hbar`). */
const subject = (id: string) => id.split(":")[0];

/**
 * Báo cáo đã gửi, hoặc số liệu của bản nháp Gate 2 (`draft_report.evidence`).
 * `chartId` (chart_choice.id do backend chọn): biểu đồ đó lên làm biểu đồ chính, thay bản mặc định cùng dữ liệu;
 * id lạ, `…:kpi`, `detail:table` hoặc không có → dashboard mặc định (thẻ số và bảng luôn có sẵn).
 */
export function buildDashboard(r: ReportData, chartId?: string | null): Dashboard {
  const { cards, charts, extra, scope } = build(r);
  const picked = chartId ? [...charts, ...extra].find((c) => c.id === chartId) : undefined;
  const others = charts.filter((c) => !picked || subject(c.id) !== subject(picked.id));
  return { cards, charts: [...(picked ? [picked] : []), ...others].slice(0, MAX_PANELS), scope };
}
