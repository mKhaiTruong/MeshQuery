"use client";
import { useSyncExternalStore } from "react";

/** Ticket nào đã bị 403 với user nào — chỉ là gợi ý UI (🔒 ở hàng đợi), ticket không đổi trạng thái. */
const KEY = "forbidden_tickets";
let state: Record<string, string[]> = {};
try {
  if (typeof window !== "undefined") state = JSON.parse(sessionStorage.getItem(KEY) ?? "{}");
} catch {}
const listeners = new Set<() => void>();

export function markForbidden(userId: string, ticketId: string) {
  const cur = state[userId] ?? [];
  if (cur.includes(ticketId)) return;
  state = { ...state, [userId]: [...cur, ticketId] };
  try {
    sessionStorage.setItem(KEY, JSON.stringify(state));
  } catch {}
  listeners.forEach((l) => l());
}

const EMPTY: string[] = [];
export function useForbidden(userId: string | undefined): string[] {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => (userId ? (state[userId] ?? EMPTY) : EMPTY),
    () => EMPTY,
  );
}
