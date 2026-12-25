/** Ký tự kết thúc câu. */
const END = new Set([".", "!", "?", "…"]);
/** Ký tự đóng có thể đứng ngay sau dấu kết câu: `thấp."`, `(… 4,55).`, `”`. */
const CLOSERS = new Set(['"', "'", "”", "’", "»", ")", "]"]);
const OPEN = new Set(["(", "["]);
const CLOSE = new Set([")", "]"]);
const isSpace = (c: string | undefined) => c === undefined || /\s/.test(c);

/**
 * Tách đoạn văn tiếng Việt thành câu (hàm thuần): từng câu nối với biểu đồ nó nói tới.
 *
 * Cắt khi gặp xuống dòng, hoặc dấu `. ! ? …` (kèm dấu đóng ngoặc / ngoặc kép ngay sau) mà theo sau là khoảng trắng
 * hoặc hết chuỗi. Không cắt:
 * - trong số thập phân kiểu Việt ("6,5", "2,85 tỷ"): dấu phẩy không phải dấu kết câu; số dạng "2.5" cũng không,
 *   vì sau dấu chấm là chữ số chứ không phải khoảng trắng;
 * - trong ngoặc tròn / vuông: "(dưới 0,7 × 6,5 = 4,55. Xem bảng)" là một phần của câu ngoài;
 * - sau số thứ tự đầu dòng ("1. FB Q4…", "12. …"; 1–3 chữ số, đứng đầu dòng / đầu văn bản, theo sau là dấu cách):
 *   "1. FB Q4 Retarget có ROAS 6,0." là MỘT câu. ("1) …" vốn không bị cắt: ")" không phải dấu kết câu.)
 * Câu rỗng bị bỏ, mỗi câu đã trim. Mỗi câu là một đoạn con (đã trim) của `text`, theo thứ tự → tìm lại được bằng indexOf.
 *
 * splitSentences("Xếp hạng:\n1. A cao nhất.\n2. B thấp hơn.") → ["Xếp hạng:", "1. A cao nhất.", "2. B thấp hơn."]
 */
export function splitSentences(text: string | null | undefined): string[] {
  if (!text) return [];
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  const push = (end: number) => {
    const s = text.slice(start, end).trim();
    if (s) out.push(s);
    start = end;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\n") {
      push(i + 1);
      depth = 0;
      continue;
    }
    if (OPEN.has(c)) depth++;
    else if (CLOSE.has(c)) depth = Math.max(0, depth - 1);
    if (!END.has(c) || depth > 0) continue;
    // Số thứ tự đầu dòng: "1. …" — chỉ có (khoảng trắng +) 1–3 chữ số từ đầu dòng tới dấu chấm, sau đó là dấu cách.
    if (c === "." && (text[i + 1] === " " || text[i + 1] === "\t") && /^[ \t]*\d{1,3}$/.test(text.slice(text.lastIndexOf("\n", i - 1) + 1, i))) {
      continue;
    }
    // Gom dấu kết câu lặp ("?!", "...") và dấu đóng ngay sau.
    let j = i + 1;
    while (j < text.length && (END.has(text[j]) || CLOSERS.has(text[j]))) j++;
    if (!isSpace(text[j])) continue;
    push(j);
    i = j - 1;
  }
  push(text.length);
  return out;
}
