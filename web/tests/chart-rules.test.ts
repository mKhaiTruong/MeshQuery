import assert from "node:assert/strict";
import { test } from "node:test";
import fixtures from "../../tests/fixtures/chart-rules.json";
import { nextReadingLayout, readingScrollDelta } from "../hooks/useReportReadingLayout";
import { allowedCharts, buildDashboard } from "../lib/dashboard-rules";
import { decimalNumber } from "../lib/metric";

for (const fixture of fixtures) {
  test(fixture.name, () => {
    const report = fixture.report as Parameters<typeof buildDashboard>[0];
    const allowed = allowedCharts(report);
    assert.deepEqual(allowed.map((chart) => chart.id), fixture.visual_ids);

    const dashboard = buildDashboard(report, fixture.selected_id);
    assert.equal(dashboard.charts[0]?.id ?? null, fixture.primary_id);
    assert.equal(dashboard.cards.length, fixture.cards);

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
