/**
 * Số lớn ở card Overview (t9) phải là câu trả lời của chính câu hỏi, và nói rõ số của ai, chỉ số nào, tháng nào.
 * Mở card ra, hình kể chuyện phải khớp với số lớn đó và đọc được bằng lời thường.
 * Chạy bằng `npm run test:charts`.
 */
import assert from "node:assert/strict";
import test from "node:test";
import type { DemoUser, EvidenceRow, MetricTable, PublishedReport } from "../lib/contract";
import { buildDashboard } from "../lib/dashboard-rules";
import { format } from "../lib/dash-format";
import { reportAnswer, restCards } from "../lib/report-answer";

const disk = new Map<string, string>();
Object.assign(globalThis, { window: {}, localStorage: { getItem: (k: string) => disk.get(k) ?? null, setItem: (k: string, v: string) => void disk.set(k, v) } });
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { engine } = require("../lib/mock/engine") as typeof import("../lib/mock/engine"); // sau khi có localStorage

const mgr: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };
function ask(question: string): PublishedReport {
  const id = engine.createTicket(mgr, { question }).ticket.ticket_id;
  engine.devPublish(id);
  return engine.getTicket(mgr, id).published_report!;
}
const plain = (t: string) => t.replace(/\u00a0/g, " ");
/** Hình kể chuyện bên trong card, đọc từ trên xuống: tiêu đề; mỗi dòng = nhãn (ghi chú): số ở từng thanh. */
function told(r: Parameters<typeof reportAnswer>[0]): string[] {
  const { title, unit, suffix = "", signed, rows } = reportAnswer(r)!.story!;
  const say = (x: (typeof rows)[number]) => x.bars.map((b) => format(b.value, unit, signed) + suffix + (b.note ? ` ${b.note}` : "")).join(" / ");
  return [title, ...rows.map((x) => `${x.label}${x.note ? ` (${x.note})` : ""}: ${say(x)}`)].map(plain);
}
/** Thứ Manager đọc trên mặt card: tên (ghi chú) | từng số kèm nhãn | dải số là của ai: nhãn các ô. */
function face(r: PublishedReport): string[] {
  const h = reportAnswer(r)!;
  return [
    h.name + (h.note ? ` (${plain(h.note)})` : ""),
    h.figures.map((f) => `${f.value} ${plain(f.label)}`).join(" → "),
    `${h.rest ?? ""}: ${restCards(buildDashboard(r).cards, h).map((c) => c.label).join(", ")}`,
  ];
}

test("mỗi loại câu hỏi có câu trả lời riêng, số nào cũng nói rõ là số gì", () => {
  const cases: [string, string[]][] = [
    ["Tháng 9, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?",
      ["FB Prospecting", "6 Reported ROAS → 1.2 Reconciled ROAS", "Cả 3 campaign: Chi phí quảng cáo, Doanh thu đối soát, Reported ROAS, Reconciled ROAS"]],
    ["Tổng chi phí quảng cáo tháng 10/2026",
      ["Chi phí quảng cáo", "1000000000 Tổng 4 campaign", ": Cao nhất trong bảng, Thấp nhất trong bảng"]],
    ["Xu hướng chi phí quảng cáo từ tháng 8 đến tháng 11",
      ["Chi phí quảng cáo (4 campaign)", "630000000 Tháng 8/2026 → 880000000 Tháng 11/2026 · +40%", ": Thay đổi so với kỳ trước, Kỳ cao nhất"]],
    ["Top 3 chiến dịch Reconciled ROAS tháng 9",
      ["FB Q4 Retarget", "4 Reconciled ROAS, cao nhất trong 3 campaign", ": Thấp nhất trong bảng"]],
    ["ROAS tháng 10 so với tháng 9 theo campaign",
      ["FB Prospecting (Reconciled ROAS đổi nhiều nhất)", "1.2 Tháng 9/2026 → 0 Tháng 10/2026", "Cả 4 campaign: Chi phí quảng cáo, Doanh thu đối soát, Reported ROAS, Reconciled ROAS"]],
  ];
  for (const [question, want] of cases) assert.deepEqual(face(ask(question)), want, question);
});

test("không campaign nào bị cờ → nói thẳng là không có, số lớn là số chung của cả báo cáo", () => {
  const r = ask("Tháng 8, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?");
  const h = reportAnswer(r)!;
  assert.equal(h.name, "Không campaign nào cần chú ý");
  // 2,83 tỷ / 630 tr và 2,341 tỷ / 630 tr: tổng chia tổng, không phải trung bình các ROAS.
  assert.deepEqual(h.figures.map((f) => [f.label, f.value.toFixed(3)]), [["Reported ROAS chung", "4.492"], ["Reconciled ROAS chung", "3.716"]]);
  assert.equal(h.rest, "Cả 2 campaign");
});

test("ô màu cạnh số: chuỗi đó có thật trên biểu đồ đang hiện", () => {
  for (const question of ["Tháng 9, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", "ROAS tháng 10 so với tháng 9 theo campaign"]) {
    const r = ask(question);
    const drawn = buildDashboard(r).charts.flatMap((c) => ("series" in c ? c.series.map((x) => x.key) : []));
    for (const f of reportAnswer(r)!.figures) assert.ok(drawn.includes(f.series!), `${question}: ${f.series}`);
  }
});

const row = (campaign_name: string, reported_roas: number, reconciled_roas: number, flagged: boolean) =>
  ({ campaign_id: campaign_name, campaign_name, channel: "facebook", period: "2026-09", ad_spend: 100, attributed_revenue: reported_roas * 100, reconciled_revenue: reconciled_roas * 100, reported_roas, reconciled_roas, flagged }) as EvidenceRow;
const table = (metric: MetricTable["metric"], values: [string, string | null][]): MetricTable => ({
  metric, period: "2026-09", unit: metric.endsWith("_roas") ? "ratio" : "VND",
  rows: values.map(([campaign_id, value]) => ({ campaign_id, campaign_name: `Tên ${campaign_id}`, channel: null, value })),
});

test("nhiều campaign bị cờ → lấy campaign lệch nhiều nhất, báo còn mấy campaign nữa", () => {
  const h = reportAnswer({ rows: [row("A", 5, 3, true), row("B", 6, 1, true), row("C", 9, 1, false)] })!;
  assert.deepEqual([h.name, h.note], ["B", "và 1 campaign nữa"]);
});

test("bảng 1 chỉ số: xếp thấp lên thì nói thấp nhất; ROAS không cộng thành tổng; 1 dòng thì nói tên campaign", () => {
  const say = (t: MetricTable) => { const h = reportAnswer({ rows: [], metric_table: t })!; return `${h.name}: ${h.figures[0].value} ${h.figures[0].label}`; };
  assert.equal(say(table("ad_spend", [["b", "10"], ["a", "20"], ["c", "30"]])), "Tên b: 10 Chi phí quảng cáo, thấp nhất trong 3 campaign");
  assert.equal(say(table("reconciled_roas", [["a", "1.5"], ["b", "4.0"], ["c", null]])), "Tên b: 4 Reconciled ROAS, cao nhất trong 2 campaign");
  assert.equal(say(table("ad_spend", [["a", "10"]])), "Tên a: 10 Chi phí quảng cáo");
});

test("hỏi ROAS 1 con số: số to là số chung trong lời, không phải campaign cao nhất (Khuê 2026-12-24: 3,11 / 4,67)", () => {
  const t = { ...table("reconciled_roas", [["a", "1.50"], ["b", "4.67"], ["c", "2.60"], ["d", null]]), total: "3.11" };
  const h = reportAnswer({ rows: [], metric_table: t })!;
  assert.deepEqual([h.name, h.figures], ["Reconciled ROAS", [{ value: 3.11, label: "Chung 4 campaign" }]]);
  const strip = restCards(buildDashboard({ rows: [], metric_table: t }).cards, h);
  assert.deepEqual(strip.map((x) => [x.label, x.value, x.note]), [["Cao nhất trong bảng", 4.67, "Tên b"], ["Thấp nhất trong bảng", 1.5, "Tên a"]]);
  assert.deepEqual(told({ rows: [], metric_table: t }), ["Cứ chi 1 đồng thì thu về", "Chi ra: 1,0 đồng", "Chung 4 campaign: 3,11 đồng", "Tên b: 4,67 đồng", "Tên c: 2,6 đồng", "Tên a: 1,5 đồng"]);
  // 1 campaign: tên campaign vẫn là câu trả lời; báo cáo cũ chưa lưu số chung: như trước.
  assert.equal(reportAnswer({ rows: [], metric_table: { ...table("reconciled_roas", [["a", "2.60"]]), total: "2.60" } })!.name, "Tên a");
  assert.equal(reportAnswer({ rows: [], metric_table: { ...t, total: null } })!.name, "Tên b");
});

test("không có số để nói → null (mặt card quay về lưới số)", () => {
  const same = { campaign_id: "A", metric: "reconciled_roas", base_period: "2026-08", target_period: "2026-09", base_value: 3, target_value: 3, diff: 0 };
  assert.equal(reportAnswer({ rows: [] }), null);
  assert.equal(reportAnswer({ rows: [row("A", 5, 3, false)], comparisons: [same, { ...same, base_value: null, diff: null }] }), null);
  assert.equal(reportAnswer({ rows: [], metric_table: table("ad_spend", [["a", null]]) }), null);
  assert.equal(reportAnswer({ rows: [], trend_table: { metric: "ad_spend", unit: "VND", periods: ["2026-08", "2026-09"], rows: [], totals: [null, "5"] } }), null);
});

test("mở card: mỗi loại câu hỏi có 1 câu chuyện bằng tiền, khớp với số lớn", () => {
  const cases: [string, string[]][] = [
    ["Tháng 9, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?",
      ["Nền tảng báo dư 288 tr", "Chi phí quảng cáo: 60 tr", "Doanh thu nền tảng báo (6,0 lần tiền chi): 360 tr", "Doanh thu đối soát (1,2 lần tiền chi): 72 tr"]],
    ["Tháng 8, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", // không ai bị cờ → không giật tít "báo dư"
      ["Chi 630 tr, thu về 2,34 tỷ", "Chi phí quảng cáo: 630 tr", "Doanh thu nền tảng báo (4,49 lần tiền chi): 2,83 tỷ", "Doanh thu đối soát (3,72 lần tiền chi): 2,34 tỷ"]],
    ["ROAS tháng 10 so với tháng 9 theo campaign",
      ["Chi thêm 140 tr, doanh thu giảm 72 tr", "Chi phí quảng cáo: 60 tr tháng 9/2026 / 200 tr tháng 10/2026", "Doanh thu đối soát: 72 tr tháng 9/2026 / 0 ₫ tháng 10/2026"]],
    ["Xu hướng chi phí quảng cáo từ tháng 8 đến tháng 10",
      ["Tăng 370 tr, nhiều nhất từ FB Prospecting", "FB Prospecting (mới chạy): +200 tr", "TikTok Awareness (mới chạy): +100 tr", "FB Q4 Retarget: +50 tr", "Google Search Brand: +20 tr"]],
    ["Tổng chi phí quảng cáo tháng 10/2026",
      ["Google Search Brand chiếm 40%", "Google Search Brand: 400 tr 40%", "FB Q4 Retarget: 300 tr 30%", "FB Prospecting: 200 tr 20%", "TikTok Awareness: 100 tr 10%"]],
    ["Top 3 chiến dịch Reconciled ROAS tháng 9",
      ["Cứ chi 1 đồng thì thu về", "Chi ra: 1,0 đồng", "FB Q4 Retarget: 4,0 đồng", "Google Search Brand: 3,3 đồng", "FB Prospecting: 1,2 đồng"]],
  ];
  for (const [question, want] of cases) assert.deepEqual(told(ask(question)), want, question);
});

test("xu hướng giảm: tiêu đề nói campaign kéo xuống, campaign đi ngược vẫn hiện; đã dừng thì ghi rõ", () => {
  const trend = (rows: [string, string | null, string | null][], totals: string[]) =>
    ({ rows: [], trend_table: { metric: "ad_spend", unit: "VND", periods: ["2026-08", "2026-09"], totals, rows: rows.map(([n, ...values]) => ({ campaign_id: n, campaign_name: n, values })) } }) as Parameters<typeof reportAnswer>[0];
  const r = trend([["A", "50000000", null], ["B", "10000000", "40000000"], ["C", "90000000", "50000000"], ["D", "5000000", "5000000"]], ["155000000", "95000000"]);
  assert.deepEqual(told(r), ["Giảm 60 tr, nhiều nhất từ A", "A (đã dừng): −50 tr", "C: −40 tr", "B: +30 tr"]);
  assert.deepEqual(reportAnswer(r)!.story!.rows.map((x) => x.tone), ["down", "down", "plain"]);
  // Không đổi, hoặc chỉ có 1 campaign (= chính số lớn) → không bày hình thừa.
  assert.equal(reportAnswer(trend([["A", "5", "5"], ["B", "1", "1"]], ["6", "6"]))!.story, null);
  assert.equal(reportAnswer(trend([["A", "5", "9"]], ["5", "9"]))!.story, null);
});

test("bảng tiền: đông campaign thì gộp phần còn lại mà tổng vẫn đủ; xếp hạng nói hơn / kém campaign kế bao nhiêu", () => {
  const money = (values: number[]) => ({ rows: [], metric_table: table("ad_spend", values.map((v, i) => [String.fromCharCode(97 + i), String(v * 1e6)])) });
  const many = money([10, 20, 30, 40, 50, 25, 25]);
  assert.deepEqual(told(many), ["Tên e chiếm 25%", "Tên e: 50 tr 25%", "Tên d: 40 tr 20%", "Tên c: 30 tr 15%", "Tên f: 25 tr 13%", "3 campaign khác: 55 tr 28%"]);
  assert.equal(reportAnswer(many)!.story!.rows.reduce((n, x) => n + x.bars[0].value, 0), reportAnswer(many)!.figures[0].value);
  const ranked = (values: [string, string][]) => told({ rows: [], metric_table: table("ad_spend", values) })[0];
  assert.equal(ranked([["b", "30000000"], ["a", "20000000"]]), "Hơn Tên a 10 tr");
  assert.equal(ranked([["b", "10000000"], ["a", "25000000"]]), "Kém Tên a 15 tr");
  assert.equal(ranked([["b", "5000000"], ["a", "5000000"]]), "Ngang với Tên a");
  assert.equal(reportAnswer({ rows: [], metric_table: table("ad_spend", [["a", "10"]]) })!.story, null); // 1 số thì không có gì để so
});

test("Manager tự trừ / cộng một số tiền: số to là kết quả, kể đủ 3 số và ghi số nào của Manager", () => {
  const t = (rows: [string, string][], total: string, adjustment: object) => ({ rows: [], metric_table: { ...table("ad_spend", rows), total, adjustment } }) as Parameters<typeof reportAnswer>[0];
  const minus = t([["a", "600000000"], ["b", "400000000"]], "1000000000", { op: "subtract", amount: "20000000", note: "dự phòng", result: "980000000" });
  assert.deepEqual(reportAnswer(minus)!.figures, [{ value: 980000000, label: "1\u00a0tỷ từ dữ liệu − 20\u00a0tr Manager đưa vào" }]);
  assert.deepEqual(told(minus), ["1 tỷ trừ 20 tr còn 980 tr", "Từ dữ liệu (2 campaign): 1 tỷ", "Manager đưa vào (dự phòng): −20 tr", "Kết quả: 980 tr"]);
  const plus = t([["a", "60000000"]], "60000000", { op: "add", amount: "5000000", result: "65000000" }); // 1 campaign: vẫn là kết quả, không phải số của campaign
  assert.deepEqual(told(plus), ["60 tr cộng 5 tr thành 65 tr", "Từ dữ liệu (1 campaign): 60 tr", "Manager đưa vào: 5 tr", "Kết quả: 65 tr"]);
});

test("ticket hỏi đúng 1 campaign, không bị cờ → nói tên campaign đó", () => {
  const h = reportAnswer({ rows: [row("A", 5, 4, false)] })!;
  assert.deepEqual([h.name, h.rest, h.figures.map((f) => f.label)], ["A", undefined, ["Reported ROAS", "Reconciled ROAS"]]);
});

/** Hỏi "từng kênh": backend trả 1 dòng = 1 kênh (metric_evidence.py), chữ trên card phải nói kênh, không nói campaign. */
const byChannel = (metric: MetricTable["metric"], unit: MetricTable["unit"], total: string, values: Record<string, string | null>) =>
  ({
    rows: [], comparisons: null,
    metric_table: { metric, period: "2026-10", unit, total, group: "channel", rows: Object.entries(values).map(([name, value]) => ({ campaign_id: name.toLowerCase(), campaign_name: name, channel: name.toLowerCase(), value })) },
  }) as unknown as PublishedReport;

test("từng kênh: tổng + mỗi kênh chiếm bao nhiêu, 1 biểu đồ, đếm bằng kênh", () => {
  const r = byChannel("ad_spend", "VND", "880000000", { Email: "0", Facebook: "400000000", Google: "400000000", TikTok: "80000000" });
  assert.deepEqual(face(r), ["Chi phí quảng cáo", "880000000 Tổng 4 kênh", ": Cao nhất trong bảng, Thấp nhất trong bảng"]);
  assert.equal(told(r)[0], "Facebook chiếm 45%");
  const { charts } = buildDashboard(r);
  assert.deepEqual(charts.map((c) => [c.id, c.title, c.data.length]), [["ad_spend_by_channel:hbar", "Chi phí quảng cáo theo kênh — 2026-10", 4]]);
  assert.equal(buildDashboard(r, "ad_spend_by_channel:donut").charts[0].data.length, 3); // kênh 0 đồng không có miếng nào
});

test("ROAS từng kênh: số to là ROAS chung, bên trong là từng kênh; không có donut", () => {
  const r = byChannel("reconciled_roas", "ratio", "2.50", { Email: null, Facebook: "2.10", Google: "3.40" });
  assert.deepEqual(face(r), ["Reconciled ROAS", "2.5 Chung 3 kênh", ": Cao nhất trong bảng, Thấp nhất trong bảng"]);
  assert.deepEqual(buildDashboard(r, "reconciled_roas_by_channel:donut").charts.map((c) => c.id), ["reconciled_roas_by_channel:hbar"]);
});

test("kênh nào nhất: số to là kênh đứng đầu, dù thứ tự xếp hạng trùng thứ tự chữ cái", () => {
  const r = byChannel("ad_spend", "VND", "", { Facebook: "400000000", Google: "400000000", TikTok: "200000000" });
  r.metric_table!.total = null; // xếp hạng: backend không kèm số chung
  assert.equal(face(r)[0], "Facebook");
  assert.equal(face(r)[1], "400000000 Chi phí quảng cáo, cao nhất trong 3 kênh, ngang với Google");
  assert.equal(told(r)[0], "Ngang với Google");
});

test("xu hướng / so sánh từng kênh: chữ nói kênh", () => {
  const rows = [["facebook", "Facebook", "300", "400"], ["google", "Google", "400", "350"]].map(([campaign_id, campaign_name, a, b]) => ({ campaign_id, campaign_name, channel: campaign_id, values: [a, b] }));
  const r = { rows: [], comparisons: null, trend_table: { metric: "ad_spend", unit: "VND", periods: ["2026-09", "2026-10"], totals: ["700", "750"], group: "channel", rows } } as unknown as PublishedReport;
  assert.equal(face(r)[0], "Chi phí quảng cáo (2 kênh)");
  assert.equal(buildDashboard(r).charts[0].title, "Chi phí quảng cáo theo kênh — 2026-09 và 2026-10");
});
