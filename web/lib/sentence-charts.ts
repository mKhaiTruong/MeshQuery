/**
 * Câu của "Lời diễn giải" → biểu đồ trên dashboard mà câu đó nói tới ("Nghe báo cáo": đọc câu nào thì làm nổi biểu đồ đó).
 * Hàm thuần, tất định, không LLM. Chỉ dữ liệu: việc hiển thị do nơi dùng quyết định.
 *
 *   linkSentences(sentences, charts) → mỗi câu một danh sách SentenceLink, biểu đồ liên quan nhất trước, tối đa 2.
 *
 * Một câu khớp một biểu đồ theo 2 cách:
 * - điểm dữ liệu: câu chứa nguyên cụm tên của một điểm (data[].name: tên campaign, tên kênh, kỳ "2026-10"),
 *   hoặc tên một đường / nhóm cột (series[].name: campaign trên biểu đồ đường, kỳ trên cột so sánh);
 * - từ gợi ý (CHART_CUES): chỉ số / chủ đề của câu ("ROAS", "chi phí", "so với", "xu hướng"…) → tiền tố id biểu đồ.
 * Thứ tự: khớp cả gợi ý lẫn điểm → chỉ gợi ý → chỉ điểm; bằng nhau thì theo thứ tự biểu đồ trong `charts`.
 * Luật thêm: (1) câu có gợi ý ROAS / trung vị-ngưỡng-cờ thì bỏ gợi ý tiền; (2) có biểu đồ khớp gợi ý thì bỏ biểu đồ chỉ khớp điểm.
 * So khớp không phân biệt hoa thường, nguyên từ theo ranh giới chữ / số Unicode (như speech-text.ts).
 */
import type { DashChart } from "@/lib/dashboard-rules";

export type SentenceLink = {
  chartId: string;
  /** Tên điểm dữ liệu (đúng như data[].name, kể cả tiền tố "⚑ ") câu nhắc tới; [] khi chỉ khớp bằng gợi ý. */
  points: string[];
  /** Tên đường / nhóm cột (series[].name) câu nhắc tới, vd campaign trên biểu đồ đường; bỏ khi không có. */
  series?: string[];
  /** Ô chính xác (điểm × series) vế đang đọc nhắc tới (refineLinks): chỉ các thanh này rõ. */
  cells?: { point: string; series: string }[];
  /** Vế nhắc tới đường tham chiếu (trung vị) của biểu đồ (refineLinks). */
  reference?: boolean;
};

/** Tối đa số biểu đồ cho mỗi câu. */
const MAX_LINKS = 2;

/** Biểu đồ đích của một gợi ý: tiền tố id (phần trước ":"), "*_by_channel" = mọi biểu đồ theo kênh, "reference" = biểu đồ có đường ngưỡng. */
type CueTarget = string;

/**
 * Bảng từ gợi ý → biểu đồ. Thêm gợi ý: thêm từ vào `words` hoặc thêm 1 dòng. `charts` xếp theo mức liên quan (trong cùng 1 dòng).
 * `channel: true`: biểu đồ theo kênh chỉ tính khi câu thật sự nói về kênh ("kênh" hoặc tên kênh đứng riêng, không nằm trong tên campaign).
 */
export const CHART_CUES: readonly {
  words: readonly string[];
  charts: readonly CueTarget[];
  channelOnly?: readonly CueTarget[];
  /** Nhóm cho luật ưu tiên: câu có gợi ý "roas" / "threshold" thì bỏ gợi ý "money" (xem linkSentences). */
  group?: "roas" | "money" | "threshold";
}[] = [
  // Chỉ số ROAS (2 cách tính).
  { group: "roas", words: ["ROAS", "Reported", "Reconciled", "đối soát", "nền tảng báo"], charts: ["roas_by_campaign", "metric_by_campaign", "trend_latest_by_campaign"] },
  // Tiền: chi phí, doanh thu.
  {
    group: "money",
    words: ["chi phí", "chi tiêu", "spend", "doanh thu", "Net Sales"],
    charts: ["spend_revenue_by_campaign", "comparison_drivers", "metric_by_campaign", "trend_latest_by_campaign"],
    channelOnly: ["*_by_channel"],
  },
  // Kênh.
  { words: ["kênh"], charts: ["*_by_channel"] },
  // So sánh 2 kỳ.
  { words: ["so với", "tăng", "giảm", "chênh", "thay đổi"], charts: ["comparison_by_campaign", "comparison_drivers", "comparison_diff"] },
  // Xu hướng nhiều kỳ (≥ 3 kỳ được nhắc tới cũng tính, xem PERIODS_FOR_TREND).
  { words: ["xu hướng", "qua các tháng", "theo tháng", "mỗi kỳ", "các kỳ"], charts: ["trend_by_campaign", "trend_total"] },
  // Tổng các campaign mỗi kỳ (chỉ có ở dashboard xu hướng).
  { words: ["tổng"], charts: ["trend_total"] },
  // Xếp hạng / lọc.
  { words: ["cao nhất", "thấp nhất", "xếp hạng", "trở lên", "trở xuống"], charts: ["metric_by_campaign", "trend_latest_by_campaign"] },
  // Ngưỡng / cờ → biểu đồ có đường tham chiếu (hiện chỉ roas_by_campaign: "Trung vị Reported ROAS").
  { group: "threshold", words: ["trung vị", "ngưỡng", "đánh cờ", "cờ"], charts: ["reference"] },
];

/** Câu nhắc ≥ chừng này kỳ khác nhau → coi như nói về xu hướng. */
const PERIODS_FOR_TREND = 3;
const TREND_CUE: readonly CueTarget[] = ["trend_by_campaign", "trend_total"];

/* ───────────── so khớp nguyên cụm ───────────── */

const B_START = "(?<![\\p{L}\\p{N}])";
const B_END = "(?![\\p{L}\\p{N}])";
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Regex khớp nguyên cụm. Mặc định không cờ "g" (dùng .test nhiều lần an toàn, không giữ lastIndex); strip cần "g" để thay hết. */
const phraseRe = (phrases: readonly string[], flags = "iu") =>
  new RegExp(`${B_START}(?:${[...phrases].sort((a, b) => b.length - a.length).map((p) => escape(p).replace(/\s+/g, "\\s+")).join("|")})${B_END}`, flags);

/** Tên hiển thị của điểm → cách viết có thể gặp trong câu: bỏ "⚑ "; kỳ "2026-10" còn viết "10/2026". */
function spellings(name: string): string[] {
  const base = name.replace(/^⚑\s*/, "").trim();
  const out = [base];
  const m = /^(\d{4})-(\d{2})$/.exec(base);
  if (m) out.push(`${m[2]}/${m[1]}`, `${Number(m[2])}/${m[1]}`);
  return out.filter(Boolean);
}

/** Các tên trong `names` xuất hiện trong `text` (giữ nguyên tên gốc, theo thứ tự của `names`). */
function mentioned(text: string, names: readonly string[]): string[] {
  return names.filter((n) => phraseRe(spellings(n)).test(text));
}

/** Xóa các tên đã khớp khỏi câu (thay bằng khoảng trắng) — để "Google" trong "Google Search Brand" không tính là nói về kênh. */
function strip(text: string, names: readonly string[]): string {
  const all = names.flatMap(spellings);
  return all.length ? text.replace(phraseRe(all, "giu"), " ") : text;
}

const PERIOD_RE = /(?<![\p{L}\p{N}])(?:(\d{4})-(\d{1,2})|(\d{1,2})\/(\d{4}))(?![\p{L}\p{N}])/gu;
function periodCount(text: string): number {
  const seen = new Set<string>();
  for (const m of text.matchAll(PERIOD_RE)) seen.add(m[1] ? `${m[1]}-${Number(m[2])}` : `${m[4]}-${Number(m[3])}`);
  return seen.size;
}

/* ───────────── biểu đồ ───────────── */

const subject = (id: string) => id.split(":")[0];
const isChannel = (c: DashChart) => subject(c.id).endsWith("_by_channel");
const hasReference = (c: DashChart) => "reference" in c && c.reference !== undefined;
const targetMatches = (t: CueTarget, c: DashChart) =>
  t === "reference" ? hasReference(c) : t === "*_by_channel" ? isChannel(c) : subject(c.id) === t;

const dataNames = (c: DashChart) => c.data.map((d) => d.name);
const seriesNames = (c: DashChart) => ("series" in c ? c.series.map((s) => s.name) : []);

/**
 * Mỗi câu → các biểu đồ trong `charts` mà câu nói tới (biểu đồ liên quan nhất trước, tối đa 2). Câu không khớp gì → [].
 * Chỉ trả id có trong `charts`; `points` / `series` chỉ gồm tên có thật trong biểu đồ đó.
 */
export function linkSentences(sentences: readonly string[], charts: readonly DashChart[]): SentenceLink[][] {
  const cueRes = CHART_CUES.map((c) => phraseRe(c.words));
  // Tên điểm của các biểu đồ không theo kênh (campaign, kỳ): xóa khỏi câu trước khi xét câu có nói về kênh không.
  const nonChannelNames = [...new Set(charts.filter((c) => !isChannel(c)).flatMap((c) => [...dataNames(c), ...seriesNames(c)]))];
  const channelNames = [...new Set(charts.filter(isChannel).flatMap(dataNames))];

  return sentences.map((sentence) => {
    const rest = strip(sentence, mentioned(sentence, nonChannelNames));
    const talksChannel = phraseRe(["kênh"]).test(rest) || mentioned(rest, channelNames).length > 0;

    // Gợi ý: biểu đồ đích → mức liên quan (dòng gợi ý khớp sớm hơn + vị trí trong dòng).
    const cued = new Set<CueTarget>();
    const hitCue = CHART_CUES.map((_, i) => cueRes[i].test(sentence));
    // Luật 1: câu nói về ROAS hoặc trung vị / ngưỡng / cờ → chữ về tiền trong câu ("đối soát với Net Sales", "có chi tiêu trở lên")
    // chỉ là giải thích cách tính / điều kiện, không phải chủ đề → bỏ gợi ý "money".
    const roasTopic = CHART_CUES.some((c, i) => hitCue[i] && (c.group === "roas" || c.group === "threshold"));
    CHART_CUES.forEach((cue, i) => {
      if (!hitCue[i] || (roasTopic && cue.group === "money")) return;
      cue.charts.forEach((t) => cued.add(t));
      if (talksChannel) cue.channelOnly?.forEach((t) => cued.add(t));
    });
    if (talksChannel) cued.add("*_by_channel"); // tên kênh đứng riêng ("facebook", "kênh google") cũng là gợi ý kênh
    else cued.delete("*_by_channel");
    if (periodCount(sentence) >= PERIODS_FOR_TREND) TREND_CUE.forEach((t) => cued.add(t));

    const scored = charts
      .map((c, order) => {
        // Biểu đồ theo kênh: chỉ khớp tên kênh trên phần câu đã bỏ tên campaign.
        const text = isChannel(c) ? rest : sentence;
        const points = mentioned(text, dataNames(c));
        const series = mentioned(text, seriesNames(c));
        const cue = [...cued].some((t) => targetMatches(t, c));
        const hit = points.length + series.length > 0;
        const rank = cue && hit ? 0 : cue ? 1 : hit ? 2 : -1;
        return { c, order, rank, points, series };
      })
      .filter((x) => x.rank >= 0)
      .sort((a, b) => a.rank - b.rank || a.order - b.order);
    // Luật 2: đã có biểu đồ khớp gợi ý → bỏ biểu đồ chỉ khớp tên điểm / series (chỉ vì có cùng campaign).
    const kept = scored.some((x) => x.rank < 2) ? scored.filter((x) => x.rank < 2) : scored;

    return kept.slice(0, MAX_LINKS).map(({ c, points, series }) => ({ chartId: c.id, points, ...(series.length ? { series } : {}) }));
  });
}

/* ───────────── theo vế đang đọc ───────────── */

/**
 * Từ trong vế → series (tên series chứa `match`, không phân biệt hoa thường). Thêm: thêm 1 dòng.
 * Vế có gợi ý nhóm "roas" thì bỏ gợi ý nhóm "money" ("đối soát với Net Sales" nói về Reconciled ROAS, không phải doanh thu).
 */
export const SERIES_CUES: readonly { words: readonly string[]; match: string; group: "roas" | "money" }[] = [
  { words: ["nền tảng báo", "Reported"], match: "Reported", group: "roas" },
  { words: ["đối soát", "Reconciled"], match: "Reconciled", group: "roas" },
  { words: ["chi phí", "chi tiêu", "spend"], match: "Chi phí", group: "money" },
  { words: ["doanh thu", "Net Sales"], match: "Doanh thu", group: "money" },
];
const SERIES_CUE_RES = SERIES_CUES.map((c) => phraseRe(c.words));
const REFERENCE_CUE = phraseRe(["trung vị", "ngưỡng"]);

/** Số trong vế hiển thị (kiểu Việt "6,5", "500.000"; kiểu máy "4.50"), bỏ ngày tháng; kèm số chữ số thập phân. */
function numbersIn(text: string): { value: number; decimals: number }[] {
  const clean = text.replace(PERIOD_RE, " ");
  const out: { value: number; decimals: number }[] = [];
  for (const [m] of clean.matchAll(/(?<![\p{L}\p{N}_])\d{1,3}(?:\.\d{3})+(?:,\d+)?|(?<![\p{L}\p{N}_])\d+(?:[.,]\d+)?/gu)) {
    const thousands = /^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(m);
    const n = thousands ? m.replace(/\./g, "").replace(",", ".") : m.replace(",", ".");
    const frac = n.split(".")[1] ?? "";
    out.push({ value: Number(n), decimals: frac.length });
  }
  return out;
}

/** Giá trị trong dữ liệu khớp số đọc trong vế: làm tròn tới số chữ số thập phân đã viết; số nguyên chỉ khớp giá trị nguyên. */
const sameNumber = (v: number, n: { value: number; decimals: number }) =>
  n.decimals === 0 ? v === n.value : Math.abs(Number(v.toFixed(n.decimals)) - n.value) < 1e-9;

/**
 * Link của câu → link của vế đang đọc (`clause` = vế hiển thị; `before` = phần câu đứng trước vế đó). Hàm thuần.
 * Với mỗi biểu đồ của câu:
 * - điểm: tên điểm trong vế; không có thì các điểm đã nhắc từ đầu câu tới vế này (chưa nhắc gì → cả biểu đồ);
 * - series: theo SERIES_CUES / tên series trong vế; không có thì giữ series của câu;
 * - số trong vế bằng giá trị một ô (điểm × series, trong các điểm / series đã chọn nếu có) → `cells` (giữ mọi ô khớp);
 * - "trung vị" / "ngưỡng" hoặc số bằng giá trị đường tham chiếu → `reference`.
 * Vế không thêm được gì → giữ link như câu (trừ điểm chưa nhắc tới, xem trên).
 */
export function refineLinks(sentenceLinks: readonly SentenceLink[], clause: string, charts: readonly DashChart[], before = ""): SentenceLink[] {
  const nums = numbersIn(clause);
  const roasCue = SERIES_CUES.some((c, i) => c.group === "roas" && SERIES_CUE_RES[i].test(clause));
  const cueMatches = SERIES_CUES.filter((c, i) => SERIES_CUE_RES[i].test(clause) && !(roasCue && c.group === "money")).map((c) => c.match.toLowerCase());
  return sentenceLinks.map((link) => {
    const chart = charts.find((c) => c.id === link.chartId);
    if (!chart) return link;
    const names = dataNames(chart);
    const inClause = mentioned(clause, names);
    const points = inClause.length ? inClause : mentioned(`${before} ${clause}`, names).filter((n) => link.points.includes(n) || inClause.includes(n));
    const all = seriesNames(chart);
    const bySeriesCue = all.filter((n) => cueMatches.some((m) => n.toLowerCase().includes(m)));
    const named = mentioned(clause, all);
    const series = bySeriesCue.length || named.length ? [...new Set([...bySeriesCue, ...named])] : (link.series ?? []);

    // Ô khớp số trong vế.
    const cells: { point: string; series: string }[] = [];
    if (nums.length && chart.kind !== "donut") {
      const pts = points.length ? points : names;
      const ser = chart.series.filter((x) => !series.length || series.includes(x.name));
      for (const d of chart.data) {
        if (!pts.includes(d.name)) continue;
        for (const sr of ser) {
          const v = d[sr.key];
          if (typeof v === "number" && nums.some((n) => sameNumber(v, n))) cells.push({ point: d.name, series: sr.name });
        }
      }
    }
    const ref = "reference" in chart ? chart.reference : undefined;
    const reference = !!ref && (REFERENCE_CUE.test(clause) || nums.some((n) => sameNumber(ref.value, n)));

    const out: SentenceLink = { chartId: link.chartId, points: cells.length ? [...new Set(cells.map((c) => c.point))] : points };
    const outSeries = cells.length ? [...new Set(cells.map((c) => c.series))] : series;
    if (outSeries.length) out.series = outSeries;
    if (cells.length) out.cells = cells;
    if (reference) out.reference = true;
    return out;
  });
}
