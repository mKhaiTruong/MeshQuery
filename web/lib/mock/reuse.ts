/** Mock của `src/services/ticket_reuse.py`: câu hỏi + các câu trả lời giống hệt 1 ticket đã gửi → trả luôn báo cáo đó.
 *  Mock so nguyên chữ; backend so bản đã chuẩn hoá ("t11.26" = "T11/2026").
 *  Số của mock không đổi theo thời gian nên chỉ có nhánh "số y hệt". */
import type { AnalystChange, PlanParams, PublishedReport, QueryPlan, ReportContext, Ticket } from "../contract";

interface Asked {
  ticket: Ticket;
  plan: QueryPlan | null;
  published: PublishedReport | null;
  clarifications?: string[];
}
const MOVING = /(?<![\p{L}\d])(này|nay|trước|truoc|rồi|roi|vừa|vua|gần nhất|gan nhat|gần đây|gan day|hiện tại|hien tai|mới nhất|moi nhat|(hôm|hom|tuần|tuan|tháng|thang|năm|nam|quý|quy) qua|từ đầu|tu dau|last|this|current|now|today)(?![\p{L}\d])/iu;
const text = (x: string) => x.normalize("NFC").toLowerCase().trim().replace(/\s+/g, " ");
const words = ({ ticket, clarifications = [] }: Asked) => [ticket.question, ...clarifications].map(text);

/** Ticket đã gửi gần nhất hỏi y hệt `mt` (cùng Manager). */
export function approvedBefore<T extends Asked>(mt: T, store: Iterable<T>): T | undefined {
  const key = JSON.stringify(words(mt));
  if (words(mt).some((x) => MOVING.test(x))) return;
  return [...store]
    .filter((x) => x !== mt && x.ticket.status === "published" && x.plan && x.published && x.ticket.created_by === mt.ticket.created_by && JSON.stringify(words(x)) === key)
    .sort((a, b) => b.ticket.created_at.localeCompare(a.ticket.created_at))[0];
}

export function reportContext(params: PlanParams, first?: PlanParams, recheckedAt?: string): ReportContext {
  const same = (...keys: (keyof PlanParams)[]) => !first || keys.every((k) => JSON.stringify(first[k] ?? null) === JSON.stringify(params[k] ?? null));
  const changed: [AnalystChange, boolean][] = [
    ["channels", !same("channels", "exclude_channels")],
    ["period", !same("period_start", "period_end", "compare_start", "compare_end")],
    ["grain", !same("grain")],
    ["threshold", !same("low_ratio")],
  ];
  const some = (xs: PlanParams["channels"]) => (xs?.length ? xs : null);
  const asked = first ?? params;
  return {
    channels: some(params.channels),
    exclude_channels: some(params.exclude_channels),
    asked_channels: some(asked.channels),
    asked_exclude_channels: some(asked.exclude_channels),
    changed_by_analyst: changed.flatMap(([name, yes]) => (yes ? [name] : [])),
    rechecked_at: recheckedAt ?? null,
  };
}
