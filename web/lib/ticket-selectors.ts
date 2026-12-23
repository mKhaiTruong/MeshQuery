import type { DraftReport, EvidenceBundle, Operation, PlanParams, QueryPlan, Role, Ticket, TicketView } from "./contract";
import { GATE_BY_STATUS } from "./contract";
import { isComparisonReport, isDeterministicReport } from "./metric";

export type Screen = "M1" | "M2" | "A1" | "A2" | "readonly";

export const screenFor = (role: Role, v: TicketView): Screen =>
  role === "manager" ? (v.ticket.status === "published" ? "M2" : "M1") : (GATE_BY_STATUS[v.ticket.status] ?? "readonly");

export function managerTicketHref(ticket: Pick<Ticket, "ticket_id" | "status">): string | null {
  const id = encodeURIComponent(ticket.ticket_id);
  if (ticket.status === "published") return `/tickets/${id}`;
  if (ticket.status === "failed" || ticket.status === "rejected") return `/tickets?ticket=${id}`;
  return null;
}

export const variantQueries = (p: QueryPlan) => p.queries.filter((q) => q.kind === "variant");
export const hasOp = (p: QueryPlan, op: Operation["op"]) => p.operations.some((o) => o.op === op);

/** Phạm vi kênh của plan: `channels` (null = mọi kênh) trừ `exclude_channels` (PR #40). */
export const channelScope = (p: Pick<PlanParams, "channels" | "exclude_channels">): string => {
  const base = p.channels?.length ? p.channels.join(", ") : "Tất cả";
  const excluded = p.exclude_channels?.filter(Boolean) ?? [];
  return excluded.length ? `${base}, trừ ${excluded.join(", ")}` : base;
};

export const canApprovePlan = (v: TicketView, plan: QueryPlan | null | undefined, ticked: Set<string>) =>
  v.ticket.status === "awaiting_plan_approval" &&
  !!plan &&
  (plan.status === "awaiting_approval" ||
    (plan.status === "awaiting_variant_approval" && variantQueries(plan).every((q) => ticked.has(q.query_id))));

/**
 * Ô lời diễn giải Gate 2 theo loại báo cáo × có / không có `summary_text` (issue #77):
 * - `editable`: UC03 / plan khác có lời → sửa được, Approve gửi `edited_summary` khi đã sửa.
 * - `required`: UC03 / plan khác chưa có lời (vd Number check fail) → bắt buộc tự viết, backend kiểm grounding.
 * - `locked`: INT-02 / so sánh 2 kỳ có lời → backend chỉ nhận đúng bản render tất định → khóa, Approve bản hiện tại.
 * - `unavailable`: INT-02 chưa có lời → mọi lời nhập tay đều bị 422 → không cho gõ, không Approve được.
 */
export type SummaryMode = "editable" | "required" | "locked" | "unavailable";

export function reportSummaryMode(d: Pick<DraftReport, "summary_text" | "evidence">): SummaryMode {
  const hasSummary = d.summary_text !== null;
  if (isDeterministicReport(d.evidence) || isComparisonReport(d.evidence)) return hasSummary ? "locked" : "unavailable";
  return hasSummary ? "editable" : "required";
}

/** Backend chỉ trình bày lại khi evidence dùng được (report_regeneration.py); không thì revise → 409. */
export const canRegenerateReport = (checks: EvidenceBundle["checks"]) => checks.grain === "pass" && checks.number !== "fail";

export const canApproveReport = (v: TicketView, summary: string) =>
  v.ticket.status === "awaiting_report_review" &&
  !!v.draft_report &&
  reportSummaryMode(v.draft_report) !== "unavailable" &&
  summary.trim().length > 0;

/** Câu hỏi đã thành việc cho Analyst. Chưa đủ rõ hoặc không hỗ trợ → Manager xử lý ngay ở màn gửi, ticket không hiện ở danh sách của cả hai vai. */
export const reachedAnalyst = (v: TicketView) => v.ticket.status !== "needs_clarification" && v.ticket.status !== "unsupported";

const prio = (p?: string) => (p === "high" ? 1 : 0);

/** Sidebar cả 2 vai: ưu tiên cao lên đầu, rồi mới nhất trước (theo giờ hiện trên khối ticket). */
export const sortSidebar = (xs: TicketView[]) =>
  [...xs].sort(
    (a, b) => prio(b.ticket.priority) - prio(a.ticket.priority) || Date.parse(b.ticket.created_at) - Date.parse(a.ticket.created_at),
  );

/** "Gần đây" của Manager: ticket có kết quả trước (mới trả về nhất trên cùng), còn lại theo `sortSidebar`. */
export const sortRecent = (xs: TicketView[]) => {
  const done = (v: TicketView) => v.ticket.status === "published";
  return [
    ...xs.filter(done).sort((a, b) => Date.parse(b.ticket.updated_at) - Date.parse(a.ticket.updated_at)),
    ...sortSidebar(xs.filter((v) => !done(v))),
  ];
};

export const sortMine = (xs: TicketView[]) => [...xs].sort((a, b) => b.ticket.created_at.localeCompare(a.ticket.created_at));

export type QueueFilter = "gate1" | "gate2" | "failed" | "all";
export const QUEUE_FILTER_STATUS: Record<Exclude<QueueFilter, "all">, string> = {
  gate1: "awaiting_plan_approval",
  gate2: "awaiting_report_review",
  failed: "failed",
};
