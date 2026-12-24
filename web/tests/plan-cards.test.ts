/** Thẻ trên bàn Analyst phải nói đúng kế hoạch: đọc sai 1 thẻ là duyệt nhầm. Chạy bằng `npm run test:charts`. */
import assert from "node:assert/strict";
import test from "node:test";
import type { Operation, PlanParams, QueryPlan, TicketView } from "../lib/contract";
import { planCards, sqlBehind, sqlGroups } from "../lib/plan-cards";
import { ticketStory } from "../lib/ticket-story";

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

test("nhiều chỉ số: liệt kê đủ, không giấu cái nào", () => {
  const p = plan({ op: "aggregate", args: { by: ["campaign_id"] } }, ["2026-10"]);
  p.metrics = ["ad_spend", "attributed_revenue", "reported_roas"];
  assert.equal(planCards(p)[0].value, "Ad spend, Attributed revenue, Reported ROAS");
});

test("SQL: cùng truy vấn khác kỳ thì gộp, truy vấn AI viết đứng riêng", () => {
  const p = plan({ op: "compare_period", args: { base: "2026-10", target: "2026-11", metrics: ["reconciled_roas"] } }, ["2026-11", "2026-10"]);
  assert.deepEqual(sqlGroups(p).map((g) => [g.title, g.queries.length, g.variant]), [["Marketing · Oct 2026, Nov 2026", 2, false], ["Sales · Oct 2026, Nov 2026", 2, false]]);
  p.queries[0].kind = "variant";
  assert.deepEqual(sqlGroups(p).map((g) => [g.title, g.variant]), [["Marketing · Nov 2026", true], ["Marketing · Oct 2026", false], ["Sales · Oct 2026, Nov 2026", false]]);
});

test("mặt sau thẻ: chép đúng dòng SQL thật, không có thì nói vì sao", () => {
  const p = plan({ op: "query_metric", args: { metric: "reported_roas", scope: "campaign" } } as Operation, ["2026-10"], { channels: ["tiktok"] });
  p.queries = [p.queries[0]];
  p.queries[0].sql = "SELECT\n    SUM(s.spend) AS ad_spend,\n    SUM(s.attributed_revenue) AS attributed_revenue\nWHERE s.spend_date >= :period_start AND s.spend_date < :period_end\n  AND (CAST(:channels AS text[]) IS NULL OR c.channel = ANY(CAST(:channels AS text[])))";
  assert.deepEqual(sqlBehind(p, "metric").lines, ["SUM(s.spend) AS ad_spend,", "SUM(s.attributed_revenue) AS attributed_revenue"]);
  assert.match(sqlBehind(p, "metric").note, /divided by ad spend/);
  assert.deepEqual(sqlBehind(p, "period"), { lines: ["WHERE s.spend_date >= :period_start AND s.spend_date < :period_end"], note: "From 2026-10-01 up to 2026-11-01, last day not counted." });
  assert.equal(sqlBehind(p, "channels").lines.length, 1);
  assert.equal(sqlBehind(p, "channels").note, "channels = tiktok");
  assert.deepEqual(sqlBehind(p, "rule"), { lines: [], note: "Worked out after the queries, not in the SQL." });
  p.queries[0].sql = "SELECT 1";
  assert.equal(sqlBehind(p, "channels").note, "This SQL has no channel line.");
});

test("lịch sử ticket: chỉ kể điều dữ liệu có, mốc giờ chỉ ở việc biết giờ", () => {
  const ticket = { ticket_id: "t", created_by: "mgr_01", question: "?", status: "awaiting_plan_approval", created_at: "2026-12-23T08:00:00Z", updated_at: "2026-12-23T09:00:00Z" } as const;
  const said = (v: object, revision?: number) => ticketStory({ ticket, ...v } as TicketView, revision).map((x) => `${x.at?.slice(11, 13) ?? "--"} ${x.who} ${x.what}`);
  assert.deepEqual(said({ clarifications: ["Tháng 10/2026"] }, 3), ["08 mgr_01 asked", "-- mgr_01 answered “Tháng 10/2026”", "-- Planner wrote the plan, then changed it 2 times"]);
  assert.deepEqual(said({ ticket: { ...ticket, status: "rejected", feedback: "Trùng" } }), ["08 mgr_01 asked", "-- Planner wrote the plan", "09 Analyst rejected it: Trùng"]);
});
