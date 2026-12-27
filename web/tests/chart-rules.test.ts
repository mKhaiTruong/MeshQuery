import assert from "node:assert/strict";
import { test } from "node:test";
import fixtures from "../../tests/fixtures/chart-rules.json";
import { allowedCharts, buildDashboard } from "../lib/dashboard-rules";
import { decimalNumber } from "../lib/metric";
import { axisNames, sayName, sayPeriods, saySummary, scopeText } from "../lib/period-text";

for (const fixture of fixtures) {
  test(fixture.name, () => {
    const report = fixture.report as Parameters<typeof buildDashboard>[0];
    const allowed = allowedCharts(report);
    assert.deepEqual(allowed.map((chart) => chart.id), fixture.visual_ids);

    const dashboard = buildDashboard(report, fixture.selected_id);
    assert.equal(dashboard.charts[0]?.id ?? null, fixture.primary_id);
    assert.equal(dashboard.cards.length, fixture.cards);
    assert.ok(dashboard.charts.length <= 2, "tối đa 2 biểu đồ, kể cả khi backend chọn");
    if (fixture.default_ids) assert.deepEqual(buildDashboard(report).charts.map((chart) => chart.id), fixture.default_ids);

    if (fixture.campaign_lines) {
      const chart = allowed.find((candidate) => candidate.id === "trend_by_campaign:line");
      assert.ok(chart?.kind === "line");
      assert.deepEqual(chart.series.map((series) => series.name), fixture.campaign_lines);
      for (const series of chart.series) {
        const row = report.trend_table?.rows.find((candidate) => candidate.campaign_id === series.name);
        assert.ok(row);
        assert.deepEqual(chart.data.map((point) => point[series.key]), row.values.map(decimalNumber));
      }
    }
  });
}

const named = (name: string) => fixtures.find((f) => f.name === name)!.report as Parameters<typeof buildDashboard>[0];

test("comparison drivers: money moved per campaign, a campaign with one period is noted and not drawn as 0", () => {
  const { charts, scope } = buildDashboard(named("roas_comparison_explains_the_change_with_spend_and_revenue"));
  const drivers = charts[1];
  assert.ok(drivers.kind === "hbar" && drivers.diverging);
  assert.deepEqual(drivers.data, [
    { name: "Campaign 2", spend: 0, revenue: 100 },
    { name: "Campaign 1", spend: 200, revenue: 200 },
  ]);
  assert.equal(drivers.note, "Không gồm Campaign 3: chỉ chạy 1 trong 2 kỳ");
  assert.equal(scopeText(scope!), "Tháng 10/2026 so với tháng 9/2026 · 3 campaign");
});

test("the numbers say what they are about: metric, period, number of campaigns", () => {
  const rows = buildDashboard(named("roas_rows_show_two_charts_and_keep_channels_on_request"));
  assert.equal(rows.cards[0].label, "Chi phí quảng cáo");
  assert.equal(scopeText(rows.scope!), "Tháng 10/2026 · 3 campaign");
  assert.equal(scopeText(buildDashboard(named("whole_metric_table_adds_the_channel_share")).scope!), "Chi phí quảng cáo · tháng 10/2026");
  assert.equal(scopeText({ metric: "ad_spend", periods: ["2026-08", "2026-10"], campaigns: 4 }), "Chi phí quảng cáo · tháng 8 – 10/2026 · 4 campaign");
  assert.equal(scopeText({ periods: ["2026-12", "2027-02"] }), "Tháng 12/2026 – 2/2027");
  const said = (text: string) => sayPeriods(text).replace(/\u00a0/g, " ");
  assert.equal(said("ROAS theo campaign — 2026-09"), "ROAS theo campaign — tháng 9/2026");
  assert.equal(said("ROAS theo campaign — 2026-09 và 2026-10"), "ROAS theo campaign — tháng 9 và 10/2026");
  assert.equal(said("ROAS theo campaign — 2026-12 và 2027-01"), "ROAS theo campaign — tháng 12/2026 và 1/2027");
  assert.deepEqual(["2026-09", "Sale 2026-09", "2026-W41"].map(sayName), ["tháng\u00a09/2026", "Sale 2026-09", "tuần\u00a041/2026"]);
  // Lời báo cáo: chữ "kỳ" + mã kỳ → tháng / tuần / quý, năm và loại kỳ chỉ viết 1 lần.
  assert.equal(said("Chi phí quảng cáo kỳ 2026-W42 trên tập"), "Chi phí quảng cáo tuần 42/2026 trên tập");
  assert.equal(said("Chi phí các kỳ 2026-08 → 2026-09 → 2026-10:"), "Chi phí tháng 8 → 9 → 10/2026:");
  assert.equal(said("Chi phí các kỳ 2026-12 → 2027-01"), "Chi phí tháng 12/2026 → 1/2027");
  assert.equal(said("Chi phí các kỳ 2026-W37 đến 2026-W48:"), "Chi phí tuần 37/2026 đến tuần 48/2026:");
  assert.equal(said("kỳ W36–W38/2026"), "tuần 36–38/2026");
  assert.equal(said("kỳ W52/2026–W02/2027"), "tuần 52/2026–2/2027");
  assert.equal(said("kỳ 08–10/2026, kỳ 11/2026–01/2027, kỳ Q3/2026"), "tháng 8–10/2026, tháng 11/2026–1/2027, quý 3/2026");
  for (const same of ["ngày 2026-10-05", "từ 01/10–16/10/2026", "FB Q4 Retarget", "CAMP-2026-10"]) assert.equal(said(same), same);
  assert.equal(saySummary("Chi phí kỳ 2026-10. Tổng 1000000 VND").replace(/\u00a0/g, " "), "Chi phí tháng 10/2026. Tổng 1.000.000 VND");
});

test("nhãn trục thời gian không đè lên nhau", () => {
  const weeks = Array.from({ length: 12 }, (_, i) => `2026-W${37 + i}`), plain = (all: string[]) => all.map((x) => x.replace(/\u00a0/g, " "));
  assert.deepEqual(plain(axisNames(weeks.slice(0, 3), 200)), ["tuần 37/2026", "tuần 38/2026", "tuần 39/2026"]);
  assert.equal(plain(axisNames(weeks, 66)).at(-1), "tuần 48");
  assert.deepEqual(plain(axisNames(weeks, 30)).slice(0, 3), ["tuần 37", "38", "39"]);
  assert.deepEqual(axisNames(["FB Q4 Retarget", "Google Search Brand"], 20), ["FB Q4 Retarget", "Google Search Brand"]); // tên campaign giữ nguyên
});

test("old tickets, unsupported IDs, KPI and table keep the dashboard order", () => {
  const report = fixtures[0].report as Parameters<typeof buildDashboard>[0];
  const fallback = buildDashboard(report);
  for (const id of [null, "unsupported:line", "trend_latest:kpi", "detail:table"]) {
    assert.deepEqual(buildDashboard(report, id), fallback);
  }
});
