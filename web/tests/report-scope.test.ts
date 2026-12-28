import assert from "node:assert/strict";
import { test } from "node:test";
import { english } from "../lib/ask-back";
import type { DemoUser, ReportContext } from "../lib/contract";
import { engine, resetStore } from "../lib/mock/engine";
import { analystNote, analystNotice, rangeNote, rangeNotice, recheckNote, scopeLabel, sentence } from "../lib/report-scope";

const context = (x: Partial<ReportContext>): ReportContext => ({ channels: null, exclude_channels: null, changed_by_analyst: [], rechecked_at: null, ...x });
const mgr: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };

test("phạm vi kênh", () => {
  assert.equal(scopeLabel(context({ channels: ["tiktok"] })), "TikTok only");
  assert.equal(scopeLabel(context({ exclude_channels: ["google"] })), "without Google");
  assert.equal(scopeLabel(context({})), undefined);
  assert.equal(scopeLabel(null), undefined);
});

test("Analyst đã đổi gì", () => {
  assert.equal(analystNote(context({ channels: ["tiktok"] })), undefined); // Manager tự hỏi TikTok
  assert.equal(analystNote(context({ channels: ["tiktok"], exclude_channels: ["google"], changed_by_analyst: ["channels"] })), "narrowed to TikTok by the Analyst");
  assert.equal(analystNote(context({ exclude_channels: ["facebook"], changed_by_analyst: ["channels"] })), "set to leave out Facebook by the Analyst");
  assert.equal(analystNote(context({ changed_by_analyst: ["channels"] })), "widened to all channels by the Analyst");
  assert.equal(analystNote(context({ changed_by_analyst: ["period"] })), "the period changed by the Analyst");
  assert.equal(analystNote(context({ changed_by_analyst: ["period", "ranking"] })), "the period and the ranking changed by the Analyst"); // "top 5 tốn nhất" → "3 cái ít nhất"
  assert.equal(analystNote(context({ channels: ["tiktok"], changed_by_analyst: ["channels", "period", "metric"] })), "narrowed to TikTok by the Analyst, who also changed the period and the metric");
});

test("thông báo cho Manager: Analyst đổi gì, app đọc câu hỏi ra phạm vi nào lúc đầu", () => {
  const notice = (x: Partial<ReportContext>) => { const n = analystNotice(context(x)); return n && [n.what, n.before]; };
  const only = { channels: ["tiktok"], changed_by_analyst: ["channels"] } satisfies Partial<ReportContext>;
  // Đúng ca của Khuê 2026-12-25: hỏi "trừ kênh gg", nhận báo cáo chỉ có TikTok.
  assert.deepEqual(notice({ ...only, exclude_channels: ["google"], asked_channels: null, asked_exclude_channels: ["google"] }),
    ["The Analyst narrowed this to TikTok.", "Your question was first read as all channels except Google."]);
  assert.deepEqual(notice({ ...only, asked_channels: null, asked_exclude_channels: null }), ["The Analyst narrowed this to TikTok.", "Your question was first read as all channels."]);
  // Đổi hẳn kênh thì không được nói "narrowed".
  assert.deepEqual(notice({ ...only, asked_channels: ["facebook"], asked_exclude_channels: null }), ["The Analyst switched this to TikTok.", "Your question was first read as Facebook only."]);
  assert.equal(analystNote(context({ ...only, asked_channels: null, asked_exclude_channels: ["tiktok"] })), "switched to TikTok by the Analyst");
  assert.deepEqual(notice({ exclude_channels: ["google"], changed_by_analyst: ["channels"], asked_channels: null, asked_exclude_channels: null }), ["The Analyst left out Google.", "Your question was first read as all channels."]);
  assert.deepEqual(notice({ changed_by_analyst: ["channels", "period"], asked_channels: ["tiktok"] }), ["The Analyst widened this to all channels, and changed the period.", "Your question was first read as TikTok only."]);
  assert.deepEqual(notice({ changed_by_analyst: ["period"], asked_channels: null }), ["The Analyst changed the period.", undefined]);
  assert.deepEqual(notice(only), ["The Analyst narrowed this to TikTok.", undefined]); // backend cũ chưa gửi phạm vi lúc đầu
  assert.equal(notice({ channels: ["tiktok"], asked_channels: ["tiktok"] }), undefined); // Manager tự hỏi TikTok
  assert.equal(analystNotice(null), undefined);
});

test("vừa chạy lại hay chạy lại lúc nào", () => {
  const at = new Date(2026, 11, 24, 17, 5);
  const c = context({ rechecked_at: at.toISOString() });
  assert.equal(recheckNote(c, at.getTime() + 60_000), "rechecked just now, same numbers");
  assert.equal(recheckNote(c, at.getTime() + 3_600_000), "rechecked at 17:05, same numbers");
  assert.equal(recheckNote(context({})), undefined);
  assert.equal(sentence([undefined, recheckNote(c, at.getTime()), "approved by ana_all"]), "Rechecked just now, same numbers · approved by ana_all");
  assert.equal(sentence([undefined]), "");
});

test("khoảng hỏi dài hơn 1 báo cáo: nói phần nào bị cắt", () => {
  const c = context({ asked_range: { start: "2026-08-01", end: "2026-12-01", grain: "week", periods: 17, kept: 12 } });
  const notice = rangeNotice(c)!;
  assert.equal(notice.what, "Only the latest 12 weeks are here.");
  assert.match(notice.before, /^You asked for 1 Aug – 30 Nov 2026, which is 17 full weeks, and one report holds 12\./);
  assert.equal(rangeNote(c), "latest 12 of the 17 weeks asked for");
  assert.match(rangeNotice(context({ asked_range: { start: "2025-11-01", end: "2027-01-01", grain: "month", periods: 14, kept: 12 } }))!.before, /1 Nov 2025 – 31 Dec 2026/);
  for (const x of [context({}), null, undefined]) assert.deepEqual([rangeNotice(x), rangeNote(x)], [undefined, undefined]);
});

test("lời lỗi của backend sang tiếng Anh", () => {
  assert.equal(english("Đường tới AI đang kẹt xe, vui lòng thử lại sau 2 phút."), "The road to the AI is jammed right now. Try again in 2 minutes.");
  for (const x of ["Ticket đang ở published, không ở Gate 1", "Kế hoạch đã đổi sang revision 2, hãy tải lại trước khi duyệt"]) assert.match(english(x)!, /^Someone already moved this ticket on\./);
  assert.equal(english("Ý bạn là: ROAS đối soát tháng 10/2026?"), "Did you mean: ROAS đối soát tháng 10/2026?");
});

test("mock: câu đã duyệt hỏi lại thì có ngay, câu khác chữ thì không", () => {
  resetStore();
  const ask = (question: string) => engine.createTicket(mgr, { question });
  const Q = "Chi phí quảng cáo tháng 10/2026 theo từng campaign";
  const first = ask(Q);
  assert.equal(first.ticket.status, "awaiting_plan_approval");
  engine.devPublish(first.ticket.ticket_id);
  const again = ask(`  ${Q.toUpperCase()}`);
  assert.equal(again.ticket.status, "published");
  assert.ok(again.report_context?.rechecked_at);
  assert.deepEqual(again.published_report?.rows, engine.getTicket(mgr, first.ticket.ticket_id).published_report?.rows);
  assert.equal(engine.getTicket(mgr, first.ticket.ticket_id).report_context?.rechecked_at, null);
  assert.equal(ask(`${Q} nhé`).ticket.status, "awaiting_plan_approval");
});
