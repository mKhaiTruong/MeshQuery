/**
 * Mock phải trả đúng THÁNG trong câu hỏi. Trước 2026-12-23 mọi câu đều ra số tháng 10: ticket "Tháng 9, campaign nào…"
 * mở ra báo cáo "Tháng 10/2026". Chạy bằng `npm run test:charts`.
 */
import assert from "node:assert/strict";
import test from "node:test";
import type { DemoUser, DraftReport, TicketView } from "../lib/contract";
import { monthsIn, periodsOf, runPlan } from "../lib/mock/run-plan";
import { SCENARIO_IDS, buildDraft, buildPlan, sc } from "../lib/mock/scenarios";

const KEY = "meshquery_mock_store_v1";
const mgr: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };
const ana: DemoUser = { id: "ana_all", role: "analyst", label: "", domains: ["marketing", "sales"] };

/** Trình duyệt của người đã mở app từ trước: store cũ (không có `version`), mọi báo cáo đều là số tháng 10. */
const october = buildDraft("uc03-happy");
const oldTicket = (ticket_id: string, question: string, summary: string) => ({
  ticket: { ticket_id, created_by: "mgr_01", question, status: "published", priority: "normal", assigned_analyst: null, feedback: null, created_at: "2026-11-20T09:00:00Z", updated_at: "2026-11-20T10:00:00Z" },
  scenario: "uc03-happy",
  plan: { ...buildPlan("uc03-happy"), status: "approved" },
  draft: october,
  published: { report_id: "rp_uc03", summary_text: summary, rows: october.evidence.rows, thresholds: october.evidence.thresholds, sources: [], approved_by: "ana_all", published_at: "2026-11-20T10:00:00Z" },
  error: null,
});
const disk = new Map([[KEY, JSON.stringify({ audit: [], tickets: [
  oldTicket("seed-0001", "Tháng 9, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", october.summary_text!),
  oldTicket("mine-10", "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", "Lời Analyst đã sửa tay"),
  oldTicket("mine-7", "Tháng 7, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", october.summary_text!),
] })]]);
const localStorage = { getItem: (k: string) => disk.get(k) ?? null, setItem: (k: string, v: string) => void disk.set(k, v) };
Object.assign(globalThis, { window: {}, localStorage });
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { engine, setReuse } = require("../lib/mock/engine") as typeof import("../lib/mock/engine"); // sau khi có localStorage
setReuse(false); // test này hỏi đi hỏi lại 1 câu; phần dùng lại câu đã duyệt ở report-scope.test.ts

const sorted = (rows: readonly unknown[]) => rows.map((r) => JSON.stringify(r)).sort();

test("tháng 10: báo cáo tính từ bảng số khớp mọi fixture trong scenarios/", () => {
  for (const id of SCENARIO_IDS.filter((s) => sc(s).execution?.outcome === "ok")) {
    const fixture = buildDraft(id);
    const got = runPlan(buildPlan(id), fixture);
    assert.equal(got.summary_text, fixture.summary_text, `${id}: lời`);
    const periods = new Set(fixture.evidence.rows.map((r) => r.period));
    assert.deepEqual(got.evidence.rows.filter((r) => periods.has(r.period)), fixture.evidence.rows, `${id}: rows`);
    for (const [period, t] of Object.entries(fixture.evidence.thresholds ?? {})) assert.deepEqual(got.evidence.thresholds?.[period], t, `${id}: ngưỡng`);
    for (const k of ["comparisons", "metric_table", "trend_table"] as const) assert.deepEqual(got.evidence[k], fixture.evidence[k], `${id}: ${k}`);
    for (const want of fixture.evidence.domain_results) {
      const have = got.evidence.domain_results.find((r) => r.query_id === want.query_id);
      assert.deepEqual([have?.columns, sorted(have?.rows ?? [])], [want.columns, sorted(want.rows)], `${id}: ${want.query_id}`);
    }
  }
});

test("đọc tháng trong câu", () => {
  const cases: [string, string[]][] = [
    ["Tháng 9, campaign nào ROAS cao?", ["2026-09"]],
    ["ROAS T9", ["2026-09"]],
    ["ROAS tháng 09/2026 và 2026-10", ["2026-09", "2026-10"]],
    ["ROAS tháng 10 so với tháng 9", ["2026-10", "2026-09"]],
    ["ROAS tháng 8 và 9", ["2026-08", "2026-09"]],
    ["ROAS tháng 9 năm 2025", ["2025-09"]],
    ["Đổi kỳ sang 2026-09", ["2026-09"]],
    ["ROAS quý 3/2026", ["2026-07", "2026-08", "2026-09"]],
    ["ROAS năm 2025", ["2025-01", "2025-12"]],
    ["Tháng 10 và 3 chiến dịch cao nhất", ["2026-10"]],
    ["Xu hướng chi phí 3 tháng gần nhất", []],
    ["chỉ tính đơn từ 500k trở lên", []],
  ];
  for (const [text, want] of cases) assert.deepEqual(monthsIn(text), want, text);
});

/** Hỏi → Analyst duyệt cả 2 cổng → báo cáo Manager đọc. */
function ask(question: string): { view: TicketView; plan: ReturnType<typeof engine.getPlan> } {
  const id = engine.createTicket(mgr, { question }).ticket.ticket_id;
  engine.devPublish(id);
  return { view: engine.getTicket(mgr, id), plan: engine.getPlan(ana, id) };
}

test("hỏi tháng nào: plan, SQL, số và lời đều là tháng đó", () => {
  for (const month of [8, 9, 10, 11]) {
    const period = `2026-${String(month).padStart(2, "0")}`;
    const next = `2026-${String(month + 1).padStart(2, "0")}-01`;
    for (const question of [
      `Tháng ${month}, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?`,
      `ROAS tháng ${month}/2026 theo campaign, chỉ tính đơn từ 500k trở lên`,
      `Tổng chi phí quảng cáo tháng ${month}/2026`,
      `Top 3 chiến dịch Reconciled ROAS tháng ${month}`,
      `Lọc chiến dịch có chi phí quảng cáo từ 250 triệu trở lên tháng ${month}/2026`,
    ]) {
      const { view, plan } = ask(question);
      const report = view.published_report!;
      assert.deepEqual(periodsOf(plan), [period], question);
      assert.deepEqual([plan.params.period_start, plan.params.period_end], [`${period}-01`, next], question);
      for (const q of plan.queries) assert.ok(q.sql.includes(`'${period}-01'`) && q.sql.includes(`'${next}'`), `${question}: SQL ${q.query_id}`);
      assert.ok(plan.summary.includes(`tháng ${month}/2026`), `${question}: ${plan.summary}`);
      const shown = report.metric_table ? [report.metric_table.period] : [...new Set(report.rows.map((r) => r.period))];
      assert.deepEqual(shown, [period], question);
      assert.ok(report.summary_text.includes(report.metric_table ? `kỳ ${period}` : `Tháng ${month}/2026`), `${question}: ${report.summary_text}`);
    }
  }
});

test("tháng 9 có câu trả lời riêng, khác tháng 10", () => {
  const { published_report: r } = ask("Tháng 9, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?").view;
  assert.deepEqual(r!.rows.filter((x) => x.flagged).map((x) => x.campaign_name), ["FB Prospecting"]);
  assert.equal(r!.rows.reduce((s, x) => s + x.ad_spend, 0), 730_000_000);
  assert.ok(!r!.business_insights, "nhận định mẫu là số tháng 10, không gắn vào tháng 9");
  assert.match(ask("Tháng 8, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?").view.published_report!.summary_text, /^Tháng 8\/2026 không có campaign nào/);
});

test("so sánh và xu hướng theo đúng các tháng nêu trong câu", () => {
  const pairs: [string, string[]][] = [
    ["ROAS tháng 9 so với tháng 8 theo campaign", ["2026-09", "2026-08"]],
    ["ROAS tháng 9 so với tháng trước", ["2026-09", "2026-08"]],
    ["So sánh Reconciled ROAS tháng 9 và tháng 11", ["2026-11", "2026-09"]],
    ["Chi phí quảng cáo tháng 11 so với tháng 10", ["2026-11", "2026-10"]],
  ];
  for (const [question, want] of pairs) {
    const { plan, view } = ask(question);
    assert.deepEqual(periodsOf(plan), want, question);
    assert.deepEqual([plan.params.period_start, plan.params.compare_start], want.map((p) => `${p}-01`), question);
    // Như backend: báo cáo so sánh giữ dòng của cả 2 kỳ (biểu đồ "vì sao đổi" cần).
    if (view.published_report!.comparisons) assert.deepEqual([...new Set(view.published_report!.rows.map((r) => r.period))], [...want].sort(), question);
  }
  const trend = ask("Xu hướng chi phí quảng cáo từ tháng 8 đến tháng 11").view.published_report!.trend_table!;
  assert.deepEqual([trend.periods, trend.totals], [["2026-08", "2026-09", "2026-10", "2026-11"], ["630000000", "730000000", "1000000000", "880000000"]]);
});

test("tháng không có dữ liệu → hỏi lại, trả lời xong ra đúng loại báo cáo", () => {
  for (const when of ["tháng 7", "tháng 12", "quý 3", "năm 2025"]) {
    const v = engine.createTicket(mgr, { question: `Tổng chi phí quảng cáo ${when}` });
    assert.equal(v.ticket.status, "needs_clarification", when);
    assert.match(v.error!.suggestions![0], /^Dữ liệu hiện có từ 08\/2026 đến 11\/2026/);
    engine.clarify(mgr, v.ticket.ticket_id, { choice: "Tháng 9/2026" });
    engine.devPublish(v.ticket.ticket_id);
    assert.equal(engine.getTicket(mgr, v.ticket.ticket_id).published_report?.metric_table?.period, "2026-09", when);
  }
  // Báo cáo 1 kỳ mà nêu 2 tháng → hỏi chọn tháng, không tự bỏ bớt.
  assert.deepEqual(engine.createTicket(mgr, { question: "Top 3 chiến dịch tháng 9 và tháng 10" }).error?.suggestions, ["Tháng 9/2026", "Tháng 10/2026"]);
});

test("đề xuất và góp ý đổi kỳ cũng theo tháng", () => {
  const p = engine.createTicket(mgr, { question: "ROAS thật tháng 9 ngoài Facebook" });
  assert.equal(p.error?.proposal?.interpretation, "Ý bạn là: ROAS đối soát tháng 9/2026, không tính Facebook?");
  engine.clarify(mgr, p.ticket.ticket_id, { confirm: true });
  assert.deepEqual(periodsOf(engine.getPlan(ana, p.ticket.ticket_id)), ["2026-09"]);

  const id = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" }).ticket.ticket_id;
  engine.planDecision(ana, id, { action: "revise", revision: 1, feedback: "Đổi kỳ sang 2026-09" });
  const moved = engine.getPlan(ana, id);
  assert.deepEqual([moved.revision, periodsOf(moved)], [2, ["2026-09"]]);
  assert.throws(() => engine.planDecision(ana, id, { action: "revise", revision: 2, feedback: "Đổi kỳ sang 2026-07" }), /làm rõ/);
  assert.deepEqual(engine.getPlan(ana, id), moved, "góp ý ngoài vùng dữ liệu không đổi plan");
  // Góp ý không nêu tháng → giữ tháng đã đổi.
  engine.planDecision(ana, id, { action: "revise", revision: 2, feedback: "Chỉ lấy kênh TikTok" });
  assert.deepEqual(periodsOf(engine.getPlan(ana, id)), ["2026-09"]);
});

test("store cũ trong trình duyệt được tính lại khi mock đổi, ticket không liên quan giữ nguyên", () => {
  const get = (id: string) => engine.getTicket(mgr, id);
  const september = get("seed-0001");
  assert.equal(september.ticket.status, "published");
  assert.match(september.published_report!.summary_text, /^Tháng 9\/2026 có 1 campaign/);
  assert.equal(september.published_report!.published_at, "2026-11-20T10:00:00Z");
  assert.equal(get("mine-10").published_report!.summary_text, "Lời Analyst đã sửa tay");
  assert.equal(get("mine-7").ticket.status, "needs_clarification");
  assert.throws(() => get("seed-0002"), /Không tìm thấy/, "seed đã xoá không mọc lại");
  const saved = JSON.parse(disk.get(KEY)!) as { version?: string; tickets: { draft: DraftReport }[] };
  assert.ok(saved.version, "store ghi lại kèm mã phiên bản, lần sau không tính lại");
});
