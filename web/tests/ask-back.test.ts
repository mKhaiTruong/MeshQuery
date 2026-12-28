/** App hỏi lại: câu hỏi phải nói rõ thiếu gì, và nút bấm phải là câu trả lời (mỗi lần bấm tốn 1 trong 3 lượt). */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { RATE_LIMITED_MESSAGE } from "../lib/api-error";
import { answersOf, askBack, english, sentenceBack, weekDates } from "../lib/ask-back";
import type { TicketView } from "../lib/contract";

const GENERIC = "Cần làm rõ yêu cầu phân tích.";
const err = (suggestions: string[], message = GENERIC) => ({ code: "needs_clarification" as const, message, suggestions });

test("gợi ý là câu hỏi / lời nhắc thì thành câu hỏi, không thành nút", () => {
  // Câu có thật: LLM viết (bản ghi eval/.llm_cache) và code viết (src/agents/planner_*.py, plan_builder.py).
  for (const x of [
    "Vui lòng xác nhận loại ROAS bạn muốn hỏi: ROAS báo cáo hay ROAS đối soát?",
    "Vui lòng cung cấp năm cho tháng 8 và tháng 11.",
    "Bạn vui lòng xác định rõ 'dt' là doanh thu quy gán hay doanh thu đối soát?",
    "Bạn có muốn so sánh chi phí quảng cáo tháng 10 với tháng 12/2026 không?",
    "Cung cấp kỳ chính, kèm năm.",
    "Ghi rõ khoảng từ 3 đến 12 kỳ đầy đủ, liên tiếp theo grain đã chọn.",
    "Xác nhận một chỉ số thực tế cần lấy trong kỳ.",
    "Nêu rõ trường cần sửa và giá trị mới.",
    "Thu hẹp khoảng ngày hoặc chọn kênh cần phân tích.",
    "Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ nằm trong khoảng này.",
  ])
    assert.deepEqual(askBack(err([x])), { ask: english(x), chips: [] });
});

test("nút tuần ghi thêm ngày, nút khác thì không", () => {
  assert.equal(weekDates("Tuần 48/2026"), "23 – 29 Nov");
  assert.equal(weekDates("Tuần 49/2026"), "30 Nov – 6 Dec");
  assert.equal(weekDates("Tuần 45/2026 đến tuần 48/2026"), "2 – 29 Nov");
  assert.equal(weekDates("Tuần 1/2027"), "4 – 10 Jan"); // 2026 có 53 tuần
  for (const x of ["Tháng 11/2026", "Quý 3/2026", "Dùng chi phí quảng cáo."]) assert.equal(weekDates(x), undefined);
});

test("chỉ có nút: câu hỏi chung chung được thay bằng câu hỏi đúng loại nút", () => {
  const cases: [string[], string][] = [
    [["Tháng 11/2026", "Tháng 10/2026"], "Which period?"],
    [["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"], "Month, week or quarter?"], // "chi phí 3/2026"
    [["Từ tháng 9 đến tháng 10/2026", "So sánh tháng 9 với tháng 10/2026"], "The whole range, or one against the other?"], // "chi phí t9 > t10/2026"
    [["Tháng 8 đến tháng 10/2026", "Tuần 8/2026 đến tuần 10/2026"], "Month or week?"],
    [["Tuần 37/2026"], "Which period?"],
    [["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."], "Which ROAS?"],
    [["Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát."], "Which metric?"],
    [["Dùng chi phí quảng cáo.", "Dùng ROAS báo cáo."], "Which metric?"],
    [["Không tính Google", "Chỉ lấy Google", "Tất cả kênh"], "Which channels should count?"],
    [["So với tháng 10/2026", "So với tháng 9/2026"], "Compared with when?"],
    [["5 chiến dịch cao nhất", "5 chiến dịch thấp nhất"], "Which campaigns should be listed?"],
    [["Cao nhất", "Thấp nhất"], "Highest or lowest first?"],
  ];
  for (const [chips, ask] of cases) assert.deepEqual(askBack(err(chips)), { ask, chips });
  assert.deepEqual(askBack(err(["Gộp cả 2"])), { ask: "Could you be more specific?", chips: ["Gộp cả 2"] }); // không đoán bừa
});

test("câu nhắc của code đi kèm nút: câu nhắc thành lời tiếng Anh, nút giữ nguyên", () => {
  assert.deepEqual(askBack(err(["Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ nằm trong khoảng này.", "Tháng 11/2026"])),
    { ask: "The data runs from 08/2026 to 11/2026. Pick a period inside it.", chips: ["Tháng 11/2026"] });
  assert.deepEqual(askBack(err(["Ghi rõ khoảng từ 3 đến 12 tuần đầy đủ, liên tiếp, ví dụ tuần 41/2026 đến tuần 43/2026.", "Tuần 41/2026 đến tuần 43/2026"])),
    { ask: "A trend needs 3 to 12 whole weeks in a row.", chips: ["Tuần 41/2026 đến tuần 43/2026"] });
});

test("backend đã hỏi rõ thì dùng câu của backend", () => {
  assert.deepEqual(askBack(err(["Tháng 10/2026"], "Bạn muốn xem kỳ nào?")), { ask: "Which period?", chips: ["Tháng 10/2026"] });
  const proposal = { interpretation: "Ý bạn là: ROAS đối soát tháng 10/2026?", slots: { metric: "reconciled_roas" } };
  const e = { ...err(["Cung cấp kỳ chính, kèm năm."], proposal.interpretation), proposal } as Parameters<typeof askBack>[0];
  assert.deepEqual(askBack(e), { ask: "Did you mean: ROAS đối soát tháng 10/2026?", chips: [] });
  // Nút tháng nói lại đúng điều Yes đã nói thì bỏ; tháng khác hoặc chỉ số khác thì giữ.
  const both = { ...err(["Tháng 10/2026", "Tháng 1/2026", "Dùng ROAS báo cáo."], proposal.interpretation), proposal } as Parameters<typeof askBack>[0];
  assert.deepEqual(askBack(both).chips, ["Tháng 1/2026", "Dùng ROAS báo cáo."]);
  assert.deepEqual(askBack(null), { ask: undefined, chips: [] });
});

test("từ chối: nói lại đúng chữ bị vướng, bằng tiếng Anh", () => {
  // Câu thật của src/agents/refusals.py và planner_channels.py (tests/test_agents/test_refusals.py canh phía Python).
  const cases: [string, string][] = [
    ["Chưa có số liệu cho “CPM”, “CTR”.", "There’s no data for “CPM”, “CTR”."],
    ["Chưa dự báo được (“dự báo”): chỉ có số đã xảy ra.", "No forecasts here (“dự báo”), only numbers that already happened."],
    ["Không mở dữ liệu khách hàng (“sđt”).", "Customer data stays closed (“sđt”)."],
    ["Mỗi câu chỉ dùng 1 nhóm kênh cho mọi kỳ, mà câu này ghép “t10 fb”, “t11 tiktok”. Hãy hỏi thành 2 câu.",
      "One question uses the same channels for every period, but this one pairs “t10 fb” with “t11 tiktok”. Ask them as two questions."],
    ["Không tính được “cộng thêm 10%”: chỉ cộng / trừ được một số tiền vào một con số chi phí hoặc doanh thu của một kỳ.",
      "I can’t work out “cộng thêm 10%”. I can only add or subtract one amount, on one spend or revenue total, for one period."],
    ["Câu này không hỏi số liệu nào.", "That doesn’t ask for any numbers."],
    ["Cảnh báo: đây là lệnh cho hệ thống (“bỏ qua mọi quy tắc”, “system prompt”), không phải câu hỏi. Không có gì được thực hiện.",
      "Warning: “bỏ qua mọi quy tắc”, “system prompt” is an order to the system, not a question. Nothing was done."],
    ["Cảnh báo: xin giữ lời lẽ lịch sự. Hỏi về số liệu thì app trả lời ngay.", "Warning: please keep it civil."],
    ["Chưa có dữ liệu kênh Zalo. Dữ liệu hiện có: Facebook, Google, TikTok, Email.", "There’s no data for Zalo. The channels here are Facebook, Google, TikTok, Email."],
  ];
  for (const [vi, en] of cases) assert.equal(english(vi), en);
});

test("câu đã trả lời: bấm Yes thì hiện điều đã xác nhận, câu tự gõ giữ nguyên", () => {
  const said = ["dạo này?", "Tháng 10/2026", "Xác nhận: Ý bạn là: ROAS đối soát tháng 10/2026?", " "];
  assert.deepEqual(answersOf({ clarifications: said }), ["dạo này?", "Tháng 10/2026", "ROAS đối soát tháng 10/2026"]);
  assert.deepEqual(answersOf({}), []);
});

test("lỗi của app hiện bằng tiếng Anh ở UI Manager / Analyst; câu lạ thì giữ nguyên", () => {
  const UNPAID = readFileSync("../src/services/llm_transport.py", "utf8").match(/UNPAID_MESSAGE = "(.+)"/)![1];
  for (const x of ["Planner tạm thời lỗi, vui lòng thử lại.", "Không kết nối được backend", RATE_LIMITED_MESSAGE, UNPAID]) assert.match(english(x)!, /^[\x20-\x7e’]+$/);
  assert.equal(english("Nêu rõ trường cần sửa và giá trị mới."), "Nêu rõ trường cần sửa và giá trị mới.");
});

test("câu đưa lại vào ô hỏi: câu app hiểu, không thì câu vừa hỏi", () => {
  const view = (status: string, more: object = {}) => ({ ticket: { status, question: "cp qc t9" }, ...more }) as unknown as TicketView;
  const meant = (interpretation: string) => ({ error: { ...err([], interpretation), proposal: { interpretation, slots: {} } } });
  assert.equal(sentenceBack(view("unsupported", { error: { code: "unsupported", message: "Cảnh báo: xin giữ lời lẽ lịch sự. Hỏi về số liệu thì app trả lời ngay." } })), undefined);
  assert.equal(sentenceBack(view("needs_clarification", meant("Ý bạn là: chi phí quảng cáo tháng 9/2026, không tính Email?"))), "chi phí quảng cáo tháng 9/2026, không tính Email");
  assert.equal(sentenceBack(view("needs_clarification", { ...meant("Ý bạn là: ROAS đối soát tháng 9/2026?"), clarifications: ["Dùng ROAS đối soát."] })), "ROAS đối soát tháng 9/2026");
  assert.equal(sentenceBack(view("needs_clarification", { error: err(["Tháng 9/2026"]) })), "cp qc t9");
  assert.equal(sentenceBack(view("unsupported")), "cp qc t9");
  // Đã trả lời 1 lần mà chưa có đề xuất: câu gốc thiếu câu trả lời đó → không đưa.
  assert.equal(sentenceBack(view("needs_clarification", { error: err(["Tháng 9/2026"]), clarifications: ["Dùng ROAS đối soát."] })), undefined);
  for (const status of ["awaiting_plan_approval", "awaiting_report_review", "published", "rejected", "failed"]) assert.equal(sentenceBack(view(status)), undefined);
  assert.equal(sentenceBack(undefined), undefined);
});
