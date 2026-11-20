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
}
