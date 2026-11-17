import type { User } from "./contract";
import usersJson from "./mock/data/users.json";

export const DEMO_USERS = usersJson as User[];
export const DEFAULT_USER_ID = "minh";
const COOKIE = "demo_user";

export function getDemoUserId(): string {
  if (typeof document === "undefined") return DEFAULT_USER_ID;
  const m = document.cookie.match(/(?:^|;\s*)demo_user=([^;]+)/);
  const id = m ? decodeURIComponent(m[1]) : DEFAULT_USER_ID;
  return DEMO_USERS.some((u) => u.id === id) ? id : DEFAULT_USER_ID;
}

export function setDemoUserId(id: string): void {
  document.cookie = `${COOKIE}=${encodeURIComponent(id)}; path=/; max-age=31536000; samesite=lax`;
}

export function getDemoUser(id = getDemoUserId()): User {
  return DEMO_USERS.find((u) => u.id === id) ?? DEMO_USERS[0];
}
