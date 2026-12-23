/**
 * Kiểm đầu vào của mock engine (hàm thuần, không đụng store): lỗi API, chữ Manager / Analyst gõ, số trong lời đã sửa.
 */
import type { ApiError, DraftReport } from "../contract";
import { ApiRequestError, VALIDATION_CODE, formatValidationDetail } from "../api-error";

export function err(status: number, code: string, message: string, extra?: Partial<ApiError>): never {
  throw new ApiRequestError(status, { code, message, ...extra });
}

/**
 * Như Pydantic của backend (LLM10 + LLM01): quá dài hoặc có ký tự ẩn / điều khiển (Unicode Cf/Cc trừ tab,
 * xuống dòng) → 422 trước mọi bước khác. Message dựng bằng chính formatter của httpApi để 2 chế độ hiện giống nhau.
 */
const HIDDEN_CHAR = /[\p{Cc}\p{Cf}]/u;
const ALLOWED_CONTROL = new Set(["\t", "\n", "\r"]);

export function validateText(field: string, value: string | null | undefined, max: number) {
  if (value == null) return;
  if (value.length > max) {
    err(422, VALIDATION_CODE, formatValidationDetail([{ type: "string_too_long", loc: ["body", field], ctx: { max_length: max } }])!);
  }
  const bad = [...value].find((c) => !ALLOWED_CONTROL.has(c) && HIDDEN_CHAR.test(c));
  if (bad) {
    const code = bad.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0");
    const msg = `Value error, Văn bản chứa ký tự ẩn / điều khiển không được phép (U+${code})`;
    err(422, VALIDATION_CODE, formatValidationDetail([{ type: "value_error", loc: ["body", field], msg }])!);
  }
}

/** Chuẩn hóa số trong lời: "2,6" / "2.60" / "1.234.000" (VND) → "2.6" / "1234000". */
function numbersIn(text: string): string[] {
  return (text.match(/\d+(?:[.,]\d+)*/g) ?? []).map((raw) => {
    const thousands = /^\d{1,3}([.,]\d{3})+$/.test(raw) && (raw.match(/[.,]/g) ?? []).length > 1;
    const n = Number(thousands ? raw.replace(/[.,]/g, "") : raw.replace(",", "."));
    return Number.isFinite(n) ? String(n) : raw;
  });
}

/**
 * Bản rút gọn của grounding Gate 2 (backend PR #48 / #50): mọi số trong `edited_summary` phải có trong lời gốc,
 * kỳ, hoặc một ô số của evidence (kể cả làm tròn 1–2 chữ số). Lệch → 422 `invalid_request`, ticket không đổi.
 * Backend kiểm chặt hơn (theo campaign / metric / kỳ); mock chỉ đủ để demo luồng lỗi trên UI.
 */
export function checkEditedSummaryGrounding(d: DraftReport, edited: string) {
  // INT-02 (PR #58, #64–#66): lời render tất định → chỉ nhận đúng y bản render (bỏ khoảng trắng 2 đầu).
  if (d.evidence.metric_table || d.evidence.trend_table) {
    if (edited.trim() !== (d.summary_text ?? "").trim())
      err(422, "invalid_request", "Lời tóm tắt đã sửa phải đúng bản lời hệ thống render từ bảng số");
    return;
  }
  const allowed = new Set<string>(numbersIn(d.summary_text ?? ""));
  const addNum = (v: unknown) => {
    if (typeof v !== "number" || !Number.isFinite(v)) return;
    for (const s of [String(v), v.toFixed(1), v.toFixed(2), String(Math.round(v))]) allowed.add(String(Number(s)));
  };
  for (const r of d.evidence.rows) {
    numbersIn(r.period).forEach((s) => allowed.add(s));
    Object.values(r).forEach(addNum);
  }
  for (const c of d.evidence.comparisons ?? []) Object.values(c).forEach(addNum);
  for (const [period, t] of Object.entries(d.evidence.thresholds ?? {})) {
    numbersIn(period).forEach((s) => allowed.add(s));
    Object.values(t).forEach(addNum);
  }
  for (const res of d.evidence.domain_results) res.rows.flat().forEach(addNum);
  const bad = numbersIn(edited).filter((s) => !allowed.has(s));
  if (bad.length)
    err(422, "invalid_request", `Số ${[...new Set(bad)].join(", ")} trong lời tóm tắt đã sửa không có trong số liệu báo cáo`);
}
