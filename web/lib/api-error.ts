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

/** 501 `not_implemented` (vd `revise` ở bản 2MVP — contract mục 10 #1): ticket không đổi, báo nhẹ. */
export function notImplementedMessage(e: ApiRequestError): string {
  return e.body.message || "Thao tác này backend chưa hỗ trợ. Ticket không thay đổi.";
}
