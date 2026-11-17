import type { ApiErrorCode } from "./contract";

export class ApiRequestError extends Error {
  constructor(
    public status: number,
    public code: ApiErrorCode | "not_found",
    message: string,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}
