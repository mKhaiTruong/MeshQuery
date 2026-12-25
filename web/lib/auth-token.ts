/**
 * Token đăng nhập thật (backend AUTH_MODE=jwt, chỉ dùng khi NEXT_PUBLIC_USE_MOCK=0).
 *
 * Lưu ở sessionStorage: mỗi tab 1 phiên (mở 2 tab Manager / Analyst song song như demo cũ), đóng tab là mất.
 * Đánh đổi: script trên trang đọc được token (XSS) → token sống ngắn (AUTH_TOKEN_TTL_MINUTES) và app không nhúng
 * HTML của người dùng. Hết hạn / sai → backend trả 401 → `call()` trong lib/api.ts đăng xuất về màn đăng nhập.
 */
const KEY = "mq_token";
export const LOGOUT_EVENT = "mq:logout";

/** Chạy thử trên máy (scripts/local_stack.py đặt biến này): tự đăng nhập user demo, bỏ trang giới thiệu, màn mở đầu và màn đăng nhập.
 *  Bản build để deploy luôn tắt, kể cả khi lỡ đặt biến. */
export const AUTO_LOGIN =
  process.env.NEXT_PUBLIC_AUTO_LOGIN === "1" && process.env.NEXT_PUBLIC_USE_MOCK === "0" && process.env.NODE_ENV !== "production";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) sessionStorage.setItem(KEY, token);
    else sessionStorage.removeItem(KEY);
  } catch {}
}

export type LoginResult = { ok: true } | { ok: false; reason: "invalid" | "locked" | "network" };

/** POST /api/v1/auth/login qua BFF; đúng → lưu token của tab này. */
export async function loginWithBackend(username: string, password: string): Promise<LoginResult> {
  let res: Response;
  try {
    res = await fetch("/api/v1/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username, password }),
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    return { ok: false, reason: "network" };
  }
  if (res.status === 429) return { ok: false, reason: "locked" };
  if (!res.ok) return { ok: false, reason: res.status === 401 || res.status === 422 ? "invalid" : "network" };
  const body = (await res.json().catch(() => null)) as { access_token?: string } | null;
  if (!body?.access_token) return { ok: false, reason: "network" };
  setToken(body.access_token);
  return { ok: true };
}
