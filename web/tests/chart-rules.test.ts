import assert from "node:assert/strict";
import { test } from "node:test";
import fixtures from "../../tests/fixtures/chart-rules.json";
import { nextReadingLayout, readingScrollDelta } from "../hooks/useReportReadingLayout";
import { allowedCharts, buildDashboard } from "../lib/dashboard-rules";
import { decimalNumber } from "../lib/metric";
import { sayName, sayPeriods, scopeText } from "../lib/period-text";
import { reportQuickTake } from "../lib/report-quick-take";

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
  assert.deepEqual(["2026-09", "Sale 2026-09"].map(sayName), ["tháng\u00a09/2026", "Sale 2026-09"]);
});

test("quick take of a two-period comparison talks about the target period, not the bigger gap of the base period", () => {
  const row = { campaign_id: "c1", channel: "facebook", ad_spend: 100, currency: "VND", flagged: true, attributed_revenue: 0, reconciled_revenue: 0 };
  const rows = [
    { ...row, period: "2026-09", campaign_name: "Old", reported_roas: 6, reconciled_roas: 1 },
    { ...row, period: "2026-10", campaign_name: "New", reported_roas: 6.5, reconciled_roas: 2.6 },
  ];
  const comparisons = [{ campaign_id: "c1", metric: "reconciled_roas", base_period: "2026-09", target_period: "2026-10", base_value: 1, target_value: 2.6, diff: 1.6 }];
  assert.match(reportQuickTake({ rows, comparisons })!.before, /^New /);
  assert.match(reportQuickTake({ rows })!.before, /^New /);
});

test("old tickets, unsupported IDs, KPI and table keep the dashboard order", () => {
  const report = fixtures[0].report as Parameters<typeof buildDashboard>[0];
  const fallback = buildDashboard(report);
  for (const id of [null, "unsupported:line", "trend_latest:kpi", "detail:table"]) {
    assert.deepEqual(buildDashboard(report, id), fallback);
  }
});

test("report reading compacts spacing before hiding the quick take", () => {
  assert.equal(nextReadingLayout("normal", 680, 700, true), "normal");
  assert.equal(nextReadingLayout("normal", 740, 700, true), "compact");
  assert.equal(nextReadingLayout("compact", 690, 700, true), "compact");
  assert.equal(nextReadingLayout("compact", 740, 700, true), "footer-hidden");
  assert.equal(nextReadingLayout("compact", 740, 700, false), "compact");
  assert.equal(nextReadingLayout("footer-hidden", 600, 700, true), "footer-hidden");
});

test("report reading scrolls to keep focused content visible on a shorter screen", () => {
  const viewport = { top: 8, bottom: 500 };
  const lowerChart = { top: 300, bottom: 570 };
  const secondChart = { top: 590, bottom: 860 };
  assert.equal(readingScrollDelta(viewport, lowerChart, lowerChart, { top: 50, bottom: 80 }), 70);
  assert.equal(readingScrollDelta(viewport, lowerChart, lowerChart, { top: 100, bottom: 130 }), 70);
  assert.equal(readingScrollDelta(viewport, { top: 300, bottom: 860 }, secondChart), 360);
  const tallChart = { top: 30, bottom: 700 };
  assert.equal(readingScrollDelta(viewport, tallChart, tallChart), 22);
});
