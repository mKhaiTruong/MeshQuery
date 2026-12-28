"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import type { ClarificationAnswer, DraftReport, PlanDecision, ReportDecision, TicketCreate, TicketView } from "@/lib/contract";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import { reachedAnalyst } from "@/lib/ticket-selectors";
import { useDemoUser } from "./useDemoUser";
import { joinTicket, keys } from "./tickets";

/** Sau mỗi mutation: ghi TicketView server trả về vào cache (cả dòng trong danh sách: chờ tải lại thì nút cũ còn bấm được)
 *  + làm mới danh sách. */
function useApply() {
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return (view: TicketView, dropPlan = false) => {
    qc.setQueryData(keys.ticket(user?.id, view.ticket.ticket_id), view);
    qc.setQueryData<TicketView[]>(keys.tickets(user?.id), (list) => list?.map((v) => (v.ticket.ticket_id === view.ticket.ticket_id ? view : v)));
    if (dropPlan) qc.removeQueries({ queryKey: keys.plan(user?.id, view.ticket.ticket_id) });
    qc.invalidateQueries({ queryKey: keys.tickets(user?.id) });
  };
}

/** `toast: false` khi màn tự hiện kết quả gửi (vd chat /manager) → khỏi báo 2 lần. */
export function useCreateTicket({ toast: notify = true }: { toast?: boolean } = {}) {
  const apply = useApply();
  // 1 câu đang soạn = 1 Idempotency-Key: bấm đúp / gửi lại sau lỗi mạng dùng lại key (backend trả ticket cũ, 0 lượt LLM);
  // đổi nội dung → key mới; gửi thành công → xoá, lần gửi sau (kể cả cùng câu) là ticket mới.
  const draft = useRef<{ body: string; key: string } | null>(null);
  return useMutation({
    mutationFn: (b: TicketCreate) => {
      const body = JSON.stringify(b);
      if (draft.current?.body !== body) draft.current = { body, key: crypto.randomUUID() };
      return api.createTicket(b, draft.current.key);
    },
    onSuccess: (v) => {
      draft.current = null;
      apply(v);
      // Cần làm rõ / không hỗ trợ → màn gửi hiện ngay tại chỗ.
      if (notify && reachedAnalyst(v)) toast("Đã gửi ticket", "success");
    },
  });
}

export function useClarify(id: string) {
  const apply = useApply();
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return useMutation({
    mutationFn: (b: ClarificationAnswer) => api.clarify(id, b),
    onSuccess: (v) => {
      if (v.ticket.ticket_id !== id) {
        joinTicket(id, v.ticket.ticket_id);
        qc.setQueryData(keys.ticket(user?.id, id), v); // chỗ đang nghe id cũ vẽ lại rồi tự chuyển sang id mới
        qc.setQueryData<TicketView[]>(keys.tickets(user?.id), (list) => list?.filter((x) => x.ticket.ticket_id !== id));
      }
      apply(v);
    },
  });
}

export function usePlanDecision(id: string) {
  const apply = useApply();
  return useMutation({
    mutationFn: (b: PlanDecision) => api.planDecision(id, b),
    onSuccess: (v) => apply(v, true),
  });
}

export function useReportDecision(id: string, { toast: notify = true }: { toast?: boolean } = {}) {
  const apply = useApply();
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return useMutation({
    mutationFn: (b: ReportDecision) => api.reportDecision(id, b),
    onSuccess: (v, b) => {
      // Toast revise đặt ở đây (không ở component): sau revise màn A2 remount (draft revision đổi)
      // hoặc chuyển sang A1, callback của mutate() trong component có thể không chạy nữa.
      const prev = qc.getQueryData<TicketView>(keys.ticket(user?.id, id))?.draft_report;
      apply(v, true);
      if (!notify) return;
      if (b.action === "approve") toast("Đã gửi Manager", "success");
      if (b.action === "revise") {
        // Duyệt nhận định giữ ticket ở Gate 2, kể cả khi tạo lại nhận định.
        if (b.insight_review && v.ticket.status === "awaiting_report_review") {
          toast(b.insight_review.action === "verify" ? "Đã xác minh nhận định" : "Đã cập nhật nhận định kinh doanh", "success");
        } else {
          toast(...reportReviseToast(v, prev ?? null));
        }
      }
    },
  });
}

/** Gate 2 revise thành công: trình bày lại (vẫn A2) hay feedback đòi đổi dữ liệu (về A1). */
function reportReviseToast(v: TicketView, prev: DraftReport | null): [string, "success" | "info"] {
  if (v.ticket.status === "awaiting_plan_approval") {
    const rev = v.plan?.revision;
    return [`Góp ý cần đổi dữ liệu — đã tạo kế hoạch${rev ? ` revision ${rev}` : " mới"}, ticket quay lại Gate 1`, "info"];
  }
  const d = v.draft_report;
  if (!d) return ["Đã gửi góp ý", "success"];
  const n = d.revision ?? (prev?.revision ?? 1) + 1;
  return prev && d.summary_text === prev.summary_text
    ? [`Đã tạo bản nháp ${n} (nội dung không đổi so với bản trước)`, "info"]
    : [`Đã trình bày lại — bản nháp ${n}`, "success"];
}

/** Xoá ticket (History /manager, câu đã viết lại trong chat): bỏ ngay khỏi danh sách trong cache, rồi làm mới từ server. */
export function useDeleteTicket() {
  const qc = useQueryClient();
  const { user } = useDemoUser();
  return useMutation({
    mutationFn: (id: string) => api.deleteTicket(id),
    onSuccess: (_, id) => {
      qc.setQueryData<TicketView[]>(keys.tickets(user?.id), (old) => old?.filter((v) => v.ticket.ticket_id !== id));
      qc.removeQueries({ queryKey: keys.ticket(user?.id, id) });
      qc.invalidateQueries({ queryKey: keys.tickets(user?.id) });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Không xoá được ticket.", "danger"),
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
