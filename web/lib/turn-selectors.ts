import { DOMAINS, MAX_PLAN_EDITS, type DomainId, type QueryPlan, type Turn } from "./contract";

export const LOCKED_STATUSES = ["processing", "awaiting_approval", "running"] as const;

export const isLocked = (t?: Turn): boolean =>
  !!t && (LOCKED_STATUSES as readonly string[]).includes(t.status);

export const canEdit = (t: Turn): boolean => t.edits_used < MAX_PLAN_EDITS;

export const blockedSubQueries = (p: QueryPlan) => p.sub_queries.filter((q) => q.blocked);
export const runnable = (p: QueryPlan) => p.sub_queries.filter((q) => !q.blocked);

export const runnableDomains = (p: QueryPlan): DomainId[] => [...new Set(runnable(p).map((q) => q.domain))];

export const willJoin = (p: QueryPlan): boolean => !!p.join && runnableDomains(p).length >= 2;

export const approveLabel = (p: QueryPlan): string => {
  const b = blockedSubQueries(p).length;
  const total = p.sub_queries.length;
  return b === 0 ? "Approve — chạy truy vấn" : `Chỉ chạy phần được phép (${total - b}/${total})`;
};

export const domainLabels = (ids: DomainId[]): string => ids.map((d) => DOMAINS[d].label).join(", ");

export function turnDurationMs(t: Turn): number | undefined {
  const starts = t.steps.map((s) => s.started_at).filter(Boolean) as string[];
  const ends = t.steps.map((s) => s.ended_at).filter(Boolean) as string[];
  if (!starts.length || !ends.length) return undefined;
  const a = Math.min(...starts.map((s) => Date.parse(s)));
  const b = Math.max(...ends.map((s) => Date.parse(s)));
  return b > a ? b - a : undefined;
}
