import { RATE_LIMITED_MESSAGE } from "./api-error";
import { bounds } from "./card-sql";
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
  [/^so với /i, "Compared with when?"],
  [/^(từ|so sánh) (tháng|tuần|quý|t|q) ?\d/i, "The whole range, or one against the other?"], // "t9 - t10", "t9 > t10"
  [/^(cao|thấp) nhất$/i, "Highest or lowest first?"],
  [/^(\d+ chiến dịch )?(cao|thấp) nhất$/i, "Which campaigns should be listed?"],
  [/^(tháng|quý|tuần|năm|\d{1,2}\/\d{4})/i, "Which period?"],
  [/kênh|^(chỉ lấy|không tính) /i, "Which channels should count?"],
  [/roas/i, "Which ROAS?"],
  [/chi phí|doanh thu/i, "Which metric?"],
];

/** "3/2026" chưa rõ loại kỳ (src/agents/bare_periods.py): mỗi nút 1 loại → hỏi đúng loại, không hỏi "Which period?". */
const UNIT: Record<string, string> = { tháng: "month", tuần: "week", quý: "quarter" };
function whichUnit(chips: string[]): string | undefined {
  const units = chips.map((x) => UNIT[x.split(" ")[0].toLowerCase()]);
  if (units.length < 2 || units.includes(undefined as never) || new Set(units).size < units.length) return undefined;
  const text = [units.slice(0, -1).join(", "), units.at(-1)].join(" or ");
  return `${text[0].toUpperCase()}${text.slice(1)}?`;
}

/** Câu cố định của backend → tiếng Anh như phần còn lại của UI Manager (Khuê 2026-12-23). Câu do LLM viết theo đúng câu
 *  hỏi thì giữ nguyên; nút cũng giữ nguyên vì bấm là gửi đúng chữ đó làm câu trả lời. */
const ENGLISH: Record<string, string> = {
  [GENERIC]: "Could you be more specific?",
  "Cung cấp kỳ chính, kèm năm.": "Which period? Please include the year.",
  "Bạn muốn xem kỳ nào?": "Which period?",
  "Yêu cầu nằm ngoài phạm vi phân tích hiện tại.": "MeshQuery can’t answer this from the marketing and sales data it has.",
  "Chỉ cộng / trừ được một số tiền vào một con số chi phí hoặc doanh thu của một kỳ.":
    "I can only add or subtract one amount, on one spend or revenue total, for one period.",
  "Doanh thu đối soát chưa lọc được theo kênh (dữ liệu Sales chưa gắn kênh quảng cáo). Bỏ điều kiện kênh để xem toàn bộ, hoặc hỏi doanh thu quy gán / ROAS đối soát theo kênh.":
    "The sales data has no channels, so reconciled revenue only comes as one total. Attributed revenue and reconciled ROAS do split by channel.",
  "SQL mẫu phải là một câu SELECT chỉ đọc.": "This plan tried to change data, so it was stopped. MeshQuery only reads.",
  "SQL mẫu Marketing chưa hỗ trợ loại trừ kênh.": "I can’t leave channels out of this one. Name the channels to keep instead.",
  "SQL mẫu Sales chưa hỗ trợ lọc độc lập theo kênh.": "The sales data has no channels, so I can’t filter it by channel.",
  // Lỗi của app, không phải của câu hỏi
  "Planner tạm thời lỗi, vui lòng thử lại.": "The AI didn’t answer. Try again.",
  "AI đang tạm ngưng vì hết hạn mức chi. Câu của bạn không sai: hãy báo người quản trị, rồi gửi lại sau.": "The AI is paused: its budget has run out. Your question is fine. Tell your admin, then send it again later.",
  "App đang chạy ở chế độ phát lại nên không gọi AI, mà câu này chưa có bản ghi.":
    "This app is in replay mode, so it can’t ask the AI, and this wording has no saved answer. Restart it with --llm-cache readwrite.",
  "Không dựng được kế hoạch truy vấn.": "The plan couldn’t be built. Try again.",
  "Không tạo lại được báo cáo, vui lòng thử lại.": "The report couldn’t be rewritten. Try again.",
  "Lời báo cáo này cố định theo số liệu nên không viết lại được; hãy nêu dữ liệu cần đổi (kỳ, kênh, chỉ số).":
    "The words here follow the numbers, so they can’t be rewritten. Ask for different data instead: period, channel or metric.",
  // Chủ shop hỏi trên file của mình: src/agents/own_data.py
  "File của shop chưa có tháng nào trọn từ ngày đầu đến ngày cuối, nên chưa hỏi đáp được. Xem mục Shop.":
    "Your files don’t hold one whole month yet, so there’s nothing to answer from. Open Shop to see what they show.",
  "File đơn không ghi đơn nào đến từ chiến dịch nào, nên chưa tính được doanh thu và ROAS đối soát. Hỏi chi phí, doanh thu quy gán hoặc ROAS báo cáo.":
    "Your order list doesn’t say which campaign an order came from, so reconciled revenue and ROAS can’t be worked out. Ask about ad spend, attributed revenue or reported ROAS.",
  "File đơn thiếu cột nên doanh thu đối soát chỉ là một khoảng, không phải 1 con số. Xem mục Shop, hoặc hỏi chi phí, doanh thu quy gán, ROAS báo cáo.":
    "Your order list is missing columns, so reconciled revenue is a range, not one number. Open Shop to see it, or ask about ad spend, attributed revenue or reported ROAS.",
  "Chưa có dữ liệu. Thả báo cáo quảng cáo và file đơn hàng vào trước.": "There’s no data yet. Add your files first.",
  "Không kết nối được backend": "Can’t reach MeshQuery. Try again in a moment.",
  [RATE_LIMITED_MESSAGE]: "Today’s AI calls are used up. Try again tomorrow.",
  "Ước lượng số dòng quét vượt ngưỡng cho phép.": "This plan reads too much data. Narrow the period or the channels.",
};
/** Câu có số / trạng thái thay đổi bên trong. */
const ENGLISH_LIKE: [RegExp, string][] = [
  [/^Đường tới AI đang kẹt xe, vui lòng thử lại sau (\d+) phút\.$/, "The road to the AI is jammed right now. Try again in $1 minutes."],
  [/^(Ticket đang ở |Ticket không còn |Kế hoạch đã đổi sang revision |Báo cáo đã đổi sang revision ).*$/s, "Someone already moved this ticket on. You’re looking at the latest version now."],
  [/^Đã làm rõ \d+ lần, .*$/s, "No answers left for this one. Ask it again as a new question."],
  [/^Ý bạn là: /, "Did you mean: "],
  // Từ chối có lý do: src/agents/refusals.py (chữ trong “ ” là chữ của Manager, giữ nguyên) + planner_channels.py
  [/^Chưa có số liệu cho (“.*”)\.$/s, "There’s no data for $1."],
  [/^Không có dữ liệu về (“.*”)\.$/s, "There’s no data about $1."],
  [/^Chưa tính được (“.*”): chỉ có chi phí, doanh thu và ROAS theo tuần, tháng hoặc quý\.$/s,
    "$1 can’t be worked out yet."],
  [/^Chỉ có số liệu, không có nguyên nhân \((“.*”)\)\.$/s, "There are only numbers here, not the reasons behind them ($1)."],
  [/^Chưa dự báo được \((“.*”)\): chỉ có số đã xảy ra\.$/s, "No forecasts here ($1), only numbers that already happened."],
  [/^Không mở dữ liệu khách hàng \((“.*”)\)\.$/s, "Customer data stays closed ($1)."],
  [/^Mỗi câu chỉ dùng 1 nhóm kênh cho mọi kỳ, mà câu này ghép (“.*”), (“.*”)\. Hãy hỏi thành 2 câu\.$/s,
    "One question uses the same channels for every period, but this one pairs $1 with $2. Ask them as two questions."],
  [/^Không tính được (“.*”): chỉ cộng .*$/s, "I can’t work out $1. I can only add or subtract one amount, on one spend or revenue total, for one period."],
  [/^Chưa tính được (“.*”) cho từng kênh: chỉ có .*$/s, "I can’t work out $1 for each channel, only spend, attributed revenue and ROAS over the whole period."],
  [/^Chưa xếp hạng được chiến dịch trong từng nhóm \((“.*”)\)\..*$/s, "I can’t rank campaigns inside each group ($1). Ask about one channel at a time."],
  [/^Khoảng cộng dồn tối đa (\d+) tháng\.$/, "I can add up $1 months at most. Ask for a shorter range."],
  [/^Khoảng cộng dồn tối đa (\d+) tuần\.$/, "I can add up $1 weeks at most. Ask for a shorter range."],
  [/^Câu này chỉ tính được trên đúng 1 tháng trọn vẹn, .*$/s, "This one works on one whole month at a time. Ask month by month."],
  [/^Câu này chỉ tính được trên đúng 1 tuần trọn vẹn, .*$/s, "This one works on one whole week at a time. Ask week by week."],
  [/^Dữ liệu hiện có từ (\S+) đến (\S+) — chọn kỳ nằm trong khoảng này\.$/, "The data runs from $1 to $2. Pick a period inside it."],
  [/^Ghi rõ khoảng từ 3 đến 12 tháng đầy đủ, liên tiếp\.$/, "A trend needs 3 to 12 whole months in a row."],
  [/^Ghi rõ khoảng từ 3 đến 12 tuần đầy đủ, liên tiếp(, ví dụ .*)?\.$/, "A trend needs 3 to 12 whole weeks in a row."],
  [/^Câu này không hỏi số liệu nào\.$/, "That doesn’t ask for any numbers."],
  [/^Chưa lọc riêng được kênh (.+?)\. Bỏ tên kênh để hỏi cả shop\.$/s, "I can’t single out $1 yet. Leave the channel out to ask about the whole shop."],
  [/^Chưa có dữ liệu kênh (.+?)\. Dữ liệu hiện có: (.+)\.$/s, "There’s no data for $1. The channels here are $2."],
];
/** Dưới mỗi lời từ chối: app trả lời được gì (Khuê 2026-12-14: từ chối thì phải nói luôn app có gì). */
export const CAN_ANSWER = "Ask about ad spend, revenue or ROAS, by campaign, channel, week or month.";
export const english = (message: string | null | undefined): string | undefined =>
  message ? (ENGLISH[message.trim()] ?? ENGLISH_LIKE.reduce((x, [vi, en]) => x.replace(vi, en), message.trim())) : undefined;

/** Những gì Manager đã trả lời, theo thứ tự. Bấm Yes được lưu là "Xác nhận: Ý bạn là: X?" → chỉ lấy X. */
export const answersOf = (view: Pick<TicketView, "clarifications">): string[] =>
  (view.clarifications ?? []).map((x) => x.replace(/^Xác nhận: (?:Ý bạn là: )?(.*?)\??$/s, "$1").trim()).filter(Boolean);

/** Câu để Manager bấm Tab rồi sửa: "Ý bạn là: X?" → X, còn lại là câu vừa hỏi. Đã trả lời mà chưa có đề xuất → không đưa:
 *  câu gốc thiếu mất câu trả lời đó. App đọc lại được X: tests/test_agents/test_proposal_reads_back.py. */
export function sentenceBack(view: TicketView | undefined): string | undefined {
  if (view?.ticket.status !== "needs_clarification" && view?.ticket.status !== "unsupported") return undefined;
  const meant = view.error?.proposal?.interpretation;
  if (meant) return meant.replace(/^Ý bạn là: |\?$/g, "");
  return view.clarifications?.length ? undefined : view.ticket.question;
}

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
/** Không ai nhớ "tuần 48" là ngày nào: nút tuần ghi thêm ngày. "Tuần 48/2026" → "23 – 29 Nov"; nút khác → undefined. */
export function weekDates(chip: string): string | undefined {
  const m = /^tuần (\d{1,2})\/(\d{4})(?: đến tuần (\d{1,2})\/(\d{4}))?$/i.exec(chip.trim());
  if (!m) return undefined;
  const from = bounds(`${m[2]}-W${m[1].padStart(2, "0")}`), to = bounds(`${m[4] ?? m[2]}-W${(m[3] ?? m[1]).padStart(2, "0")}`);
  if (!from || !to) return undefined;
  const [a, b] = [DAY.format(Date.parse(from[0])), DAY.format(Date.parse(to[1]) - 864e5)];
  return a.slice(-3) === b.slice(-3) ? `${a.slice(0, -4)} – ${b}` : `${a} – ${b}`;
}

export function askBack(error: ApiError | null | undefined): { ask: string | undefined; chips: string[] } {
  const all = error?.suggestions ?? [];
  // "Did you mean: … tháng 10/2026?" [Yes] [Tháng 10/2026]: 2 nút 1 nghĩa → chỉ giữ Yes (Khuê 2026-12-28).
  const meant = error?.proposal?.interpretation.toLowerCase();
  const chips = all.filter((x) => !isPrompt(x) && !(meant && /^tháng \d{1,2}\/\d{4}$/i.test(x) && new RegExp(`${x.toLowerCase()}(?!\\d)`).test(meant)));
  const prompts = all.filter(isPrompt);
  const message = error?.message;
  if (message !== GENERIC) return { ask: error?.proposal ? english(message) : [message, ...prompts].map(english).filter(Boolean).join(" ") || undefined, chips };
  if (prompts.length) return { ask: prompts.map(english).join(" "), chips };
  // "ROAS…" đứng cạnh "Chi phí…" là hỏi chỉ số, nên mọi nút phải khớp cùng 1 loại.
  const guess = whichUnit(chips) ?? BY_CHIPS.find(([re]) => chips.length > 0 && chips.every((x) => re.test(x)))?.[1];
  return { ask: guess ?? (chips.some((x) => /chi phí|doanh thu|roas/i.test(x)) ? "Which metric?" : english(message)), chips };
}
