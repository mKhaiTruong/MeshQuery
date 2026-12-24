"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useDemoUser } from "./useDemoUser";

/** Nhịp hỏi server: ticket mới hiện bên Analyst, báo cáo hiện bên Manager chậm nhất chừng này (1 lần tải ~4ms, ~5KB / ticket). */
const POLL = Number(process.env.NEXT_PUBLIC_POLL_MS ?? 3_000);
const FINAL = new Set(["published", "rejected", "unsupported"]);

export const keys = {
  tickets: (u?: string) => ["tickets", u] as const,
  ticket: (u: string | undefined, id: string) => ["ticket", u, id] as const,
  plan: (u: string | undefined, id: string) => ["plan", u, id] as const,
};

export function useTickets() {
  const { user } = useDemoUser();
  return useQuery({
    queryKey: keys.tickets(user?.id),
    queryFn: () => api.listTickets(),
    enabled: !!user,
    refetchInterval: POLL,
    refetchIntervalInBackground: false,
  });
}

/** `id` rỗng = chưa có ticket (câu đang gửi) → không gọi. */
export function useTicket(id: string) {
  const { user } = useDemoUser();
  return useQuery({
    queryKey: keys.ticket(user?.id, id),
    queryFn: () => api.getTicket(id),
    enabled: !!user && !!id,
    refetchInterval: (q) => (q.state.data && FINAL.has(q.state.data.ticket.status) ? false : POLL),
  });
}

/** Các số đứng sau nhận định AI của bản nháp. Theo `evidenceId`, không theo revision: bỏ / xác minh nhận định không đổi số. */
export function useInsightEvidence(id: string, evidenceId: string) {
  const { user } = useDemoUser();
  return useQuery({
    queryKey: ["insight-evidence", user?.id, id, evidenceId],
    queryFn: () => api.getInsightEvidence(id),
    enabled: !!user,
    staleTime: Infinity,
  });
}

export function usePlan(id: string, enabled = true) {
  const { user } = useDemoUser();
  return useQuery({
    queryKey: keys.plan(user?.id, id),
    queryFn: () => api.getPlan(id),
    enabled: !!user && enabled,
    retry: false,
  });
}
