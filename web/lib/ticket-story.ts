/**
 * Mặt sau thẻ ticket trên bàn Analyst: chuyện gì đã xảy ra với ticket, theo thứ tự. Backend không có API lịch sử nên chỉ kể
 * điều suy ra được chắc chắn từ TicketView; việc nào không biết giờ thì không ghi giờ. Hàm thuần.
 */
import { answersOf } from "./ask-back";
import type { TicketView } from "./contract";

export interface StoryLine {
  at?: string;
  who: string;
  what: string;
}

export function ticketStory(view: TicketView, planRevision?: number): StoryLine[] {
  const { ticket, draft_report: draft, published_report: report } = view;
  const revision = planRevision ?? draft?.evidence.plan_revision ?? 1;
  const changes = revision - 1;
  const lines: StoryLine[] = [
    { at: ticket.created_at, who: ticket.created_by, what: "asked" },
    ...answersOf(view).map((x) => ({ who: ticket.created_by, what: `answered “${x}”` })),
    ...(view.report_context?.rechecked_at || view.previous_report ? [{ who: "MeshQuery", what: "ran the plan approved last time again" }] : []),
    { who: "Planner", what: changes > 0 ? `wrote the plan, then changed it ${changes} ${changes > 1 ? "times" : "time"}` : "wrote the plan" },
  ];
  if (ticket.status === "failed") lines.push({ at: ticket.updated_at, who: "The data", what: "didn’t come through" });
  if (draft || report) lines.push({ who: "Analyst", what: "approved the plan" });
  if (report) lines.push({ at: report.published_at, who: report.approved_by, what: "sent the report" });
  if (ticket.status === "rejected") lines.push({ at: ticket.updated_at, who: "Analyst", what: `rejected it${ticket.feedback ? `: ${ticket.feedback}` : ""}` });
  return lines;
}
