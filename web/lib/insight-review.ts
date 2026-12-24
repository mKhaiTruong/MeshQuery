/**
 * Duyệt nhận định AI viết ở Gate 2 của /analyst. Hàm thuần.
 *   proofOf        → các số đứng sau 1 nhận định, gom theo campaign, để Analyst đối chiếu với lời
 *   settleInsights → gửi mọi ✓ / ✗ một lượt: bỏ (remove) TRƯỚC, xác minh (verify) SAU. Backend tạo revision mới mỗi lần
 *                    bỏ và xoá mọi xác minh cũ, nên làm ngược lại thì ✓ mất hết.
 */
import type { DraftInsight, DraftReport, InsightEvidence, InsightReview, MetricUnit, ReportDecision, TicketView } from "./contract";
import { formatMetricValue } from "./metric";
import { METRIC, sayPeriod } from "./plan-cards";

export interface Proof {
  who: string;
  rows: { what: string; value: string }[];
}
type Claims = InsightEvidence["verified_claims"];
/** Backend gửi thêm `kind` và `decision` ngoài phần contract khai. */
type Operand = Claims[string]["operands"][number] & { kind?: string; decision?: boolean };

const GROUP: Record<string, string> = { campaigns_with_spend: "Campaigns that spent", all_campaigns: "All campaigns", increases: "Campaigns going up", decreases: "Campaigns going down" };
const STATE: Record<string, string> = { missing: "no data", undefined: "can’t be worked out", imputed_zero: "no data, counted as 0", includes_imputation: "some gaps counted as 0" };

function what({ kind, metric }: Operand): string {
  const name = METRIC[metric]?.name ?? metric;
  if (kind === "median") return `Median ${name}`;
  if (kind === "low_ratio") return "Flag ratio";
  if (kind === "eligible_count") return "How many";
  if (kind === "uc03_flag") return "Flagged";
  if (kind === "total") return `Total ${name.toLowerCase()}`;
  if (kind === "rank") return `Rank by ${name}`;
  return name;
}
function value(op: Operand): string {
  if (op.unit === "boolean") return op.decision === undefined ? "–" : op.decision ? "Yes" : "No";
  const { value: v, state } = op.measure ?? { state: "missing" };
  const said = v === undefined ? "" : op.unit === "count" ? String(Number(v)) : op.unit === "position" ? `#${Number(v)}` : formatMetricValue(v, op.unit as MetricUnit);
  if (state === "observed") return said || "–";
  return [said, STATE[state] ?? state].filter(Boolean).join(", ");
}

/** Mỗi số 1 lần. Báo cáo nhiều kỳ thì ghi kèm kỳ. */
export function proofOf(insight: Pick<DraftInsight, "claim_refs">, claims: Claims, names: ReadonlyMap<string, string>): Proof[] {
  const manyPeriods = new Set(Object.values(claims).flatMap((c) => c.operands.flatMap((o) => o.periods))).size > 1;
  const by = new Map<string, Map<string, string>>();
  for (const op of insight.claim_refs.flatMap((ref) => (claims[ref]?.operands ?? []) as Operand[])) {
    const who = names.get(op.subject) ?? GROUP[op.subject] ?? op.subject;
    const when = manyPeriods && op.periods.length ? `, ${op.periods.map((p) => sayPeriod(p, true)).join(" – ")}` : "";
    by.set(who, (by.get(who) ?? new Map()).set(what(op) + when, value(op)));
  }
  return [...by].map(([who, rows]) => ({ who, rows: [...rows].map(([w, v]) => ({ what: w, value: v })) }));
}

/** ✓ / ✗ theo insight_id; chưa chấm thì không gửi gì cho nhận định đó. Không có gì để gửi → null. */
export async function settleInsights(draft: DraftReport, verdicts: Record<string, "ok" | "no" | undefined>, send: (b: ReportDecision) => Promise<TicketView>): Promise<TicketView | null> {
  let now = draft;
  let view: TicketView | null = null;
  const items = () => now.business_insights?.insights ?? [];
  const review = async (insight_review: InsightReview) => {
    view = await send({ action: "revise", revision: now.evidence.plan_revision, ...(now.revision ? { report_revision: now.revision } : {}), insight_review });
    now = view.draft_report ?? now;
  };
  for (const x of items()) if (verdicts[x.insight_id] === "no") await review({ action: "remove", insight_id: x.insight_id });
  for (const x of items())
    if (verdicts[x.insight_id] === "ok" && x.review_status !== "verified") await review({ action: "verify", insight_id: x.insight_id, content_hash: x.content_hash, evidence_refs: x.claim_refs });
  return view;
}
