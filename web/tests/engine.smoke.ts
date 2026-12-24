/**
 * Smoke test mock engine (chạy: npx tsx tests/engine.smoke.ts).
 * Kiểm luồng chính UC03 + các nhánh lỗi theo docs/frontend/contract/mocks/README.md.
 */
import { engine, pickScenario, setReuse } from "../lib/mock/engine";
import { english } from "../lib/ask-back";
import { ApiRequestError, RATE_LIMITED_MESSAGE, formatValidationDetail, toApiError } from "../lib/api-error";
import type { DemoUser, DraftReport } from "../lib/contract";
import { canApproveReport, canRegenerateReport, channelScope, managerTicketHref, reportSummaryMode } from "../lib/ticket-selectors";
import { managerNotifications } from "../lib/notifications";
import { decimalNumber, formatMetricValue, formatThreshold, isDeterministicReport, metricOpText, metricOperation } from "../lib/metric";
import { formatMoneyFull, formatSummaryMoney } from "../lib/format";
import { emptyResultCopy } from "../lib/evidence";
import { buildDashboard } from "../lib/dashboard-rules";
import { reportQuickTake } from "../lib/report-quick-take";
import { reportReaderSentences } from "../hooks/useReportReader";
import { toSpeech } from "../lib/speech-text";

const mgr: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };
const all: DemoUser = { id: "ana_all", role: "analyst", label: "", domains: ["marketing", "sales"] };
const mkt: DemoUser = { id: "ana_mkt", role: "analyst", label: "", domains: ["marketing"] };

let fails = 0;
function ok(cond: unknown, msg: string) {
  console.log(`${cond ? "✓" : "✗"} ${msg}`);
  if (!cond) fails++;
}
function status(fn: () => unknown): number {
  try {
    fn();
    return 200;
  } catch (e) {
    return e instanceof ApiRequestError ? e.status : -1;
  }
}

// Chọn kịch bản
ok(pickScenario("Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?") === "uc03-happy", "UC03 → uc03-happy");
ok(pickScenario("ROAS dạo này thế nào?") === "clarify", "dạo này → clarify");
ok(pickScenario("Xóa các đơn bị hủy") === "write-not-allowed", "xóa → write-not-allowed");
ok(pickScenario("ROAS tháng 10, chỉ tính đơn từ 500k trở lên") === "variant-min-order", "500k → variant");
ok(pickScenario("ROAS tháng 10 so với tháng 9 theo campaign") === "compare-period", "so với tháng 9 → compare");

// Seed
ok(engine.listTickets(mgr).length === 8, "mgr_01 thấy 8 ticket seed");
ok(status(() => engine.listTickets(null)) === 401, "không user → 401");

// UC03 đủ 2 gate
const uc03Question = "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?";
setReuse(false); // test này hỏi đi hỏi lại 1 câu; phần dùng lại câu đã duyệt ở report-scope.test.ts
const v1 = engine.createTicket(mgr, { question: uc03Question });
const id = v1.ticket.ticket_id;
ok(v1.ticket.status === "awaiting_plan_approval" && v1.plan === null, "tạo ticket → awaiting_plan_approval, manager không thấy plan");
ok(status(() => engine.getPlan(mgr, id)) === 403, "manager gọi /plan → 403 (sai role)");
ok(status(() => engine.getPlan(mkt, id)) === 403, "ana_mkt mở plan → 403 forbidden");
ok(engine.getTicket(mkt, id).ticket.status === "awaiting_plan_approval", "sau 403 ticket không đổi");
ok(engine.getTicket(mkt, id).plan === null, "ana_mkt GET ticket → plan = null");
const plan = engine.getPlan(all, id);
ok(plan.queries.length === 2 && plan.status === "awaiting_approval", "ana_all thấy plan 2 query Mẫu");
ok(status(() => engine.planDecision(all, id, { action: "approve", revision: 99 })) === 409, "revision lệch → 409");
const v2 = engine.planDecision(all, id, { action: "approve", revision: 1 });
ok(v2.ticket.status === "awaiting_report_review" && !!v2.draft_report, "Gate 1 approve → awaiting_report_review + draft");
ok(v2.draft_report!.evidence.rows.find((r) => r.flagged)?.campaign_id === "tt_3007", "TikTok Awareness bị cờ");
ok(status(() => engine.reportDecision(mkt, id, { action: "approve", revision: 1 })) === 403, "ana_mkt Gate 2 → 403");
const insights = v2.draft_report?.business_insights?.insights ?? [];
ok(insights.length === 4 && insights.every((item) => item.review_status === "pending" && item.operands?.length), "UC03 tự sinh nhận định chờ xác minh sau Gate 1, có operands");
ok(status(() => engine.reportDecision(all, id, { action: "approve", revision: 1 })) === 422, "Có nhận định: thiếu report_revision → 422");
const first = insights[0];
if (first) {
  const reviewed = engine.reportDecision(all, id, {
    action: "revise", revision: 1, report_revision: 1,
    insight_review: { action: "verify", insight_id: first.insight_id, content_hash: first.content_hash, evidence_refs: first.claim_refs },
  });
  ok(reviewed.draft_report?.revision === 1 && reviewed.draft_report.business_insights?.insights[0].review_status === "verified", "Xác minh nhận định supported và giữ revision");
}
// Grounding Gate 2 (PR #48 / #50): số không có trong evidence → 422 invalid_request, ticket + draft không đổi.
const flaggedRow = v2.draft_report!.evidence.rows.find((r) => r.flagged)!;
const otherFlagged = { ...flaggedRow, campaign_id: "another_campaign", campaign_name: "Campaign thứ hai" };
const flaggedCard = buildDashboard({ rows: [flaggedRow, otherFlagged] }).cards.find((card) => card.attention);
const flaggedNotes = flaggedCard?.note?.split("\n") ?? [];
ok(
  flaggedNotes.length === 2 && flaggedNotes[0].includes(flaggedRow.campaign_name) && flaggedNotes[1].includes(otherFlagged.campaign_name),
  "Dashboard: thẻ Cần chú ý liệt kê đủ campaign trên từng dòng",
);
const groundErr = (() => {
  try {
    engine.reportDecision(all, id, { action: "approve", revision: 1, report_revision: 1, edited_summary: "Reconciled ROAS của TikTok Awareness là 987.65 lần" });
  } catch (e) {
    return e instanceof ApiRequestError ? e : null;
  }
  return null;
})();
ok(groundErr?.status === 422 && groundErr.body.code === "invalid_request" && groundErr.message.includes("987.65"), "edited_summary sai số → 422 invalid_request nêu số sai");
const afterGround = engine.getTicket(all, id);
ok(afterGround.ticket.status === "awaiting_report_review" && afterGround.draft_report?.report_id === v2.draft_report!.report_id, "sau 422 grounding ticket + draft giữ nguyên");
// Gate 2: còn nhận định chưa xác minh → approve 422; bỏ các nhận định còn lại rồi xác minh lại nhận định đầu.
let cur = engine.getTicket(all, id);
ok(cur.insight_gate?.publishable === 1 && cur.insight_gate.blocking === insights.length - 1, "insight_gate đếm nhận định chờ xác minh");
ok(status(() => engine.reportDecision(all, id, { action: "approve", revision: 1, report_revision: 1 })) === 422, "Còn nhận định chưa xác minh → approve 422");
for (const item of insights.slice(1)) {
  cur = engine.reportDecision(all, id, {
    action: "revise", revision: 1, report_revision: cur.draft_report!.revision!, insight_review: { action: "remove", insight_id: item.insight_id },
  });
}
const kept = cur.draft_report!.business_insights!.insights[0];
cur = engine.reportDecision(all, id, {
  action: "revise", revision: 1, report_revision: cur.draft_report!.revision!,
  insight_review: { action: "verify", insight_id: kept.insight_id, content_hash: kept.content_hash, evidence_refs: kept.claim_refs },
});
ok(cur.insight_gate?.blocking === 0, "Xác minh hết → insight_gate.blocking = 0");
const v3 = engine.reportDecision(all, id, {
  action: "approve",
  revision: 1,
  report_revision: cur.draft_report!.revision!,
  edited_summary: `Lời đã sửa: Reconciled ROAS của ${flaggedRow.campaign_name} là ${String(flaggedRow.reconciled_roas).replace(".", ",")} lần`,
});
ok(v3.ticket.status === "published", "Gate 2 approve → published");
const mv = engine.getTicket(mgr, id);
ok(mv.published_report?.summary_text.startsWith("Lời đã sửa: Reconciled ROAS") &&mv.plan === null && mv.draft_report === null, "manager thấy PublishedReport, không plan/draft");
ok(mv.published_report!.sources.length === 2, "PublishedReport có 2 nguồn");
ok(reportQuickTake(mv.published_report!)?.before.includes(flaggedRow.campaign_name), "UC03: kết luận nhanh vẫn nêu campaign bị cờ");
const publishedInsights = mv.published_report?.business_insights;
ok(publishedInsights?.length === 1 && publishedInsights[0].insight_id === first?.insight_id && publishedInsights[0].operands?.length, "Approve cùng edited_summary; chỉ xuất bản nhận định đã xác minh và operands");

const fallbackId = engine.createTicket(mgr, { question: uc03Question }).ticket.ticket_id;
engine.devToggleRateLimited();
const fallback = engine.planDecision(all, fallbackId, { action: "approve", revision: 1 });
engine.devToggleRateLimited();
ok(fallback.ticket.status === "awaiting_report_review" && fallback.draft_report && !("business_insights" in fallback.draft_report), "Hết lượt sinh nhận định vẫn tới Gate 2, không có key business_insights");
ok(engine.reportDecision(all, fallbackId, { action: "approve", revision: 1 }).ticket.status === "published", "Draft thiếu nhận định vẫn duyệt được");

const regenerationId = engine.createTicket(mgr, { question: uc03Question }).ticket.ticket_id;
const beforeRegeneration = engine.planDecision(all, regenerationId, { action: "approve", revision: 1 }).draft_report!;
const regenerated = engine.reportDecision(all, regenerationId, {
  action: "revise", revision: 1, report_revision: 1, feedback: "Tập trung vào thay đổi",
  insight_review: { action: "regenerate" },
});
ok(regenerated.ticket.status === "awaiting_report_review" && regenerated.draft_report?.revision === 2 &&
  regenerated.draft_report.summary_text === beforeRegeneration.summary_text &&
  regenerated.draft_report.business_insights?.insights[0].insight_id !== beforeRegeneration.business_insights?.insights[0].insight_id,
"Tạo lại nhận định giữ lời diễn giải và Gate 2, dùng revision và ID mới");
ok(status(() => engine.reportDecision(all, regenerationId, { action: "approve", revision: 1, report_revision: 2 })) === 422, "Mọi nhận định còn pending → approve 422, không bỏ im lặng");
engine.reportDecision(all, regenerationId, { action: "revise", revision: 1, report_revision: 2, insight_review: { action: "remove", insight_id: null } });
const publishedWithoutInsights = engine.reportDecision(all, regenerationId, { action: "approve", revision: 1, report_revision: 3 }).published_report;
ok(publishedWithoutInsights && !("business_insights" in publishedWithoutInsights), "Bỏ hết nhận định → báo cáo không có key business_insights");

// Clarify
const c = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" });
ok(c.ticket.status === "needs_clarification" && c.error?.suggestions?.length === 2, "clarify → 2 chip");
const cFree = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" });
ok(engine.clarify(mgr, cFree.ticket.ticket_id, { choice: "abc" }).ticket.status === "awaiting_plan_approval", "câu tự gõ ngoài danh sách gợi ý → vẫn nhận");
ok(engine.clarify(mgr, c.ticket.ticket_id, { choice: "Tháng 10/2026" }).ticket.status === "awaiting_plan_approval", "chọn chip → awaiting_plan_approval");
ok(c.clarifications?.length === 0, "ticket mới → clarifications = []");
ok(engine.getTicket(all, c.ticket.ticket_id).clarifications?.join() === "Tháng 10/2026", "Analyst thấy câu Manager đã làm rõ");
ok(engine.getTicket(mkt, c.ticket.ticket_id).clarifications?.join() === "Tháng 10/2026", "Analyst thiếu domain vẫn thấy clarifications");
// Tối đa 3 lượt làm rõ: lượt 4 → 409 đúng message backend, không tốn LLM, ticket không đổi.
{
  const cl = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" });
  const cid = cl.ticket.ticket_id;
  for (const a of ["dạo này", "gần đây", "thế nào cũng được"]) engine.clarify(mgr, cid, { choice: a });
  const before = engine.getTicket(mgr, cid);
  ok(before.ticket.status === "needs_clarification" && before.clarifications?.join(" · ") === "dạo này · gần đây · thế nào cũng được", "3 lượt mơ hồ → vẫn needs_clarification, lưu đủ 3 câu theo thứ tự");
  engine.devToggleRateLimited(); // hết lượt AI: lượt 4 vẫn phải ra 409 (kiểm trước spendLlmCall)
  let fourth: ApiRequestError | null = null;
  try {
    engine.clarify(mgr, cid, { choice: "Tháng 10/2026" });
  } catch (e) {
    fourth = e as ApiRequestError;
  }
  engine.devToggleRateLimited();
  ok(fourth?.status === 409 && fourth.message === "Đã làm rõ 3 lần, hãy tạo ticket mới với câu hỏi đầy đủ", "lượt 4 → 409 đúng message, trước 429");
  ok(JSON.stringify(engine.getTicket(mgr, cid)) === JSON.stringify(before), "lượt 4 không đổi ticket");
}
// Xác nhận đề xuất (contract mục 1 #19): [Đúng] gửi {confirm: true}.
{
  const Q = "ROAS thật tháng 10 ngoài Facebook";
  ok(pickScenario(Q) === "clarify-proposal", "ROAS thật … ngoài Facebook → clarify-proposal");
  const p = engine.createTicket(mgr, { question: Q });
  const pid = p.ticket.ticket_id;
  const interp = "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?";
  ok(p.ticket.status === "needs_clarification" && p.error?.proposal?.interpretation === interp && p.error.message === interp, "có proposal, message = interpretation");
  // confirm kèm choice → 422, không đổi ticket, không tính lượt.
  const before = JSON.stringify(engine.getTicket(mgr, pid));
  ok(status(() => engine.clarify(mgr, pid, { confirm: true, choice: "abc" })) === 422, "confirm + choice → 422");
  ok(JSON.stringify(engine.getTicket(mgr, pid)) === before, "422 không đổi ticket");
  // Happy: không tốn lượt AI (hết LLM_DAILY_CAP vẫn chạy), tính 1 lượt, ghi "Xác nhận: …", plan theo slot.
  engine.devToggleRateLimited();
  const v = engine.clarify(mgr, pid, { confirm: true });
  engine.devToggleRateLimited();
  ok(v.ticket.status === "awaiting_plan_approval", "confirm → awaiting_plan_approval (không gọi LLM)");
  ok(v.clarifications?.join() === `Xác nhận: ${interp}`, "clarifications ghi Xác nhận: <interpretation>");
  ok(engine.getPlan(all, pid).params.exclude_channels?.join() === "facebook", "plan dựng theo slots (loại facebook)");
  // Ticket không có proposal (clarify thường) → 409, ticket không đổi.
  const plain = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" });
  ok(status(() => engine.clarify(mgr, plain.ticket.ticket_id, { confirm: true })) === 409, "confirm khi không có proposal → 409");
  ok(engine.getTicket(mgr, plain.ticket.ticket_id).clarifications?.length === 0, "409 không tính lượt");
  // Đủ 3 lượt → 409 (kiểm trước proposal); lượt cuối không trả proposal.
  const full = engine.createTicket(mgr, { question: Q });
  const fid = full.ticket.ticket_id;
  for (const a of ["dạo này", "gần đây", "ngoài facebook"]) engine.clarify(mgr, fid, { choice: a });
  const last = engine.getTicket(mgr, fid);
  ok(last.ticket.status === "needs_clarification" && last.error?.proposal == null, "lượt làm rõ cuối không trả proposal");
  ok(status(() => engine.clarify(mgr, fid, { confirm: true })) === 409, "đủ 3 lượt → confirm 409");
}

// Variant
const va = engine.createTicket(mgr, { question: "ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên" });
const vp = engine.getPlan(all, va.ticket.ticket_id);
ok(vp.status === "awaiting_variant_approval" && vp.queries.some((q) => q.kind === "variant"), "variant plan");
ok(status(() => engine.planDecision(all, va.ticket.ticket_id, { action: "approve", revision: 1 })) === 422, "thiếu confirmed_variants → 422");
ok(
  engine.planDecision(all, va.ticket.ticket_id, { action: "approve", revision: 1, confirmed_variants: ["q_sales_1"] }).ticket.status ===
    "awaiting_report_review",
  "đủ confirmed_variants → chạy",
);

// Compare
const cp = engine.createTicket(mgr, { question: "ROAS tháng 10 so với tháng 9 theo campaign" });
ok(engine.getPlan(all, cp.ticket.ticket_id).queries.length === 4, "compare → 4 query");

// Too broad
const tb = engine.createTicket(mgr, { question: "ROAS từ đầu năm theo campaign" });
ok(engine.getPlan(all, tb.ticket.ticket_id).status === "too_broad", "too_broad plan");
ok(status(() => engine.planDecision(all, tb.ticket.ticket_id, { action: "approve", revision: 1 })) === 409, "approve too_broad → 409");
const tr = engine.planDecision(all, tb.ticket.ticket_id, { action: "revise", revision: 1, feedback: "Chỉ tháng 10/2026" });
ok(tr.plan?.revision === 2 && tr.plan.status === "awaiting_approval", "revise → revision 2, hết too_broad");

// Grain error
const ge = engine.createTicket(mgr, { question: "ROAS [demo] grain" });
const gv = engine.planDecision(all, ge.ticket.ticket_id, { action: "approve", revision: 1 });
ok(gv.ticket.status === "failed" && gv.error?.code === "grain_error", "grain_error → failed");
ok(status(() => engine.planDecision(all, ge.ticket.ticket_id, { action: "approve", revision: 1 })) === 409, "approve ticket failed → 409");
ok(engine.getTicket(mgr, ge.ticket.ticket_id).error === null, "manager không thấy error kỹ thuật khi failed");

// Number check fail
const nf = engine.createTicket(mgr, { question: "ROAS [demo] number" });
const nv = engine.planDecision(all, nf.ticket.ticket_id, { action: "approve", revision: 1 });
ok(nv.draft_report?.summary_text === null && nv.draft_report.evidence.checks.number === "fail", "number check fail → summary null");
ok(status(() => engine.reportDecision(all, nf.ticket.ticket_id, { action: "approve", revision: 1 })) === 422, "approve không lời → 422");

// Reject
const rj = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao?" });
ok(status(() => engine.planDecision(all, rj.ticket.ticket_id, { action: "reject", revision: 1 })) === 422, "reject không lý do → 422");
const rv = engine.planDecision(all, rj.ticket.ticket_id, { action: "reject", revision: 1, feedback: "Thiếu UTM" });
ok(rv.ticket.status === "rejected" && engine.getTicket(mgr, rj.ticket.ticket_id).ticket.feedback === "Thiếu UTM", "reject → Manager thấy lý do");
for (const view of [gv, rv]) {
  const href = `/tickets?ticket=${view.ticket.ticket_id}`;
  ok(
    managerTicketHref(view.ticket) === href && managerNotifications([view])[0]?.href === href,
    `${view.ticket.status}: sidebar và thông báo mở đúng dòng trong Ticket của tôi`,
  );
}
ok(
  managerTicketHref(mv.ticket) === `/tickets/${mv.ticket.ticket_id}` && managerTicketHref(ge.ticket) === null,
  "Manager: ticket đã gửi mở báo cáo và ticket chờ duyệt không có link ở sidebar",
);

// 422 Pydantic (backend LLM10 / LLM01) — formatter dùng chung cho httpApi + mock
function body(fn: () => unknown) {
  try {
    fn();
    return null;
  } catch (e) {
    return e instanceof ApiRequestError ? e : null;
  }
}
ok(
  formatValidationDetail([{ type: "string_too_long", loc: ["body", "feedback"], msg: "x", ctx: { max_length: 2000 } }]) ===
    "Góp ý / lý do dài quá 2000 ký tự",
  "detail string_too_long → câu tiếng Việt",
);
ok(
  formatValidationDetail([{ type: "value_error", loc: ["body", "question"], msg: "Value error, Văn bản chứa ký tự ẩn (U+200B)" }]) ===
    "Câu hỏi: Văn bản chứa ký tự ẩn (U+200B)",
  "detail value_error → bỏ tiền tố 'Value error,'",
);
ok(toApiError(422, { detail: [{ type: "missing", loc: ["body", "feedback"] }] }).code === "validation", "422 {detail:[...]} → code validation");
ok(toApiError(422, { detail: "x" }).message === "x", "422 {detail: string} giữ nguyên");
ok(toApiError(429, {}).message === RATE_LIMITED_MESSAGE, "429 không body → câu mặc định");
ok(toApiError(422, { code: "needs_clarification", message: "m", suggestions: ["a"] }).suggestions?.[0] === "a", "422 revise giữ suggestions");

const vq = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" });
const longFb = body(() => engine.planDecision(all, vq.ticket.ticket_id, { action: "revise", revision: 1, feedback: "a".repeat(2001) }));
ok(longFb?.isValidation && longFb.message.includes("2000"), "mock: feedback 2001 ký tự → 422 validation");
const hidden = body(() => engine.planDecision(all, vq.ticket.ticket_id, { action: "reject", revision: 1, feedback: "Thiếu​ UTM" }));
ok(hidden?.isValidation && hidden.message.includes("U+200B"), "mock: zero-width → 422 nêu U+200B");
ok(status(() => engine.planDecision(all, vq.ticket.ticket_id, { action: "reject", revision: 1, feedback: "Dòng 1\nDòng\t2" })) === 200, "mock: tab / xuống dòng vẫn hợp lệ");

// 429 hết lượt AI (Dev panel)
engine.devToggleRateLimited();
const rl = body(() => engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao?" }));
ok(rl?.isRateLimited && rl.body.code === "rate_limited", "mock: hết lượt → tạo ticket 429");
engine.devToggleRateLimited();
const ok2 = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" });
engine.devToggleRateLimited();
const rlr = body(() => engine.planDecision(all, ok2.ticket.ticket_id, { action: "revise", revision: 1, feedback: "Chỉ lấy kênh Facebook và TikTok" }));
ok(rlr?.isRateLimited && engine.getPlan(all, ok2.ticket.ticket_id).revision === 1, "mock: hết lượt → revise 429, plan giữ nguyên");
ok(status(() => engine.planDecision(all, ok2.ticket.ticket_id, { action: "approve", revision: 1 })) === 200, "mock: hết lượt vẫn approve được (không gọi LLM)");
engine.devToggleRateLimited();

// Phạm vi kênh (PR #40 exclude_channels)
ok(channelScope({ channels: null }) === "Tất cả", "kênh: null → Tất cả");
ok(channelScope({ channels: ["tiktok"] }) === "tiktok", "kênh: chỉ tiktok");
ok(channelScope({ channels: null, exclude_channels: ["facebook"] }) === "Tất cả, trừ facebook", "kênh: bỏ qua facebook → Tất cả, trừ facebook");
ok(channelScope({ channels: ["google", "tiktok"], exclude_channels: ["tiktok"] }) === "google, tiktok, trừ tiktok", "kênh: channels + exclude hiện cả hai");
ok(channelScope({ channels: null, exclude_channels: [] }) === "Tất cả", "kênh: exclude rỗng → Tất cả");

// INT-02: query / rank / filter / trend (PR #62–#66) — bảng metric_table / trend_table, lời khóa ở Gate 2
const INT02: [string, string, string][] = [
  ["Tổng chi phí quảng cáo tháng 10/2026", "metric-query", "query_metric"],
  ["Top 3 chiến dịch Reconciled ROAS tháng 10/2026", "metric-rank", "rank_metric"],
  ["Lọc chiến dịch có chi phí quảng cáo từ 250 triệu trở lên tháng 10/2026", "metric-filter", "filter_metric"],
  ["Xu hướng chi phí quảng cáo 3 tháng gần nhất", "metric-trend", "trend_analysis"],
];
for (const [question, scenario, op] of INT02) {
  ok(pickScenario(question) === scenario, `${op}: câu hỏi → ${scenario}`);
  const t = engine.createTicket(mgr, { question });
  const tid = t.ticket.ticket_id;
  const p = engine.getPlan(all, tid);
  ok(metricOperation(p.operations)?.op === op && metricOpText(p.operations[p.operations.length - 1]) !== null, `${op}: op cuối + nhãn Phân tích`);
  ok(new Set(p.queries.map((q) => q.domain)).size === p.domains.length, `${op}: query khớp domain của plan`);
  const d = engine.planDecision(all, tid, { action: "approve", revision: 1 }).draft_report!;
  ok(d.evidence.rows.length === 0 && isDeterministicReport(d.evidence), `${op}: draft rows = [] + có bảng metric / trend`);
  ok(d.evidence.domain_results.length === p.queries.length, `${op}: 1 domain_result / query`);
  const edited = body(() => engine.reportDecision(all, tid, { action: "approve", revision: 1, edited_summary: `${d.summary_text} (đã sửa)` }));
  ok(edited?.status === 422 && edited.body.code === "invalid_request", `${op}: sửa lời → 422 invalid_request`);
  ok(status(() => engine.reportDecision(all, tid, { action: "approve", revision: 1 })) === 200, `${op}: approve lời gốc → published`);
  const pub = engine.getTicket(mgr, tid).published_report!;
  ok(isDeterministicReport(pub) && pub.summary_text === d.summary_text, `${op}: PublishedReport đóng băng bảng + lời gốc`);
  if (op === "trend_analysis" || op === "query_metric") {
    const isTrend = op === "trend_analysis";
    const expectedId = isTrend ? "trend_total:line" : "metric_by_campaign:hbar";
    ok(d.chart_choice?.source === (isTrend ? "llm" : "fallback") && d.chart_choice.id === expectedId, `${op}: draft có chart_choice mock`);
    ok(JSON.stringify(pub.chart_choice) === JSON.stringify(d.chart_choice), `${op}: giữ chart_choice khi publish`);
    ok(
      buildDashboard(d.evidence, d.chart_choice?.id).charts[0]?.id === expectedId &&
        buildDashboard(pub, pub.chart_choice?.id).charts[0]?.id === expectedId,
      `${op}: Analyst và Manager có cùng biểu đồ chính`,
    );
    const take = reportQuickTake(pub);
    ok(take?.value === formatMoneyFull(1_000_000_000), `${op}: Manager có kết luận nhanh từ bảng đã xuất bản`);
    if (take) {
      const conclusion = `Kết luận nhanh: ${take.before}${take.value}${take.after}`;
      const { summarySentences, sentences } = reportReaderSentences(pub.summary_text, conclusion);
      ok(
        summarySentences.length > 0 && sentences.length === summarySentences.length + 1 &&
          sentences[summarySentences.length] === conclusion && !summarySentences.includes(conclusion),
        `${op}: bộ đọc phát kết luận sau lời diễn giải và giữ nguyên các câu tô sáng`,
      );
    }
    if (pub.trend_table) {
      const displaySummary = formatSummaryMoney(pub.summary_text);
      ok(
        displaySummary.includes("630.000.000 → 730.000.000 → 1.000.000.000 VND") &&
          displaySummary.includes("FB Q4 Retarget: 250.000.000 → 280.000.000 → 300.000.000 VND"),
        "trend: phân cách mọi số tiền trong chuỗi, không kèm mã campaign",
      );
      ok(take?.after.includes(formatMoneyFull(730_000_000)) && take.after.includes("2026-09"), "trend: so kỳ có số liền trước");
      const { trend_table: table } = pub;
      const missing = reportQuickTake({ rows: [], trend_table: { ...table, totals: ["0", null, null] } });
      ok(missing?.value === formatMoneyFull(0) && missing.before.includes("2026-08") && missing.after === ".", "trend: bỏ kỳ thiếu và giữ số 0");
    }
  }
}
ok(reportQuickTake({ rows: [] }) === null, "không có số liệu: ẩn kết luận nhanh");
ok(reportReaderSentences("Chỉ có lời diễn giải.", null).sentences.length === 1, "bộ đọc không thêm phần kết luận rỗng");
ok(
  toSpeech("1 → 2 ← 1 VND") === "một lên hai xuống một đồng" &&
    toSpeech("1↑2↓1 VND") === "một lên hai xuống một đồng" &&
    toSpeech("1 ← – ← 2 VND") === "một xuống trống xuống hai đồng" &&
    toSpeech("1 → 2 lần") === "một sang hai lần" &&
    toSpeech("2026-08 → 2026-09 → 2026-10") ===
      ["2026-08", "2026-09", "2026-10"].map((period) => toSpeech(period)).join(" sang "),
  "bộ đọc chỉ dùng lên/xuống cho số tiền và dùng sang cho các tháng",
);
const rawMoneySummary = "Kỳ 2026-10, ROAS là 2,75. Chi phí là 1000000000 VND.";
ok(
  formatSummaryMoney(rawMoneySummary) === "Kỳ 2026-10, ROAS là 2,75. Chi phí là 1.000.000.000 VND." &&
    formatSummaryMoney("850.000 ₫ và 1234567.50 VND") === "850.000 ₫ và 1.234.567,50 VND" &&
    formatSummaryMoney("2026-08 → 2026-09\n1,5000 → 2,7500 lần\n1234 → – → -54321 VND") ===
      "2026-08 → 2026-09\n1,5000 → 2,7500 lần\n1.234 → – → -54.321 VND" &&
    formatSummaryMoney("1234 → không chạy → 5678 VND → không chạy") === "1.234 → không chạy → 5.678 VND → không chạy" &&
    reportReaderSentences(rawMoneySummary, null).sentences[1] === "Chi phí là 1000000000 VND." &&
    toSpeech("Chi phí là 1000000000 VND.") === toSpeech("Chi phí là 1.000.000.000 VND."),
  "lời diễn giải: phân cách hàng nghìn, giữ kỳ, ROAS và văn bản gốc của bộ đọc",
);
const trendPlan = engine.getPlan(all, engine.createTicket(mgr, { question: "Xu hướng chi phí quảng cáo" }).ticket.ticket_id);
ok(
  trendPlan.queries.map((q) => `${q.query_id}:${q.period}`).join(",") === "q_mkt_1:2026-08,q_mkt_2:2026-09,q_mkt_3:2026-10" &&
    trendPlan.queries[0].sql.includes("2026-08-01") && trendPlan.queries[0].sql.includes("2026-09-01"),
  "trend: 3 query theo kỳ tăng dần, SQL đúng ngày",
);
ok(formatMetricValue("300000000", "VND") === formatMoneyFull(300000000) && formatMetricValue("4.50", "ratio") === "4,5", "định dạng Decimal VND / ROAS");
ok(formatMetricValue(null, "ratio") === "–" && decimalNumber("abc") === null, "null / chuỗi hỏng → –");
ok(formatThreshold("gte", "250000000", "VND") === `≥ ${formatMoneyFull(250000000)}`, "ngưỡng filter");

// So sánh kỳ đơn domain: đọc như xu hướng 2 kỳ (trend_table), lời tất định bị khoá
ok(pickScenario("Chi phí quảng cáo tháng 10 so với tháng 9") === "compare-period-single", "1 domain: so với tháng 9 → compare-period-single");
ok(pickScenario("ROAS tháng 10 so với tháng 9 theo campaign") === "compare-period", "2 domain: vẫn → compare-period");
{
  const tid = engine.createTicket(mgr, { question: "Chi phí quảng cáo tháng 10 so với tháng 9" }).ticket.ticket_id;
  const p = engine.getPlan(mkt, tid);
  ok(
    p.domains.join() === "marketing" && p.queries.map((q) => `${q.query_id}:${q.period}`).join() === "q_mkt_1:2026-10,q_mkt_2:2026-09" &&
      p.queries[1].sql.includes("2026-09-01") && p.queries[1].sql.includes("2026-10-01"),
    "1 domain: 2 query Marketing theo kỳ, SQL kỳ 9 đúng ngày",
  );
  ok(p.operations.at(-1)?.op === "compare_period" && !p.operations.some((o) => o.op === "join"), "1 domain: op compare_period, không join");
  const d = engine.planDecision(mkt, tid, { action: "approve", revision: 1 }).draft_report!;
  ok(
    d.evidence.rows.length === 0 && !d.evidence.comparisons && d.evidence.trend_table?.periods.join() === "2026-09,2026-10" && d.evidence.checks.number === "pass" && reportSummaryMode(d) === "locked",
    "1 domain: draft có bảng 2 kỳ, lời bị khoá",
  );
  ok(d.evidence.domain_results.length === 2 && d.evidence.domain_results.every((r) => r.domain === "marketing"), "1 domain: 2 bảng thô Marketing");
  const copy = emptyResultCopy({ audience: "analyst", domains: p.domains, periods: p.queries.map((q) => q.period), compare: true });
  ok(copy.title.includes("chênh lệch") && copy.hint.includes("2026-09 và 2026-10") && !copy.hint.includes("chưa chạy"), "1 domain: câu trống nói rõ chưa tính chênh lệch");
  ok(emptyResultCopy({ audience: "analyst", domains: ["marketing", "sales"] }).hint.includes("chưa chạy"), "2 domain: câu trống giữ như cũ");
  ok(status(() => engine.reportDecision(mkt, tid, { action: "approve", revision: 1 })) === 200, "1 domain: approve lời gốc → published (ana_mkt đủ quyền)");
  const pub = engine.getTicket(mgr, tid).published_report!;
  ok(pub.rows.length === 0 && pub.trend_table?.totals.length === 2, "1 domain: Manager thấy số của cả 2 kỳ");
}

// Gate 2 ô lời diễn giải theo loại báo cáo × có / không có summary_text (issue #77)
{
  const mkView = (q: string) => {
    const tid = engine.createTicket(mgr, { question: q }).ticket.ticket_id;
    return { tid, v: engine.planDecision(all, tid, { action: "approve", revision: 1 }) };
  };
  const draftOf = (summary_text: string | null, deterministic: boolean, checks = { grain: "pass", number: "pass" } as const) =>
    ({
      summary_text,
      evidence: {
        plan_revision: 1,
        domain_results: [],
        rows: [],
        checks,
        ...(deterministic ? { metric_table: { metric: "ad_spend", period: "2026-10", unit: "VND", rows: [] } } : {}),
      },
    }) as unknown as Pick<DraftReport, "summary_text" | "evidence">;
  ok(reportSummaryMode(draftOf("lời", false)) === "editable", "mode: UC03 có lời → editable");
  ok(reportSummaryMode(draftOf(null, false)) === "required", "mode: UC03 null → required");
  ok(reportSummaryMode(draftOf("lời", true)) === "locked", "mode: INT-02 có lời → locked");
  ok(reportSummaryMode(draftOf(null, true)) === "unavailable", "mode: INT-02 null → unavailable");
  ok(canRegenerateReport({ grain: "pass", number: "skipped" }) && !canRegenerateReport({ grain: "pass", number: "fail" }) && !canRegenerateReport({ grain: "fail", number: "pass" }), "canRegenerateReport theo checks");

  // UC03 Number check fail: ô bắt buộc, Revise 409 bảo sửa lời, nhập tay → Approve → Manager thấy lời đã nhập
  const uc = mkView("ROAS [demo] number");
  ok(reportSummaryMode(uc.v.draft_report!) === "required" && !canApproveReport(uc.v, "") && canApproveReport(uc.v, "Lời tự viết"), "UC03 null: bắt buộc nhập, nhập rồi mới Approve được");
  const ucMissing = body(() => engine.reportDecision(all, uc.tid, { action: "approve", revision: 1 }));
  ok(ucMissing?.status === 422 && ucMissing.body.code === "invalid_request", "UC03 null: approve thiếu edited_summary → 422 invalid_request (như backend)");
  const ucRevise = body(() => engine.reportDecision(all, uc.tid, { action: "revise", revision: 1, report_revision: 1, feedback: "Viết ngắn gọn hơn" }));
  ok(ucRevise?.status === 409 && ucRevise.message.includes("edited_summary"), "UC03 null: Revise → 409 gợi ý sửa lời");
  const row = uc.v.draft_report!.evidence.rows.find((r) => r.flagged)!;
  const manual = `Reconciled ROAS của ${row.campaign_name} là ${String(row.reconciled_roas).replace(".", ",")} lần`;
  ok(status(() => engine.reportDecision(all, uc.tid, { action: "approve", revision: 1, report_revision: 1, edited_summary: manual })) === 200, "UC03 null: nhập lời tay → published");
  ok(engine.getTicket(mgr, uc.tid).published_report?.summary_text === manual, "UC03 null: Manager thấy đúng lời đã nhập");

  // INT-02 chưa có lời: không gõ / Approve được, Revise 409 chỉ gợi ý từ chối, Reject được
  ok(pickScenario("Tổng chi phí quảng cáo tháng 10 [demo] metric null") === "metric-no-summary", "[demo] metric null → metric-no-summary");
  const mn = mkView("Tổng chi phí quảng cáo tháng 10 [demo] metric null");
  const md = mn.v.draft_report!;
  ok(md.summary_text === null && isDeterministicReport(md.evidence) && reportSummaryMode(md) === "unavailable", "INT-02 null: draft có bảng, không lời → unavailable");
  ok(!canApproveReport(mn.v, "Lời bất kỳ") && !canRegenerateReport(md.evidence.checks), "INT-02 null: Approve tắt, không trình bày lại được");
  const mnEdited = body(() => engine.reportDecision(all, mn.tid, { action: "approve", revision: 1, edited_summary: "Chi phí quảng cáo kỳ 2026-10" }));
  ok(mnEdited?.status === 422 && mnEdited.body.code === "invalid_request", "INT-02 null: gửi lời tay → 422 (backend từ chối)");
  const mnRevise = body(() => engine.reportDecision(all, mn.tid, { action: "revise", revision: 1, report_revision: 1, feedback: "Viết ngắn gọn hơn" }));
  ok(mnRevise?.status === 409 && mnRevise.message.includes("từ chối") && !mnRevise.message.includes("edited_summary"), "INT-02 null: Revise → 409 chỉ gợi ý từ chối (PR #81)");
  ok(engine.reportDecision(all, mn.tid, { action: "reject", revision: 1, feedback: "Chưa có lời tự động" }).ticket.status === "rejected", "INT-02 null: Reject → rejected");

  // INT-02 có lời: khóa, Approve bản hiện tại không kèm edited_summary
  const mq = mkView("Tổng chi phí quảng cáo tháng 10/2026");
  ok(reportSummaryMode(mq.v.draft_report!) === "locked" && canApproveReport(mq.v, mq.v.draft_report!.summary_text!), "INT-02 có lời: locked, Approve bật");
  const mqRevise = body(() => engine.reportDecision(all, mq.tid, { action: "revise", revision: 1, report_revision: 1, feedback: "Viết ngắn gọn hơn" }));
  ok(mqRevise?.status === 422 && !!english(mqRevise.message)?.startsWith("The words here follow the numbers"), "INT-02 có lời: viết lại → 422, UI nói bằng tiếng Anh");
  ok(engine.getTicket(all, mq.tid).draft_report?.summary_text === mq.v.draft_report!.summary_text, "INT-02 có lời: viết lại không làm mất lời đúng");
}

// Xoá ticket (History /manager, chỉ mock): chỉ Manager chủ ticket; xoá xong biến khỏi danh sách của cả Analyst.
{
  const del = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" }).ticket.ticket_id;
  ok(status(() => engine.deleteTicket(all, del)) === 403, "xoá: Analyst → 403");
  ok(status(() => engine.deleteTicket({ ...mgr, id: "mgr_02" }, del)) === 404, "xoá: Manager khác → 404");
  ok(status(() => engine.deleteTicket(mgr, del)) === 200, "xoá: chủ ticket → OK");
  ok(!engine.listTickets(mgr).some((v) => v.ticket.ticket_id === del) && !engine.listTickets(all).some((v) => v.ticket.ticket_id === del), "xoá: mất khỏi danh sách Manager + Analyst");
  ok(status(() => engine.getTicket(mgr, del)) === 404, "xoá: đọc lại → 404");
}

// devPublish (demo 1 người / tự kiểm UI Manager): duyệt luôn 2 gate → Ready có lời + biểu đồ cho chat-div; câu cần hỏi lại thì không đổi.
{
  for (const q of ["ROAS tháng 10 so với tháng 9 theo campaign", "xu hướng ROAS 3 tháng gần nhất", "tổng chi phí quảng cáo tháng 10", uc03Question]) {
    const t = engine.createTicket(mgr, { question: q }).ticket.ticket_id;
    ok(engine.devPublish(t) === "published", `devPublish: ${q} → published`);
    const r = engine.getTicket(mgr, t).published_report;
    ok(!!r?.summary_text && buildDashboard(r).charts.length > 0, `devPublish: ${q} → có lời + ≥ 1 biểu đồ`);
  }
  const c = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" }).ticket.ticket_id;
  ok(engine.devPublish(c) === "needs_clarification", "devPublish: câu cần hỏi lại → giữ nguyên");
}

console.log(fails ? `\n${fails} lỗi` : "\nTất cả qua");
process.exit(fails ? 1 : 0);
