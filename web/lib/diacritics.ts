// Câu tiếng Việt không dấu: model nhỏ đọc kém hơn hẳn (docs/KNOWN_LIMITATIONS.md #1) → UI nhắc người dùng gõ có dấu.
// Chỉ nhắc, không chặn: câu không dấu vẫn gửi được.

const VI_MARKS = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i;
const MIN_WORDS = 4; // "ROAS T10" quá ngắn để kết luận

/** True khi câu có ≥ 4 từ chữ cái mà không có ký tự tiếng Việt có dấu nào ("roas bao cao google thang 8"). */
export function looksUnaccented(text: string): boolean {
  const nfc = text.normalize("NFC");
  const words = nfc.match(/\p{L}{2,}/gu) ?? [];
  return words.length >= MIN_WORDS && !VI_MARKS.test(nfc);
}
