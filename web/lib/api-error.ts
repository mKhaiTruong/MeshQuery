import type { ApiError } from "./contract";

/** Mã FE gán cho 422 do Pydantic (`{detail: [...]}`) — body sai schema, không gọi LLM. Mock engine dùng cùng mã. */
export const VALIDATION_CODE = "validation";

/** Câu của backend khi hết `LLM_DAILY_CAP` (429 `rate_limited`); dùng khi body không có `message`. */
export const RATE_LIMITED_MESSAGE = "Hệ thống đã dùng hết lượt gọi AI của hôm nay, vui lòng thử lại vào ngày mai.";

/** Lỗi tầng API (HTTP 4xx/5xx). Body giữ nguyên ApiError của backend. */
export class ApiRequestError extends Error {
  constructor(
    public status: number,
    public body: ApiError,
  ) {
    super(body.message);
  }
  get isForbiddenDomain() {
    return this.status === 403 && this.body.code === "forbidden";
  }
  get isConflict() {
    return this.status === 409;
  }
  /**
   * 422 của `revise` (2 cổng): feedback mơ hồ / ngoài phạm vi. Body là `Error`
   * (`needs_clarification` kèm `suggestions`, hoặc `unsupported`); ticket + plan / draft cũ giữ nguyên.
   * Khác 422 do Pydantic (`isValidation`) hay `invalid_request`.
   */
  get isRevisionRefused() {
    return this.status === 422 && (this.body.code === "needs_clarification" || this.body.code === "unsupported");
  }
  /** 422 do Pydantic: quá dài (question / feedback / choice > 2000, edited_summary > 8000), ký tự ẩn, field lạ… */
  get isValidation() {
    return this.status === 422 && this.body.code === VALIDATION_CODE;
  }
  /** 503 `provider_busy`: đường tới AI kẹt, app đã tự gửi lại mà chưa qua. Không phải lỗi của ai → báo nhẹ, không tô đỏ.
   *  503 `provider_unpaid`: tài khoản AI hết tiền, cũng không phải lỗi của người hỏi. */
  get isBusy() {
    return this.body.code === "provider_busy" || this.body.code === "provider_unpaid";
  }
  /** 429 `rate_limited`: hết lượt gọi LLM trong ngày của toàn app; ticket / plan / draft không đổi. */
  get isRateLimited() {
    return this.status === 429;
  }
}

/** Một phần tử `detail` của FastAPI/Pydantic v2: `{type, loc, msg, ctx?}`. */
interface PydanticIssue {
  type?: string;
  loc?: (string | number)[];
  msg?: string;
  ctx?: { max_length?: number; min_length?: number; pattern?: string };
}

const FIELD_LABELS: Record<string, string> = {
  question: "Câu hỏi",
  choice: "Lựa chọn",
  feedback: "Góp ý / lý do",
  edited_summary: "Lời diễn giải",
  period_hint: "Kỳ",
  grain: "Độ chi tiết thời gian",
  priority: "Mức ưu tiên",
  revision: "Revision",
  report_revision: "Revision bản nháp",
  confirmed_variants: "Biến thể đã xác nhận",
  action: "Thao tác",
  // Business Insights (insight_review, issue #146)
  insight_review: "Nhận định kinh doanh",
  edit: "Sửa nhận định",
  verify: "Xác minh nhận định",
  remove: "Bỏ nhận định",
  regenerate: "Tạo lại nhận định",
  insight_id: "Mã nhận định",
  text: "Nội dung nhận định",
  next_analysis: "Bước kiểm tra tiếp theo",
  claim_refs: "Claim đã kiểm chứng",
  evidence_refs: "Claim dùng để xác minh",
  content_hash: "Mã nội dung nhận định",
  reason: "Lý do xác minh",
};

/** Pattern `\S` của backend (feedback, choice, edited_summary, text…): chuỗi chỉ có khoảng trắng. */
const NON_BLANK_PATTERN = "\\S";

function issueToText(i: PydanticIssue): string {
  const field = [...(i.loc ?? [])].reverse().find((p): p is string => typeof p === "string" && p !== "body");
  const label = field ? (FIELD_LABELS[field] ?? field) : null;
  const max = i.ctx?.max_length;
  switch (i.type) {
    case "string_too_long":
      return `${label ?? "Nội dung"} dài quá ${max ?? "giới hạn"} ký tự`;
    case "string_too_short":
    case "missing":
      return `${label ?? "Nội dung"} không được để trống`;
    case "string_pattern_mismatch":
      // Chỉ pattern `\S` mới là lỗi "toàn khoảng trắng"; pattern khác (vd content_hash 64 hex) là sai định dạng.
      return i.ctx?.pattern === NON_BLANK_PATTERN
        ? `${label ?? "Nội dung"} không được chỉ chứa khoảng trắng`
        : `${label ?? "Nội dung"} không đúng định dạng`;
    case "too_short":
      return `${label ?? "Danh sách"} cần ít nhất ${i.ctx?.min_length ?? 1} mục`;
    case "too_long":
      return `${label ?? "Danh sách"} tối đa ${i.ctx?.max_length ?? "giới hạn"} mục`;
    case "extra_forbidden":
      return `Backend không nhận trường "${field ?? "?"}" (frontend và backend lệch phiên bản)`;
    case "value_error": {
      // Validator tự viết của backend: msg = "Value error, <câu tiếng Việt>".
      const msg = (i.msg ?? "").replace(/^Value error,\s*/, "");
      return label ? `${label}: ${msg}` : msg;
    }
    default:
      return label ? `${label}: ${i.msg ?? "không hợp lệ"}` : (i.msg ?? "Dữ liệu gửi lên không hợp lệ");
  }
}

/**
 * Đổi `detail` của 422 Pydantic thành 1 câu tiếng Việt hiện được lên UI.
 * Vd `[{type: "string_too_long", loc: ["body","feedback"], ctx: {max_length: 2000}}]` → "Góp ý / lý do dài quá 2000 ký tự".
 * Trả `null` khi `detail` không phải mảng lỗi Pydantic.
 */
export function formatValidationDetail(detail: unknown): string | null {
  if (!Array.isArray(detail) || detail.length === 0) return null;
  const lines = [...new Set((detail as PydanticIssue[]).map(issueToText).filter(Boolean))];
  return lines.length ? lines.join("; ") : null;
}

/**
 * Dựng `ApiError` từ body lỗi HTTP: `{code, message}` (tầng API) · `Error` (403 / 422 revise) ·
 * `{detail: string}` (401 / 404 mặc định FastAPI) · `{detail: [...]}` (422 Pydantic).
 */
export function toApiError(status: number, raw: unknown): ApiError {
  const body = (raw && typeof raw === "object" ? raw : {}) as Partial<ApiError> & { detail?: unknown };
  if (body.code && body.message) return body as ApiError;
  if (status === 422) {
    const text = formatValidationDetail(body.detail);
    if (text) return { code: VALIDATION_CODE, message: text };
  }
  if (status === 429) return { ...body, code: body.code ?? "rate_limited", message: body.message ?? RATE_LIMITED_MESSAGE };
  const message = body.message ?? (typeof body.detail === "string" ? body.detail : "Đã có lỗi hệ thống");
  return { ...body, code: body.code ?? "internal", message } as ApiError;
}
