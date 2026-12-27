/** Thẻ trên bàn Analyst phải nói đúng kế hoạch: đọc sai 1 thẻ là duyệt nhầm. Chạy bằng `npm run test:charts`. */
import assert from "node:assert/strict";
import test from "node:test";
import examples from "../../tests/fixtures/revise-examples.json";
import type { Operation, PlanParams, QueryPlan, TicketView } from "../lib/contract";
import { cardSql } from "../lib/card-sql";
import { planCards, sqlGroups } from "../lib/plan-cards";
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
  assert.equal(say(plan({ op: "query_metric", args: { metric: "ad_spend", scope: "channel" } }, ["2026-10"])).metric, "Ad spend | What the ads cost. For each channel.");
  const channels = say(plan({ op: "rank_metric", args: { metric: "ad_spend", direction: "desc", limit: 4, scope: "channel" } }, ["2026-10"]));
  assert.deepEqual([channels.metric, channels.rule], ["Ad spend | What the ads cost. For each channel.", "Highest first | Every channel is listed."]);
  const compared: Operation = { op: "compare_period", args: { base: "2026-10", target: "2026-11", metrics: ["ad_spend"], scope: "channel" } };
  assert.equal(say(plan(compared, ["2026-10", "2026-11"])).metric, "Ad spend | What the ads cost. For each channel.");
  const minus: Operation = { op: "query_metric", args: { metric: "ad_spend", scope: "total", adjustment: { op: "subtract", amount: "20000000", note: "dự phòng" } } };
  assert.equal(say(plan(minus, ["2026-10"])).rule, "Subtract 20.000.000 ₫ | The Manager’s own amount (dự phòng), not in the data.");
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
});

test("câu mẫu nào cũng làm kế hoạch khác đi (chung bộ ca với backend)", () => {
  for (const x of examples) {
    const p = plan(x.op as Operation, x.periods, x.params as Partial<PlanParams>);
    assert.deepEqual(planCards(p).flatMap((card) => card.fixes), x.expected, x.name);
  }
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

const SPEND = `SELECT
    s.campaign_id,
    SUM(s.spend) AS ad_spend,
    SUM(s.attributed_revenue) AS attributed_revenue
FROM ad_spend AS s
WHERE s.spend_date >= :period_start AND s.spend_date < :period_end
  AND (CAST(:channels AS text[]) IS NULL OR c.channel = ANY(CAST(:channels AS text[])))
GROUP BY 1`;
const SALES = `SELECT
    a.campaign_id,
    SUM((o.gross_amount - o.discount_amount - COALESCE(r.refund_30d, 0)) * a.credit_weight) AS reconciled_revenue
FROM orders AS o
LEFT JOIN (
    SELECT rf.order_id, SUM(rf.refund_amount) AS refund_30d FROM refunds AS rf
    WHERE rf.refunded_at < original_order.order_date + INTERVAL '30 days'
) AS r ON r.order_id = o.order_id
WHERE o.order_status = 'completed'
  AND o.order_date >= :period_start AND o.order_date < :period_end
GROUP BY 1`;
function withSql(p: QueryPlan, spend = SPEND, sales = SALES): QueryPlan {
  for (const q of p.queries) q.sql = q.domain === "marketing" ? spend : sales;
  return p;
}
const roas = (periods = ["2026-10"], params = {}) => withSql(plan({ op: "query_metric", args: { metric: "reconciled_roas", scope: "campaign" } } as Operation, periods, params));

test("mặt sau thẻ: mỗi điều kiện 1 dòng, tách theo nguồn, kèm giá trị tham số", () => {
  assert.deepEqual(cardSql(roas(), "period"), {
    say: ["From 1 Oct 2026 to 31 Oct 2026, both days included."],
    code: [
      { source: "Marketing", rows: ["s.spend_date >= :period_start", "s.spend_date < :period_end"] },
      { source: "Sales", rows: ["o.order_date >= :period_start", "o.order_date < :period_end"] },
    ],
    values: { ":period_start": "2026-10-01", ":period_end": "2026-11-01" },
  });
  assert.deepEqual(cardSql(roas(), "metric"), {
    say: ["Reconciled ROAS = reconciled revenue ÷ ad spend"],
    code: [
      { source: "Marketing", rows: ["SUM(s.spend) AS ad_spend"] },
      { source: "Sales", rows: ["SUM(", "  (o.gross_amount", "    - o.discount_amount", "    - COALESCE(r.refund_30d, 0))", "  * a.credit_weight", ") AS reconciled_revenue"] },
    ],
    values: {},
  });
  const tiktok = cardSql(roas(["2026-10"], { channels: ["tiktok"] }), "channels");
  assert.deepEqual([tiktok.say, tiktok.code, tiktok.values[":channels"]], [["Only tiktok."], [{ source: "Marketing", rows: ["(CAST(:channels AS text[]) IS NULL", "  OR c.channel = ANY(CAST(:channels AS text[])))"] }], "tiktok"]);
  assert.deepEqual(cardSql(roas(), "rule"), { say: ["Worked out after the queries, not in the SQL."], code: [], values: {} });
});

test("mặt sau thẻ: chữ trong SQL giữ nguyên, câu viết liền 1 dòng cũng tách được", () => {
  const flat = (x: string) => x.replace(/\s+/g, "");
  const inline = (x: string) => x.replace(/\s+/g, " ").replaceAll(":period_start", "'2026-10-01'").replaceAll(":period_end", "'2026-11-01'");
  for (const p of [roas(), withSql(roas(), inline(SPEND), inline(SALES))]) {
    const whole = p.queries.map((q) => flat(q.sql)).join("|");
    for (const key of ["metric", "period", "channels"] as const) {
      const { code } = cardSql(p, key);
      assert.ok(code.length > 0, key);
      // Mỗi dòng là 1 khúc liền của câu SQL thật; dòng nào cũng vừa bề ngang thẻ.
      for (const { rows } of code) for (const row of rows) assert.ok(whole.includes(flat(row)) && row.length <= 60, row);
    }
  }
  assert.deepEqual(cardSql(withSql(roas(), inline(SPEND), inline(SALES)), "period").code[1].rows, ["o.order_date >= '2026-10-01'", "o.order_date < '2026-11-01'"]);
});

test("mặt sau thẻ: nhiều kỳ, tuần, và kế hoạch lọc kênh mà SQL không lọc", () => {
  const two = cardSql(roas(["2026-11", "2026-10"]), "period");
  assert.deepEqual([two.say, two.values], [["Runs 2 times: Oct 2026, Nov 2026."], { ":period_start": "2026-10-01, then 2026-11-01", ":period_end": "2026-11-01, then 2026-12-01" }]);
  assert.equal(cardSql(roas(["2026-W43", "2026-W44"]), "period").values[":period_start"], "2026-10-19, then 2026-10-26");
  assert.equal(cardSql(roas(["2026-08", "2026-09", "2026-10"]), "period").values[":period_end"], "end of each month");
  assert.deepEqual(cardSql(withSql(roas(["2026-10"], { channels: ["tiktok"] }), "SELECT 1", "SELECT 1"), "channels").say, ["Only tiktok.", "But this SQL has no channel filter."]);
});

test("lịch sử ticket: chỉ kể điều dữ liệu có, mốc giờ chỉ ở việc biết giờ", () => {
  const ticket = { ticket_id: "t", created_by: "mgr_01", question: "?", status: "awaiting_plan_approval", created_at: "2026-12-23T08:00:00Z", updated_at: "2026-12-23T09:00:00Z" } as const;
  const said = (v: object, revision?: number) => ticketStory({ ticket, ...v } as TicketView, revision).map((x) => `${x.at?.slice(11, 13) ?? "--"} ${x.who} ${x.what}`);
  assert.deepEqual(said({ clarifications: ["Tháng 10/2026"] }, 3), ["08 mgr_01 asked", "-- mgr_01 answered “Tháng 10/2026”", "-- Planner wrote the plan, then changed it 2 times"]);
  assert.deepEqual(said({ ticket: { ...ticket, status: "rejected", feedback: "Trùng" } }), ["08 mgr_01 asked", "-- Planner wrote the plan", "09 Analyst rejected it: Trùng"]);
});
