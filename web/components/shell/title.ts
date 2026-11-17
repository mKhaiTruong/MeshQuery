"use client";
import { useSyncExternalStore } from "react";

/** Tiêu đề breadcrumb do trang con đặt (trang hội thoại đặt = conversation.title). */
let title: string | null = null;
const listeners = new Set<() => void>();

export function setTopBarTitle(t: string | null) {
  if (t === title) return;
  title = t;
  listeners.forEach((l) => l());
}

export function useTopBarTitle(): string {
  const t = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => title,
    () => null,
  );
  return t ?? "Phân tích kinh doanh";
}
