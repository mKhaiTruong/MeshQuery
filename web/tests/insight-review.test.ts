/** Gate 2 của /analyst: số đứng sau nhận định AI, gửi ✓ / ✗ một lượt, và hàng Gate 1 của mock không bao giờ cạn. */
import assert from "node:assert/strict";
import test from "node:test";
import type { DemoUser, DraftReport, ReportDecision } from "../lib/contract";
import { proofOf, settleInsights } from "../lib/insight-review";
import { engine, setReuse } from "../lib/mock/engine";
import { QUESTIONS, refillGate1 } from "../lib/mock/refill";
import { planCards } from "../lib/plan-cards";

const mgr: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };
const ana: DemoUser = { id: "ana_all", role: "analyst", label: "", domains: ["marketing", "sales"] };
setReuse(false); // test này hỏi đi hỏi lại 1 câu; phần dùng lại câu đã duyệt ở report-scope.test.ts
const waiting = () => engine.listTickets(ana, "awaiting_plan_approval");

/** Ticket có 4 nhận định đang chờ ở Gate 2; nhận định cuối trái với số liệu. */
function atGate2() {
  const id = engine.createTicket(mgr, QUESTIONS[0]).ticket.ticket_id;
  const v = engine.planDecision(ana, id, { action: "approve", revision: 1 });
  return { id, draft: v.draft_report as DraftReport, items: v.draft_report!.business_insights!.insights };
}
const sender = (id: string, log: string[]) => async (b: ReportDecision) => {
  log.push(b.insight_review!.action);
  return engine.reportDecision(ana, id, b);
};

test("số đứng sau nhận định: gom theo campaign, mỗi số 1 lần", () => {
  const { id, draft, items } = atGate2();
  const { verified_claims } = engine.getInsightEvidence(ana, id);
  const names = new Map(draft.evidence.rows.map((r) => [r.campaign_id, r.campaign_name]));
  assert.deepEqual(proofOf(items[0], verified_claims, names), [
    { who: "TikTok Awareness", rows: [{ what: "Reported ROAS", value: "6,5" }, { what: "Reconciled ROAS", value: "2,6" }, { what: "Flagged", value: "Yes" }] },
    { who: "Campaigns that spent", rows: [{ what: "Flag ratio", value: "0,7" }] },
  ]);
  // Nhận định trái số liệu: "mọi campaign trên trung vị đều bị cờ" mà FB Q4 Retarget thì không.
  assert.equal(items[3].verdict, "unsupported");
  assert.deepEqual(proofOf(items[3], verified_claims, names).find((x) => x.who === "FB Q4 Retarget")?.rows.at(-1), { what: "Flagged", value: "No" });
});

test("gửi ✓ / ✗: bỏ trước, xác minh sau → mở khoá gửi, Manager chỉ thấy nhận định đã giữ", async () => {
  const { id, draft, items } = atGate2();
  const log: string[] = [];
  const verdicts = Object.fromEntries(items.map((x, i) => [x.insight_id, i === 1 || i === 3 ? ("no" as const) : ("ok" as const)]));
  const v = await settleInsights(draft, verdicts, sender(id, log));
  assert.deepEqual(log, ["remove", "remove", "verify", "verify"]);
  assert.deepEqual(v!.insight_gate, { total: 2, publishable: 2, blocking: 0 });
  // Đổi ý sau khi đã xác minh: bỏ thêm 1 thì cái còn lại phải được xác minh lại.
  log.length = 0;
  const w = await settleInsights(v!.draft_report!, { ...verdicts, [items[0].insight_id]: "no" }, sender(id, log));
  assert.deepEqual([log, w!.insight_gate!.blocking], [["remove", "verify"], 0]);
  const d = w!.draft_report!;
  const sent = engine.reportDecision(ana, id, { action: "approve", revision: d.evidence.plan_revision, report_revision: d.revision });
  assert.deepEqual(sent.published_report!.business_insights!.map((x) => x.text), [items[2].text]);
});

test("chưa chấm thì không gửi hộ; bỏ hết vẫn gửi được báo cáo", async () => {
  const { id, draft, items } = atGate2();
  assert.equal(await settleInsights(draft, {}, sender(id, [])), null);
  const v = await settleInsights(draft, Object.fromEntries(items.map((x) => [x.insight_id, "no" as const])), sender(id, []));
  assert.equal(v!.insight_gate?.blocking ?? 0, 0);
});

test("mock: Gate 1 cạn thì treo bộ câu mới, còn ticket thì thôi", () => {
  for (const v of waiting()) engine.planDecision(ana, v.ticket.ticket_id, { action: "reject", revision: v.plan!.revision, feedback: "dọn" });
  refillGate1(mgr);
  assert.equal(waiting().length, 0, "Manager mở app không tự có thêm ticket");
  refillGate1(ana);
  refillGate1(ana);
  assert.deepEqual(waiting().map((v) => v.ticket.question).sort(), QUESTIONS.map((q) => q.question).sort());
  // Đúng tháng trong câu, và mỗi câu ra 1 bàn khác nhau.
  const faces = waiting().map((v) => planCards(v.plan!).map((x) => x.value).join(" | "));
  assert.equal(new Set(faces).size, QUESTIONS.length, faces.join("\n"));
  console.log(faces.join("\n"));
});
