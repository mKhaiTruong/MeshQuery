/** Thẻ trên bàn Analyst phải nói đúng kế hoạch: đọc sai 1 thẻ là duyệt nhầm. Chạy bằng `npm run test:charts`. */
import assert from "node:assert/strict";
import test from "node:test";
import type { Operation, PlanParams, QueryPlan } from "../lib/contract";
import { planCards, sourceCards } from "../lib/plan-cards";

function plan(last: Operation, periods: string[], params: Partial<PlanParams> = {}, before: Operation[] = []): QueryPlan {
  const domains = ["marketing", "sales"] as const;
  return {
    status: "awaiting_approval", revision: 1, domains: [...domains], metrics: [], summary: "",
    operations: [...before, last],
    params: { grain: "month", period_start: "2026-10-01", period_end: "2026-11-01", attribution: "linear", currency: "VND", ...params },
    queries: domains.flatMap((domain) =>
      periods.map((period) => ({
        query_id: `${domain}_${period}`, domain, period, source: "postgres" as const, template_id: "t", template_version: 1, kind: "template" as const,
        sql: "SELECT 1", diff_from_template: null, variant_reason: null, est_cost: { rows_scanned: 10 },
      })),
    ),
  };
}
const say = (p: QueryPlan) => Object.fromEntries(planCards(p).map((c) => [c.key, `${c.value} | ${c.hint ?? ""}`]));

test("tổng 1 tháng, xếp hạng, lọc", () => {
  assert.deepEqual(say(plan({ op: "query_metric", args: { metric: "ad_spend", scope: "total" } }, ["2026-10"])), {
    metric: "Ad spend | What the ads cost. One total.",
    period: "October 2026 | ",
    channels: "All channels | ",
  });
  const rank = say(plan({ op: "rank_metric", args: { metric: "reconciled_roas", direction: "asc", limit: 3 } } as Operation, ["2026-10"]));
  assert.equal(rank.rule, "Top 3 | Lowest first.");
  assert.equal(rank.metric, "Reconciled ROAS | Real sales ÷ ad spend. For each campaign.");
  const spend = { op: "filter_metric", args: { metric: "ad_spend", operator: "gte", value: "300000000", unit: "VND" } } as Operation;
  assert.equal(say(plan(spend, ["2026-10"])).rule, "At least 300.000.000 ₫ | ");
  const roas = { op: "filter_metric", args: { metric: "reported_roas", operator: "lt", value: "2.50", unit: "ratio" } } as Operation;
  assert.equal(say(plan(roas, ["2026-10"])).rule, "Under 2.5× | ");
});

test("nhiều kỳ: so sánh nói rõ kỳ nào so với kỳ nào, xu hướng khác cộng dồn", () => {
  const compare: Operation = { op: "compare_period", args: { base: "2026-10", target: "2026-11", metrics: ["reconciled_roas"] } };
  assert.equal(say(plan(compare, ["2026-11", "2026-10"])).period, "November 2026 | Against October 2026.");
  const months = ["2026-08", "2026-09", "2026-10"];
  assert.equal(say(plan({ op: "trend_analysis", args: { metric: "ad_spend", periods: months } } as Operation, months)).period, "Aug – Oct 2026 | 3 months, one by one.");
  assert.equal(say(plan({ op: "query_metric", args: { metric: "ad_spend", scope: "total" } }, months)).period, "Aug – Oct 2026 | 3 months, added up.");
  assert.equal(say(plan({ op: "query_metric", args: { metric: "ad_spend", scope: "total" } }, ["2026-W43"], { grain: "week" })).period, "Week 43, 2026 | ");
});

test("kênh và cờ ROAS; câu mẫu đúng thẻ", () => {
  const op: Operation = { op: "query_metric", args: { metric: "ad_spend", scope: "campaign" } };
  assert.equal(say(plan(op, ["2026-10"], { channels: ["tiktok", "google"] })).channels, "TikTok, Google | ");
  assert.equal(say(plan(op, ["2026-10"], { exclude_channels: ["facebook"] })).channels, "All but Facebook | ");
  assert.equal(say(plan(op, ["2026-10"], { channels: ["tiktok", "google"], exclude_channels: ["google"] })).channels, "TikTok, Google | Without Google.");
  const flagged = planCards(plan({ op: "flag_roas_gap", args: {} }, ["2026-10"], { low_ratio: 0.8 }));
  assert.equal(flagged[0].value, "Reported ROAS vs Reconciled ROAS");
  assert.equal(flagged[3].value, "Reconciled < 0.8 × reported");
  assert.deepEqual(flagged[3].fixes, ["Ngưỡng 80%"]);
});

test("thẻ nguồn: mỗi domain 1 thẻ, đủ mọi truy vấn", () => {
  const cards = sourceCards(plan({ op: "compare_period", args: { base: "2026-10", target: "2026-11", metrics: ["reconciled_roas"] } }, ["2026-11", "2026-10"]));
  assert.deepEqual(cards.map((c) => [c.label, c.value, c.hint]), [["Marketing", "2 queries", "Oct 2026, Nov 2026"], ["Sales", "2 queries", "Oct 2026, Nov 2026"]]);
});
