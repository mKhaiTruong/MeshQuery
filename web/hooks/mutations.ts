"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ClarificationAnswer, PlanDecision, ReportDecision, TicketCreate, TicketView } from "@/lib/contract";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import { useDemoUser } from "./useDemoUser";
import { keys } from "./tickets";

/** Sau mỗi mutation: ghi TicketView server trả về vào cache + làm mới danh sách. */
function useApply() {
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return (view: TicketView, dropPlan = false) => {
    qc.setQueryData(keys.ticket(user?.id, view.ticket.ticket_id), view);
    if (dropPlan) qc.removeQueries({ queryKey: keys.plan(user?.id, view.ticket.ticket_id) });
    qc.invalidateQueries({ queryKey: keys.tickets(user?.id) });
  };
}

export function useCreateTicket() {
  const apply = useApply();
  return useMutation({
    mutationFn: (b: TicketCreate) => api.createTicket(b),
    onSuccess: (v) => {
      apply(v);
      toast("Đã gửi ticket", "success");
    },
  });
}

export function useClarify(id: string) {
  const apply = useApply();
  return useMutation({
    mutationFn: (b: ClarificationAnswer) => api.clarify(id, b),
    onSuccess: (v) => apply(v),
  });
}

export function usePlanDecision(id: string) {
  const apply = useApply();
  return useMutation({
    mutationFn: (b: PlanDecision) => api.planDecision(id, b),
    onSuccess: (v) => apply(v, true),
  });
}

export function useReportDecision(id: string) {
  const apply = useApply();
  return useMutation({
    mutationFn: (b: ReportDecision) => api.reportDecision(id, b),
    onSuccess: (v, b) => {
      apply(v, true);
      if (b.action === "approve") toast("Đã gửi Manager", "success");
    },
  });
}

/** Làm mới ticket + plan (nút "Tải lại" sau 409). */
export function useReloadTicket(id: string) {
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: keys.ticket(user?.id, id) }),
      qc.invalidateQueries({ queryKey: keys.plan(user?.id, id) }),
      qc.invalidateQueries({ queryKey: keys.tickets(user?.id) }),
    ]);
}
