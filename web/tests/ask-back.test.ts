/** App hỏi lại: câu hỏi phải nói rõ thiếu gì, và nút bấm phải là câu trả lời (mỗi lần bấm tốn 1 trong 3 lượt). */
import assert from "node:assert/strict";
import test from "node:test";
import { answersOf, askBack } from "../lib/ask-back";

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
    assert.deepEqual(askBack(err([x])), { ask: x, chips: [] });
});

test("chỉ có nút: câu hỏi chung chung được thay bằng câu hỏi đúng loại nút", () => {
  const cases: [string[], string][] = [
    [["Tháng 11/2026", "Tháng 10/2026"], "Bạn muốn xem kỳ nào?"],
    [["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."], "Bạn muốn xem loại ROAS nào?"],
    [["Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát."], "Bạn muốn xem chỉ số nào?"],
    [["Dùng chi phí quảng cáo.", "Dùng ROAS báo cáo."], "Bạn muốn xem chỉ số nào?"],
    [["Không tính Google", "Chỉ lấy Google", "Tất cả kênh"], "Bạn muốn tính những kênh nào?"],
  ];
  for (const [chips, ask] of cases) assert.deepEqual(askBack(err(chips)), { ask, chips });
  assert.deepEqual(askBack(err(["Gộp cả 2"])), { ask: GENERIC, chips: ["Gộp cả 2"] }); // không đoán bừa
});

test("backend đã hỏi rõ thì giữ nguyên câu của backend", () => {
  assert.deepEqual(askBack(err(["Tháng 10/2026"], "Bạn muốn xem kỳ nào?")), { ask: "Bạn muốn xem kỳ nào?", chips: ["Tháng 10/2026"] });
  const proposal = { interpretation: "Ý bạn là: ROAS đối soát tháng 10/2026?", slots: { metric: "reconciled_roas" } };
  const e = { ...err(["Cung cấp kỳ chính, kèm năm."], proposal.interpretation), proposal } as Parameters<typeof askBack>[0];
  assert.deepEqual(askBack(e), { ask: proposal.interpretation, chips: [] });
  assert.deepEqual(askBack(null), { ask: undefined, chips: [] });
});

test("câu đã trả lời: bấm Yes thì hiện điều đã xác nhận, câu tự gõ giữ nguyên", () => {
  const said = ["dạo này?", "Tháng 10/2026", "Xác nhận: Ý bạn là: ROAS đối soát tháng 10/2026?", " "];
  assert.deepEqual(answersOf({ clarifications: said }), ["dạo này?", "Tháng 10/2026", "ROAS đối soát tháng 10/2026"]);
  assert.deepEqual(answersOf({}), []);
});
