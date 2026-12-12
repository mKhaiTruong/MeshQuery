"use client";
import { useEffect, useRef, useSyncExternalStore } from "react";

/**
 * Phần đang xem của ticket: sidebar chọn, màn bên phải đọc. Chỉ nhớ cho ticket đang mở.
 * Gate 1: plan / queries · Gate 2: report / evidence / dashboard · báo cáo của Manager: dashboard / tables.
 */
export type GatePart = "plan" | "queries" | "report" | "evidence" | "dashboard" | "tables" | "all";

let state: { ticketId: string; part: GatePart } | null = null;
const listeners = new Set<() => void>();

/** "all" = mặc định của ticket vừa mở. */
export function setGatePart(ticketId: string, part: GatePart) {
  state = { ticketId, part };
  listeners.forEach((l) => l());
}

export function useGatePart(ticketId: string): GatePart {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => (state?.ticketId === ticketId ? state.part : "all"),
    () => "all",
  );
}

/** Màn hẹp cuộn cả trang → đổi phần thì về đầu trang. Gắn ref vào con trực tiếp của khung nội dung. */
export function useScrollToPart(part: GatePart) {
  const ref = useRef<HTMLDivElement>(null);
  const shown = useRef(part);
  useEffect(() => {
    if (shown.current === part) return;
    shown.current = part;
    ref.current?.parentElement?.scrollIntoView({ block: "start" });
  }, [part]);
  return ref;
}
