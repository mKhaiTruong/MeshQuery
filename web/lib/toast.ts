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

export function toast(message: string, tone: ToastItem["tone"] = "info") {
  const id = ++seq;
  items = [...items, { id, message, tone }];
  emit();
  setTimeout(() => {
    items = items.filter((t) => t.id !== id);
    emit();
  }, 4000);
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
