"use client";
import { useSyncExternalStore } from "react";

/**
 * Chế độ sáng/tối dùng chung cho cả app (màn đăng nhập + Manager + Analyst).
 * Nguồn sự thật: class `dark` trên <html>. Lưu ở localStorage "theme"; chưa lưu → theo prefers-color-scheme.
 * Script ở app/layout.tsx (THEME_INIT_SCRIPT) đặt class trước khi vẽ → không nháy màu.
 */
export type Theme = "light" | "dark";

export const THEME_KEY = "theme";
/** Key cũ của màn đăng nhập; đọc một lần rồi chuyển sang THEME_KEY. */
const LEGACY_KEY = "login_theme";

/**
 * Chạy inline trong <head> trước khi vẽ: đọc theme đã lưu (chuyển từ key cũ nếu có), không có thì theo hệ điều hành.
 * Giữ ngắn và không phụ thuộc gì (chạy trước React).
 */
export const THEME_INIT_SCRIPT = `(function(){try{var s=localStorage,k="${THEME_KEY}",o="${LEGACY_KEY}",t=s.getItem(k);if(t!=="light"&&t!=="dark"){var l=s.getItem(o);if(l==="light"||l==="dark"){t=l;s.setItem(k,l);}}s.removeItem(o);if(t!=="light"&&t!=="dark")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.classList.toggle("dark",t==="dark");}catch(e){}})();`;

const listeners = new Set<() => void>();

function read(): Theme {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

function apply(t: Theme) {
  document.documentElement.classList.toggle("dark", t === "dark");
  listeners.forEach((l) => l());
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  // Tab khác đổi theme → đổi theo.
  const onStorage = (e: StorageEvent) => {
    if (e.key === THEME_KEY && (e.newValue === "light" || e.newValue === "dark")) apply(e.newValue);
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}

export function setTheme(t: Theme) {
  try {
    localStorage.setItem(THEME_KEY, t);
  } catch {}
  apply(t);
}

/** Theme hiện tại + hàm đổi. Lúc render phía server luôn "light" (class thật đã có trên <html> nhờ script). */
export function useTheme(): [Theme, (t: Theme) => void] {
  const theme = useSyncExternalStore(subscribe, read, () => "light" as const);
  return [theme, setTheme];
}
