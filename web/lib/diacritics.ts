// Câu tiếng Việt không dấu: model nhỏ đọc kém hơn hẳn (docs/KNOWN_LIMITATIONS.md #1) → UI nhắc người dùng gõ có dấu.
// Chỉ nhắc, không chặn: câu không dấu vẫn gửi được.

const VI_MARKS = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i;
const MIN_WORDS = 4; // "ROAS T10" quá ngắn để kết luận

// Số đo thật, không làm tròn lên cho "doạ": baseline live @de0e49a (AR12 + HO1, 2026-12-15) có dấu 276/276 = 100%,
// không dấu 146/150 = 97.3% → giảm ~3 điểm %. Model chính gpt-4o-mini (cascade gpt-4.1-mini khi nó hỏi lại).
// Đổi model / đo lại → sửa 2 hằng này + docs/KNOWN_LIMITATIONS.md #1.
export const UNACCENTED_ACCURACY_DROP_PCT = 3;
export const CURRENT_MODEL_LABEL = "gpt-4o-mini";

/** True khi câu có ≥ 4 từ chữ cái mà không có ký tự tiếng Việt có dấu nào ("roas bao cao google thang 8"). */
export function looksUnaccented(text: string): boolean {
  const nfc = text.normalize("NFC");
  const words = nfc.match(/\p{L}{2,}/gu) ?? [];
  return words.length >= MIN_WORDS && !VI_MARKS.test(nfc);
}
