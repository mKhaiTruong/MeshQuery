"use client";
import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(onChange: () => void) {
  const mq = window.matchMedia(QUERY);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}

/**
 * true khi người dùng bật "giảm chuyển động" ở hệ điều hành. Cập nhật ngay khi đổi cài đặt.
 * Dùng cho animation do JS điều khiển (vd Recharts) mà CSS `@media (prefers-reduced-motion)` không chặn được.
 * Phía server trả true → lần render đầu không chạy animation, tránh "nhảy" khi hydrate.
 */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(QUERY).matches,
    () => true,
  );
}
