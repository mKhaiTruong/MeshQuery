// Câu tiếng Việt không dấu: model đọc ngang câu có dấu (bench eval/codau_vs_khongdau), nhưng vài luật của app đọc
// câu có dấu chắc hơn (docs/KNOWN_LIMITATIONS.md #1) → UI nhắc nhẹ, không nêu con số.
// Chỉ nhắc, không chặn: câu không dấu vẫn gửi được.

const VI_MARKS = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i;
const MIN_WORDS = 4; // "ROAS T10" quá ngắn để kết luận


/** True khi câu có ≥ 4 từ chữ cái mà không có ký tự tiếng Việt có dấu nào ("roas bao cao google thang 8"). */
export function looksUnaccented(text: string): boolean {
  const nfc = text.normalize("NFC");
  const words = nfc.match(/\p{L}{2,}/gu) ?? [];
  return words.length >= MIN_WORDS && !VI_MARKS.test(nfc);
}
