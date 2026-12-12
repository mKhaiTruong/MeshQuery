"use client";
import { useSyncExternalStore } from "react";

export interface ToastItem {
  id: number;
  message: string;
  tone: "info" | "danger" | "success";
}

let items: ToastItem[] = [];
const listeners = new Set<() => void>();
let seq = 0;

function emit() {
  listeners.forEach((l) => l());
}

const AUTO_DISMISS_MS = 4000;

/**
 * Toast info/success tự tắt sau 4s. Toast lỗi (danger) ở lại tới khi người dùng bấm đóng,
 * để không mất thông báo lỗi khi đọc chậm hoặc đang nhìn chỗ khác.
 */
export function toast(message: string, tone: ToastItem["tone"] = "info") {
  // Cùng một lỗi lặp lại (vd bấm Thử lại nhiều lần) → không chồng thêm toast giống hệt.
  if (tone === "danger" && items.some((t) => t.tone === "danger" && t.message === message)) return;
  const id = ++seq;
  items = [...items, { id, message, tone }];
  emit();
  if (tone !== "danger") setTimeout(() => dismissToast(id), AUTO_DISMISS_MS);
}

export function dismissToast(id: number) {
  items = items.filter((t) => t.id !== id);
  emit();
}

const EMPTY: ToastItem[] = [];
export function useToasts(): ToastItem[] {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => items,
    () => EMPTY,
  );
}
