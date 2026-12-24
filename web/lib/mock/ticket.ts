import type { ApiError, DraftReport, PlanParams, PublishedReport, QueryPlan, Ticket } from "../contract";

/** 1 ticket trong "server" giả (engine.ts), lưu nguyên vào localStorage. */
export interface MockTicket {
  ticket: Ticket;
  scenario: string;
  plan: QueryPlan | null;
  draft: DraftReport | null;
  published: PublishedReport | null;
  error: ApiError | null;
  /** Câu Manager đã gửi ở /clarification, theo thứ tự. Optional: store cũ trong localStorage chưa có field này. */
  clarifications?: string[];
  /** Góp ý Revise đổi plan, theo thứ tự (vd "Đổi kỳ sang 2026-09"). Optional như trên. */
  revisions?: string[];
  /** Params của kế hoạch đầu tiên: biết Analyst đã đổi gì. */
  first?: PlanParams;
  recheckedAt?: string;
}
