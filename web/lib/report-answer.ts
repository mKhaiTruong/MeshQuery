/**
 * Câu trả lời của báo cáo, cho card Overview của t9.
 * Mặt card: 1 dòng số lớn, số của ai, từ bao nhiêu thành bao nhiêu (`figures`).
 * Mở card: thêm `story` = vì sao / số đó nghĩa là gì, kể bằng tiền và lời thường cho người không rành ROAS (Khuê 2026-12-23).
 * Hàm thuần, chỉ cộng trừ nhân chia số Analyst đã duyệt; không có số để nói → null.
 */
import type { Comparison, EvidenceRow, MetricTable, PublishedReport, TrendTable } from "./contract";
import { isAdditive, isWholeTable, mainPeriod, rowWord, type DashCard, type DashUnit } from "./dashboard-rules";
import { format } from "./dash-format";
import { decimalNumber, metricLabel } from "./metric";
import { sayPeriods } from "./period-text";

export interface Figure {
  value: number;
  /** Số này là gì (chỉ số nào / kỳ nào), viết ngay dưới số. */
  label: string;
  /** Khoá chuỗi trong dashboard-rules → ô màu cạnh nhãn trùng màu thanh trên biểu đồ. */
  series?: string;
}

/** Màu theo việc của số, như biểu đồ: chi phí / nền tảng báo / đối soát; `plain` = câu chuyện chỉ có 1 loại số, `down` = phần giảm. */
export type Tone = "spend" | "reported" | "reconciled" | "plain" | "down";
export interface StoryRow {
  label: string;
  /** Nói thêm về cả dòng: "6,0 lần tiền chi", "mới chạy". */
  note?: string;
  tone: Tone;
  /** 1 thanh, hoặc [kỳ cũ, kỳ mới]. `note` cạnh số: "tháng 9/2026", "40%". */
  bars: { value: number; note?: string; old?: boolean }[];
}
/** Vài thanh cùng một thước đo dưới 1 câu kết luận. */
export interface Story {
  title: string;
  unit: DashUnit;
  /** Viết sau mỗi số: " đồng". */
  suffix?: string;
  /** Số là phần tăng / giảm → ghi dấu + −. */
  signed?: boolean;
  rows: StoryRow[];
}

export interface Answer {
  /** Số của ai: tên campaign, hoặc tên chỉ số khi là số tổng. */
  name: string;
  /** Nói thêm về `name`, chữ nhỏ cạnh tên. */
  note?: string;
  unit: DashUnit;
  /** 1 số, hoặc [trước, sau]. */
  figures: Figure[];
  /** Dải số bên dưới là số của ai (khi khác `name`). */
  rest?: string;
  /** Thẻ số đã nói ở đây (nhãn bắt đầu bằng) → khỏi lặp ở dải số. */
  said: string[];
  story: Story | null;
}

type Report = Pick<PublishedReport, "rows" | "comparisons" | "metric_table" | "trend_table">;

const STORY_MAX = 5; // campaign trong 1 câu chuyện; đông hơn thì gộp / lấy các dòng lớn nhất

export function reportAnswer(r: Report): Answer | null {
  if (r.trend_table) return trend(r.trend_table);
  if (r.metric_table) return table(r.metric_table);
  return r.comparisons?.length ? change(r.comparisons, r.rows) : roas(r);
}

/** Thẻ số chưa nói ở câu trả lời → dải số bên dưới. */
export const restCards = (cards: DashCard[], { said }: Answer) => cards.filter((c) => !said.some((x) => c.label.startsWith(x)));

/* ───────────── xu hướng: kỳ đầu → kỳ cuối (có số) ───────────── */

function trend(t: TrendTable): Answer | null {
  const known = t.periods.flatMap((period, i) => {
    const value = decimalNumber(t.totals[i]);
    return value === null ? [] : [{ i, value, label: capital(sayPeriods(period)) }];
  });
  if (known.length < 2) return null;
  const [first, last] = [known[0], known[known.length - 1]];
  const pct = isAdditive(t.metric) && first.value > 0 ? Math.round((last.value / first.value - 1) * 100) : null;
  return {
    name: metricLabel(t.metric),
    note: `${t.rows.length} ${rowWord(t)}`,
    unit: t.unit,
    figures: [first, { ...last, label: pct === null ? last.label : `${last.label} · ${pct > 0 ? "+" : pct < 0 ? "−" : ""}${Math.abs(pct)}%` }].map(({ value, label }) => ({ value, label })),
    said: ["Kỳ mới nhất"],
    story: (isAdditive(t.metric) && movers(t, first.i, last.i, last.value - first.value)) || perCoin(t.metric, known.map((p) => ({ name: p.label, value: p.value }))),
  };
}

/** Phần tăng / giảm của tổng đến từ campaign nào. Campaign chưa chạy kỳ đầu góp cả số kỳ cuối (tổng kỳ đầu không có nó). */
function movers(t: TrendTable, first: number, last: number, total: number): Story | null {
  const rows = t.rows
    .map((x) => {
      const [a, b] = [decimalNumber(x.values[first]), decimalNumber(x.values[last])];
      return { name: x.campaign_name ?? x.campaign_id, value: (b ?? 0) - (a ?? 0), note: a === null ? "mới chạy" : b === null ? "đã dừng" : undefined };
    })
    .filter((x) => x.value)
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
  const top = rows.find((x) => x.value > 0 === total > 0);
  if (!total || !top || rows.length < 2) return null;
  return {
    title: `${total > 0 ? "Tăng" : "Giảm"} ${format(Math.abs(total), "VND")}, nhiều nhất từ ${top.name}`,
    unit: "VND",
    signed: true,
    rows: rows.slice(0, STORY_MAX).map(({ name, value, note }) => ({ label: name, note, tone: value > 0 ? "plain" : "down", bars: [{ value }] })),
  };
}

/* ───────────── bảng 1 chỉ số ───────────── */

/** Đủ campaign + cộng được → tổng; xếp hạng / lọc → dòng đầu (là câu trả lời, dù xếp cao xuống hay thấp lên). */
function table(t: MetricTable): Answer | null {
  const label = metricLabel(t.metric);
  const word = rowWord(t);
  const count = `Số ${word}`; // nhãn thẻ đếm dòng ở dashboard-rules
  const items = t.rows.flatMap((x) => {
    const value = decimalNumber(x.value);
    return value === null ? [] : [{ name: x.campaign_name ?? x.campaign_id, value }];
  });
  if (!items.length) return null;
  if (t.adjustment) return adjusted(t, label);
  // Hỏi 1 con số mà số đó không cộng ra từ các dòng được (ROAS) → số to là số chung backend tính, đúng số trong lời; campaign
  // cao nhất / thấp nhất nằm ở dải số bên dưới.
  const total = decimalNumber(t.total);
  if (total !== null && t.rows.length > 1 && !isAdditive(t.metric)) {
    const all = `Chung ${t.rows.length} ${word}`;
    const best = [...items].sort((a, b) => b.value - a.value);
    return { name: label, unit: t.unit, figures: [{ value: total, label: all }], said: [count], story: perCoin(t.metric, [{ name: all, value: total }, ...best]) };
  }
  if (items.length === 1) return { name: items[0].name, unit: t.unit, figures: [{ value: items[0].value, label }], said: [label, count], story: perCoin(t.metric, items) };
  const whole = isWholeTable(t);
  if (whole && isAdditive(t.metric)) {
    const total = items.reduce((sum, x) => sum + x.value, 0);
    return { name: label, unit: t.unit, figures: [{ value: total, label: `Tổng ${items.length} ${word}` }], said: ["Tổng", count], story: shares(items, total, word) };
  }
  const ranked = whole ? [...items].sort((a, b) => b.value - a.value) : items;
  const [top, second] = ranked;
  const low = top.value < ranked[ranked.length - 1].value;
  const edge = low ? "Thấp nhất" : "Cao nhất";
  const gap = Math.abs(top.value - second.value);
  // Cùng số với dòng đứng đầu → nói ra, để không ai tưởng dòng này thắng một mình.
  const ties = ranked.slice(1).filter((x) => x.value === top.value);
  const tied = ties.length > 1 ? `, ngang với ${ties.length} ${word} khác` : ties.length ? `, ngang với ${ties[0].name}` : "";
  return {
    name: top.name,
    unit: t.unit,
    figures: [{ value: top.value, label: `${label}, ${edge.toLowerCase()} trong ${items.length} ${word}${tied}` }],
    said: [edge, count],
    story: perCoin(t.metric, ranked) ?? {
      title: gap ? `${low ? "Kém" : "Hơn"} ${second.name} ${format(gap, "VND")}` : `Ngang với ${second.name}`,
      unit: "VND",
      rows: ranked.slice(0, STORY_MAX).map((x) => ({ label: x.name, tone: "plain", bars: [{ value: x.value }] })),
    },
  };
}

/** Manager tự cộng / trừ một số tiền → số to là kết quả; bên dưới kể đủ 3 số, số nào của Manager thì ghi là của Manager. */
function adjusted(t: MetricTable, label: string): Answer | null {
  const [total, amount, result] = [t.total, t.adjustment!.amount, t.adjustment!.result].map(decimalNumber);
  if (total === null || amount === null || result === null) return null;
  const add = t.adjustment!.op === "add";
  const [base, change] = [format(total, "VND"), format(amount, "VND")];
  return {
    name: label,
    unit: t.unit,
    figures: [{ value: result, label: `${base} từ dữ liệu ${add ? "+" : "−"} ${change} Manager đưa vào` }],
    said: ["Tổng", "Số campaign"],
    story: {
      title: `${base} ${add ? "cộng" : "trừ"} ${change} ${add ? "thành" : "còn"} ${format(result, "VND")}`,
      unit: "VND",
      rows: [
        { label: "Từ dữ liệu", note: `${t.rows.length} campaign`, tone: "plain", bars: [{ value: total }] },
        { label: "Manager đưa vào", note: t.adjustment!.note ?? undefined, tone: add ? "plain" : "down", bars: [{ value: add ? amount : -amount }] },
        { label: "Kết quả", tone: "plain", bars: [{ value: result }] },
      ],
    },
  };
}

/** Số tổng gồm những phần nào; ngoài STORY_MAX − 1 campaign lớn nhất thì gộp lại. */
function shares(items: Item[], total: number, word: string): Story | null {
  if (total <= 0 || items.some((x) => x.value < 0)) return null;
  const sorted = [...items].sort((a, b) => b.value - a.value);
  const shown = sorted.length > STORY_MAX ? sorted.slice(0, STORY_MAX - 1) : sorted;
  const others = sorted.slice(shown.length);
  if (others.length) shown.push({ name: `${others.length} ${word} khác`, value: others.reduce((sum, x) => sum + x.value, 0) });
  const pct = (v: number) => `${Math.round((v / total) * 100)}%`;
  return {
    title: `${sorted[0].name} chiếm ${pct(sorted[0].value)}`,
    unit: "VND",
    rows: shown.map((x) => ({ label: x.name, tone: "plain", bars: [{ value: x.value, note: pct(x.value) }] })),
  };
}

type Item = { name: string; value: number };

/** ROAS bằng lời thường: 1 đồng chi ra mang về mấy đồng. Thanh đầu là chính 1 đồng đó: thanh nào ngắn hơn nó là lỗ.
 *  Chỉ số khác → null. */
function perCoin(metric: string, items: Item[]): Story | null {
  const tone = metric === "reconciled_roas" ? "reconciled" : metric === "reported_roas" ? "reported" : null;
  if (!tone) return null;
  return {
    title: tone === "reconciled" ? "Cứ chi 1 đồng thì thu về" : "Cứ chi 1 đồng, nền tảng báo thu về",
    unit: "ratio",
    suffix: " đồng",
    rows: [{ label: "Chi ra", tone: "spend", bars: [{ value: 1 }] }, ...items.slice(0, STORY_MAX).map((x): StoryRow => ({ label: x.name, tone, bars: [{ value: x.value }] }))],
  };
}

/* ───────────── so 2 kỳ: campaign đổi nhiều nhất ───────────── */

/** ROAS nào = doanh thu nào / chi phí. */
const REVENUE = {
  reported_roas: { key: "attributed_revenue", label: "Doanh thu nền tảng báo", tone: "reported" },
  reconciled_roas: { key: "reconciled_revenue", label: "Doanh thu đối soát", tone: "reconciled" },
} as const;

/** Chỉ số = chỉ số của biểu đồ 01. */
function change(all: Comparison[], rows: EvidenceRow[]): Answer | null {
  const metric = all.some((c) => c.metric === "reconciled_roas") ? "reconciled_roas" : all[0].metric;
  const [top] = all.filter((c) => c.metric === metric && c.diff).sort((a, b) => Math.abs(b.diff!) - Math.abs(a.diff!));
  if (!top) return null; // không campaign nào đổi, hoặc không campaign nào chạy cả 2 kỳ
  const at = (period: string) => rows.find((x) => x.campaign_id === top.campaign_id && x.period === period);
  const [before, after] = [at(top.base_period), at(top.target_period)];
  const when = [sayPeriods(top.base_period), sayPeriods(top.target_period)];
  return {
    name: (after ?? before)?.campaign_name ?? top.campaign_id,
    note: `${metricLabel(metric)} đổi nhiều nhất`,
    unit: metric.endsWith("_roas") ? "ratio" : "VND",
    figures: [
      { value: top.base_value!, label: capital(when[0]), series: "base" },
      { value: top.target_value!, label: capital(when[1]), series: "target" },
    ],
    rest: everyone(rows.filter((x) => x.period === top.target_period)),
    said: ["Campaign cần chú ý"],
    story: metric in REVENUE && before && after ? whyRoasMoved(REVENUE[metric as keyof typeof REVENUE], before, after, when) : null,
  };
}

/** ROAS đổi vì tiền chi đổi, vì tiền về đổi, hay cả hai. */
function whyRoasMoved({ key, label, tone }: (typeof REVENUE)[keyof typeof REVENUE], before: EvidenceRow, after: EvidenceRow, when: string[]): Story {
  const say = (d: number, up: string, down: string) => (d ? `${d > 0 ? up : down} ${format(Math.abs(d), "VND")}` : "giữ nguyên");
  const pair = (a: number, b: number) => [{ value: a, note: when[0], old: true }, { value: b, note: when[1] }];
  return {
    title: `Chi ${say(after.ad_spend - before.ad_spend, "thêm", "bớt")}, doanh thu ${say(after[key] - before[key], "tăng", "giảm")}`,
    unit: "VND",
    rows: [
      { label: metricLabel("ad_spend"), tone: "spend", bars: pair(before.ad_spend, after.ad_spend) },
      { label, tone, bars: pair(before[key], after[key]) },
    ],
  };
}

/* ───────────── ROAS 1 kỳ ───────────── */

/** Campaign ⚑ lệch nhiều nhất; không campaign nào bị ⚑ → số chung của cả báo cáo. */
function roas(r: Report): Answer | null {
  const rows = r.rows.filter((x) => x.period === mainPeriod(r));
  const flagged = rows
    .filter((x) => x.flagged && x.reported_roas !== null && x.reconciled_roas !== null)
    .sort((a, b) => b.reported_roas! - b.reconciled_roas! - (a.reported_roas! - a.reconciled_roas!));
  if (flagged.length) {
    const [top] = flagged;
    const figures = pair(top.reported_roas!, top.reconciled_roas!);
    return {
      name: top.campaign_name,
      note: flagged.length > 1 ? `và ${flagged.length - 1} campaign nữa` : undefined,
      unit: "ratio",
      figures,
      rest: everyone(rows),
      said: ["Campaign cần chú ý"],
      story: spentAndBack(`Nền tảng báo dư ${format(top.attributed_revenue - top.reconciled_revenue, "VND")}`, top, figures),
    };
  }
  const sum = (key: keyof Money) => rows.reduce((n, x) => n + x[key], 0);
  const all: Money = { ad_spend: sum("ad_spend"), attributed_revenue: sum("attributed_revenue"), reconciled_revenue: sum("reconciled_revenue") };
  if (!all.ad_spend) return null;
  const checked = rows.length > 1 && rows.some((x) => x.flagged !== undefined); // hỏi đúng 1 campaign → nói tên nó
  const figures = pair(all.attributed_revenue / all.ad_spend, all.reconciled_revenue / all.ad_spend, checked ? " chung" : "");
  return {
    name: checked ? "Không campaign nào cần chú ý" : everyone(rows),
    unit: "ratio",
    figures,
    rest: checked ? everyone(rows) : undefined,
    said: ["Reported ROAS", "Reconciled ROAS"],
    story: spentAndBack(`Chi ${format(all.ad_spend, "VND")}, thu về ${format(all.reconciled_revenue, "VND")}`, all, figures),
  };
}

const pair = (reported: number, reconciled: number, tail = ""): Figure[] => [
  { value: reported, label: `Reported ROAS${tail}`, series: "reported" },
  { value: reconciled, label: `Reconciled ROAS${tail}`, series: "reconciled" },
];

type Money = Pick<EvidenceRow, "ad_spend" | "attributed_revenue" | "reconciled_revenue">;

/** Chi bao nhiêu, nền tảng báo thu về bao nhiêu, đối soát còn bao nhiêu; 2 ROAS ở câu trả lời = mấy lần tiền chi. */
function spentAndBack(title: string, money: Money, figures: Figure[]): Story {
  const back = ({ key, label, tone }: (typeof REVENUE)[keyof typeof REVENUE], roas: Figure): StoryRow => ({
    label, tone, note: `${format(roas.value, "ratio")} lần tiền chi`, bars: [{ value: money[key] }],
  });
  return {
    title,
    unit: "VND",
    rows: [{ label: metricLabel("ad_spend"), tone: "spend", bars: [{ value: money.ad_spend }] }, back(REVENUE.reported_roas, figures[0]), back(REVENUE.reconciled_roas, figures[1])],
  };
}

const everyone = (rows: { campaign_name: string }[]) => (rows.length === 1 ? rows[0].campaign_name : `Cả ${rows.length} campaign`);
const capital = (t: string) => t[0].toUpperCase() + t.slice(1);
