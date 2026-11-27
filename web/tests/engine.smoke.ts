/**
 * Smoke test mock engine (chạy: npx tsx tests/engine.smoke.ts).
 * Kiểm luồng chính UC03 + các nhánh lỗi theo docs/frontend/contract/mocks/README.md.
 */
import { engine, pickScenario } from "../lib/mock/engine";
import { ApiRequestError, RATE_LIMITED_MESSAGE, formatValidationDetail, toApiError } from "../lib/api-error";
import type { DemoUser } from "../lib/contract";
import { channelScope } from "../lib/ticket-selectors";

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
const v1 = engine.createTicket(mgr, { question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" });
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
const v3 = engine.reportDecision(all, id, { action: "approve", revision: 1, edited_summary: "Lời đã sửa" });
ok(v3.ticket.status === "published", "Gate 2 approve → published");
const mv = engine.getTicket(mgr, id);
ok(mv.published_report?.summary_text === "Lời đã sửa" && mv.plan === null && mv.draft_report === null, "manager thấy PublishedReport, không plan/draft");
ok(mv.published_report!.sources.length === 2, "PublishedReport có 2 nguồn");

// Clarify
const c = engine.createTicket(mgr, { question: "ROAS dạo này thế nào?" });
ok(c.ticket.status === "needs_clarification" && c.error?.suggestions?.length === 2, "clarify → 2 chip");
ok(status(() => engine.clarify(mgr, c.ticket.ticket_id, { choice: "abc" })) === 422, "choice ngoài danh sách → 422");
ok(engine.clarify(mgr, c.ticket.ticket_id, { choice: "Tháng 10/2026" }).ticket.status === "awaiting_plan_approval", "chọn chip → awaiting_plan_approval");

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

console.log(fails ? `\n${fails} lỗi` : "\nTất cả qua");
process.exit(fails ? 1 : 0);
