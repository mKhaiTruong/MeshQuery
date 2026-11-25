import type { ApiError } from "./contract";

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
   * Khác 422 do Pydantic (`{detail}` → code "internal") hay `invalid_request`.
   */
  get isRevisionRefused() {
    return this.status === 422 && (this.body.code === "needs_clarification" || this.body.code === "unsupported");
  }
}
