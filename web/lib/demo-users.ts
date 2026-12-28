import type { DemoUser } from "./contract";
import usersJson from "./mock/data/users.json";
import { setToken } from "./auth-token";

export const DEMO_USERS = usersJson as DemoUser[];
const KEY = "demo_user";

export function findUser(id: string | null | undefined): DemoUser | null {
  return DEMO_USERS.find((u) => u.id === id) ?? null;
}

/** Màn mặc định theo vai. */
export const homePath = (u: DemoUser) => (u.role === "manager" ? "/manager" : "/analyst");

/** User demo tự vào khi mở 1 đường dẫn (AUTO_LOGIN): màn của Analyst → Analyst đủ 2 domain, còn lại → Manager.
 * `/manager?as=shop_01` = vào bằng chủ shop chưa có data (chỉ khi chạy thử trên máy). */
export function demoIdFor(path: string): string {
  if (path.startsWith("/analyst")) return "ana_all";
  const asked = typeof window === "undefined" ? null : findUser(new URLSearchParams(window.location.search).get("as"));
  return asked?.role === "manager" ? asked.id : "mgr_01";
}

/**
 * Mã nhân viên (màn đăng nhập demo) → id user demo. Id giữ nguyên vì backend phân quyền theo id
 * qua cookie `demo_user`; không sửa users.json.
 */
export const EMPLOYEE_CODES: Readonly<Record<string, string>> = {
  "1111": "mgr_01", // Manager
  "2222": "ana_all", // Analyst · Marketing, Sales
  "3333": "ana_mkt", // Analyst · chỉ Marketing
  "4444": "shop_01", // Chủ shop: chưa có data, tự thả file (backend bật cờ shop_page)
};

/**
 * Mật khẩu demo theo id user (màn đăng nhập demo). Chỉ để minh họa luồng đăng nhập ở phía client — không phải
 * cơ chế bảo mật: backend vẫn phân quyền theo cookie `demo_user`.
 */
export const DEMO_PASSWORDS: Readonly<Record<string, string>> = {
  mgr_01: "demo123",
  ana_all: "demo123",
  ana_mkt: "demo123",
  shop_01: "demo123",
};

/** Mã đã dán / gõ (cho phép khoảng trắng thừa) → user demo, sai mã → null. */
export function userForEmployeeCode(code: string): DemoUser | null {
  const id = EMPLOYEE_CODES[code.replace(/\s+/g, "")];
  return id ? findUser(id) : null;
}

/** Đăng nhập demo: đúng cả mã nhân viên và mật khẩu → user demo; sai bất kỳ cái nào → null (không nói sai ô nào). */
export function userForLogin(code: string, password: string): DemoUser | null {
  const user = userForEmployeeCode(code);
  return user && DEMO_PASSWORDS[user.id] === password ? user : null;
}

/** User hiện tại: sessionStorage (mỗi tab 1 user) → cookie (BFF đọc được). */
export function getDemoUserId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const s = sessionStorage.getItem(KEY);
    if (s) return s;
  } catch {}
  const m = document.cookie.match(/(?:^|;\s*)demo_user=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function getDemoUser(): DemoUser | null {
  return findUser(getDemoUserId());
}

export function setDemoUserId(id: string | null) {
  if (!id) setToken(null); // đăng xuất = bỏ luôn token đăng nhập thật của tab
  try {
    if (id) sessionStorage.setItem(KEY, id);
    else sessionStorage.removeItem(KEY);
  } catch {}
  document.cookie = id
    ? `${KEY}=${encodeURIComponent(id)}; path=/; max-age=${60 * 60 * 24 * 7}; samesite=lax`
    : `${KEY}=; path=/; max-age=0`;
}
