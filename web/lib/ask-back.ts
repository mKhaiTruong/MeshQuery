import { RATE_LIMITED_MESSAGE } from "./api-error";
import type { ApiError, TicketView } from "./contract";

/**
 * Câu app hỏi lại + các nút trả lời, tách từ `Error` của ticket needs_clarification.
 *
 * Backend thật có 2 chỗ không hiện thẳng ra được (thử 2026-12-23):
 * - `message` thường chỉ là câu chung chung GENERIC, không nói thiếu gì;
 * - `suggestions` do LLM viết thường là chính câu hỏi ("Vui lòng cho biết kỳ…"). Để thành nút thì bấm vào là gửi câu hỏi
 *   đó đi làm câu trả lời, mất 1 trong 3 lượt.
 */
const GENERIC = "Cần làm rõ yêu cầu phân tích."; // CLARIFICATION_MESSAGE trong src/agents/plan_builder.py

/** Gợi ý là câu hỏi / lời nhắc, không phải câu trả lời bấm được. */
const isPrompt = (x: string) => /\?\s*$|^(bạn|xin|hãy|vui lòng|cung cấp|cho biết|ghi rõ|làm rõ|nêu|xác nhận|xác định|chọn|thu hẹp|dữ liệu hiện có) /i.test(x.trim());

/** Message chung chung mà chỉ có nút: đoán câu hỏi theo nội dung nút. */
const BY_CHIPS: [RegExp, string][] = [
  [/^(tháng|quý|tuần|năm|\d{1,2}\/\d{4})/i, "Which period?"],
  [/kênh|^(chỉ lấy|không tính) /i, "Which channels should count?"],
  [/roas/i, "Which ROAS?"],
  [/chi phí|doanh thu/i, "Which metric?"],
];

/** Câu cố định của backend → tiếng Anh như phần còn lại của UI Manager (Khuê 2026-12-23). Câu do LLM viết theo đúng câu
 *  hỏi thì giữ nguyên; nút cũng giữ nguyên vì bấm là gửi đúng chữ đó làm câu trả lời. */
const ENGLISH: Record<string, string> = {
  [GENERIC]: "Could you be more specific?",
  "Cung cấp kỳ chính, kèm năm.": "Which period? Please include the year.",
  "Bạn muốn xem kỳ nào?": "Which period?",
  "Yêu cầu nằm ngoài phạm vi phân tích hiện tại.": "MeshQuery can’t answer this from the marketing and sales data it has.",
  // Lỗi của app, không phải của câu hỏi
  "Planner tạm thời lỗi, vui lòng thử lại.": "The AI didn’t answer. Try again.",
  "Không dựng được kế hoạch truy vấn.": "The plan couldn’t be built. Try again.",
  "Không tạo lại được báo cáo, vui lòng thử lại.": "The report couldn’t be rewritten. Try again.",
  "Lời báo cáo này cố định theo số liệu nên không viết lại được; hãy nêu dữ liệu cần đổi (kỳ, kênh, chỉ số).":
    "The words here follow the numbers, so they can’t be rewritten. Ask for different data instead: period, channel or metric.",
  "Không kết nối được backend": "Can’t reach MeshQuery. Try again in a moment.",
  [RATE_LIMITED_MESSAGE]: "Today’s AI calls are used up. Try again tomorrow.",
};
export const english = (message: string | null | undefined): string | undefined =>
  message ? (ENGLISH[message.trim()] ?? message.replace(/^Ý bạn là: /, "Did you mean: ")) : undefined;

/** Những gì Manager đã trả lời, theo thứ tự. Bấm Yes được lưu là "Xác nhận: Ý bạn là: X?" → chỉ lấy X. */
export const answersOf = (view: Pick<TicketView, "clarifications">): string[] =>
  (view.clarifications ?? []).map((x) => x.replace(/^Xác nhận: (?:Ý bạn là: )?(.*?)\??$/s, "$1").trim()).filter(Boolean);

export function askBack(error: ApiError | null | undefined): { ask: string | undefined; chips: string[] } {
  const all = error?.suggestions ?? [];
  const chips = all.filter((x) => !isPrompt(x));
  const prompts = all.filter(isPrompt);
  const message = error?.message;
  if (message !== GENERIC) return { ask: error?.proposal ? english(message) : [message, ...prompts].map(english).filter(Boolean).join(" ") || undefined, chips };
  if (prompts.length) return { ask: prompts.map(english).join(" "), chips };
  // "ROAS…" đứng cạnh "Chi phí…" là hỏi chỉ số, nên mọi nút phải khớp cùng 1 loại.
  const guess = BY_CHIPS.find(([re]) => chips.length > 0 && chips.every((x) => re.test(x)))?.[1];
  return { ask: guess ?? (chips.some((x) => /chi phí|doanh thu|roas/i.test(x)) ? "Which metric?" : english(message)), chips };
}
