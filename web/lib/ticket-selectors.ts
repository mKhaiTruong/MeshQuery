import type { Operation, QueryPlan, Role, TicketView } from "./contract";
import { GATE_BY_STATUS } from "./contract";

export type Screen = "M1" | "M2" | "A1" | "A2" | "readonly";

export const screenFor = (role: Role, v: TicketView): Screen =>
  role === "manager" ? (v.ticket.status === "published" ? "M2" : "M1") : (GATE_BY_STATUS[v.ticket.status] ?? "readonly");

export const variantQueries = (p: QueryPlan) => p.queries.filter((q) => q.kind === "variant");
export const hasOp = (p: QueryPlan, op: Operation["op"]) => p.operations.some((o) => o.op === op);

export const canApprovePlan = (v: TicketView, plan: QueryPlan | null | undefined, ticked: Set<string>) =>
  v.ticket.status === "awaiting_plan_approval" &&
  !!plan &&
  (plan.status === "awaiting_approval" ||
    (plan.status === "awaiting_variant_approval" && variantQueries(plan).every((q) => ticked.has(q.query_id))));

export const canApproveReport = (v: TicketView, summary: string) =>
  v.ticket.status === "awaiting_report_review" && !!v.draft_report && summary.trim().length > 0;

const prio = (p?: string) => (p === "high" ? 1 : 0);

export const sortQueue = (xs: TicketView[]) =>
  [...xs].sort(
    (a, b) => prio(b.ticket.priority) - prio(a.ticket.priority) || a.ticket.created_at.localeCompare(b.ticket.created_at),
  );

export const sortMine = (xs: TicketView[]) => [...xs].sort((a, b) => b.ticket.created_at.localeCompare(a.ticket.created_at));

export type QueueFilter = "gate1" | "gate2" | "failed" | "all";
export const QUEUE_FILTER_STATUS: Record<Exclude<QueueFilter, "all">, string> = {
  gate1: "awaiting_plan_approval",
  gate2: "awaiting_report_review",
  failed: "failed",
};
