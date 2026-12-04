"use client";
import { useSyncExternalStore } from "react";

/** Ticket có kết quả mà Manager đã ẩn khỏi "Gần đây": theo từng user, nhớ trên trình duyệt này. */
const KEY = "hidden_reports";
const read = (): Record<string, string[]> => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}");
  } catch {
    return {};
  }
};
let state = typeof window === "undefined" ? {} : read();
const listeners = new Set<() => void>();

export function hideReport(userId: string, ticketId: string) {
  const all = read(); // tab khác có thể vừa ghi
  state = { ...all, [userId]: [...new Set([...(all[userId] ?? []), ticketId])] };
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {}
  listeners.forEach((l) => l());
}

const EMPTY: string[] = [];
export function useHiddenReports(userId: string | undefined): string[] {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => (userId ? (state[userId] ?? EMPTY) : EMPTY),
    () => EMPTY,
  );
}
