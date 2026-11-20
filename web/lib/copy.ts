import type { DomainId, Role, TicketStatus } from "./contract";
import { DOMAINS } from "./contract";

export type Tone = "clarify" | "gate1" | "gate2" | "published" | "closed" | "failed";

const BADGE: Record<TicketStatus, { manager: string; analyst: string; tone: Tone }> = {
  needs_clarification: { manager: "Cần bạn trả lời", analyst: "Chờ Manager trả lời", tone: "clarify" },
  awaiting_plan_approval: { manager: "Chờ duyệt kế hoạch", analyst: "Gate 1 · Chờ duyệt plan", tone: "gate1" },
  awaiting_report_review: { manager: "Chờ duyệt kết quả", analyst: "Gate 2 · Chờ duyệt kết quả", tone: "gate2" },
  published: { manager: "Đã có kết quả", analyst: "Đã publish", tone: "published" },
  rejected: { manager: "Bị từ chối", analyst: "Đã từ chối", tone: "closed" },
  unsupported: { manager: "Chưa hỗ trợ", analyst: "Chưa hỗ trợ", tone: "closed" },
  failed: { manager: "Lỗi khi chạy", analyst: "Lỗi khi chạy", tone: "failed" },
};

export function ticketBadge(status: TicketStatus, role: Role) {
  const b = BADGE[status];
  return { label: b[role], tone: b.tone };
}

export const TONE_CLASS: Record<Tone, string> = {
  clarify: "bg-st-clarify-soft text-st-clarify",
  gate1: "bg-st-gate1-soft text-st-gate1",
  gate2: "bg-st-gate2-soft text-st-gate2",
  published: "bg-st-published-soft text-st-published",
  closed: "bg-st-closed-soft text-st-closed",
  failed: "bg-st-failed-soft text-st-failed",
};

export const DOMAIN_CLASS: Record<DomainId, { dot: string; chip: string }> = {
  marketing: { dot: "bg-domain-marketing", chip: "bg-domain-marketing-soft text-domain-marketing" },
  sales: { dot: "bg-domain-sales", chip: "bg-domain-sales-soft text-domain-sales" },
};

export const domainLabel = (d: DomainId) => DOMAINS[d]?.label ?? d;

export const FAILED_TITLE: Record<string, string> = {
  source_error: "Không kết nối được nguồn dữ liệu",
  grain_error: "Kết quả sai grain period × campaign_id, không ghép được",
};

export const PLAN_STATUS_LABEL: Record<string, string> = {
  awaiting_approval: "Chờ duyệt",
  awaiting_variant_approval: "Chờ duyệt biến thể",
  too_broad: "Quá rộng",
  approved: "Đã duyệt",
  rejected: "Đã từ chối",
  superseded: "Đã thay thế",
};

export const OP_LABEL: Record<string, string> = {
  aggregate: "aggregate",
  join: "join",
  ratio: "ratio",
  flag_roas_gap: "flag_roas_gap",
  compare_period: "compare_period",
};
