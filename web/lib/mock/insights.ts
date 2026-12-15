/**
 * Business Insights (issue #146) cho mock engine — mô phỏng backend PR #153:
 * `src/services/business_insights.py` (hash, verdict, bind) + `src/models/schemas.py` (validator của `insight_review`).
 * Luật đầy đủ ở docs/frontend/contract/mocks/README.md mục 12.
 */
import type { DraftInsight, InsightEvidence, InsightGate, InsightReview, PublishedInsight, ReportDecision } from "../contract";
import { ApiRequestError, VALIDATION_CODE, formatValidationDetail } from "../api-error";
import { sha256Hex } from "./sha256";

/** Biên nhận xác minh có đủ trường snapshot như backend. */
export interface InsightReceipt {
  verified_by: string;
  verified_at: string;
  reason?: string | null;
  evidence_id: string;
  evidence_refs: string[];
  report_revision: number;
  content_hash: string;
}
export type MockInsight = Omit<DraftInsight, "verification"> & { verification?: InsightReceipt | null };
export interface MockInsights {
  evidence_id: string;
  insights: MockInsight[];
}
/** Catalog claim đã kiểm (backend `build_verified_claim_catalog`) — mock đọc sẵn từ `insight_evidence` của kịch bản. */
export interface InsightCatalog {
  evidence_id: string;
  verified_claims: InsightEvidence["verified_claims"];
}
interface InsightContent {
  text: string;
  next_analysis?: string | null;
  claim_refs: string[];
}

/* ───────────── Hash / id / verdict (business_insights.py) ───────────── */

/** `insight_content_hash`: sha256 của JSON {claim_refs, next_analysis, text} (khóa sort, không khoảng trắng, giữ Unicode). */
export function insightContentHash(c: InsightContent): string {
  return sha256Hex(JSON.stringify({ claim_refs: c.claim_refs, next_analysis: c.next_analysis ?? null, text: c.text }));
}

/** Backend: `uuid5(NAMESPACE_URL, f"{report_id}/{revision}/{index}").hex`. Mock: 32 hex từ sha256 cùng chuỗi (cùng dạng, khác giá trị). */
export function newInsightId(reportId: string, revision: number, index: number): string {
  return sha256Hex(`${reportId}/${revision}/${index}`).slice(0, 32);
}

const SHARE = /^([a-z0-9][a-z0-9_-]*) chiếm (\d+(?:[,.]\d+)?)% (chi phí|doanh thu marketing) (?:của|trong) tập báo cáo[.]?$/iu;
const SHARE_METRIC: Record<string, string> = { "chi phí": "ad_spend", "doanh thu marketing": "attributed_revenue" };

/** `_contradicts_verified_share`: chỉ nhận dạng câu "<subject> chiếm X% chi phí / doanh thu marketing của tập báo cáo". */
function contradictsVerifiedShare(text: string, refs: string[], catalog: InsightCatalog, periods: string[]): boolean {
  const m = SHARE.exec(text.trim());
  if (!m || periods.length !== 1) return false;
  const [, subject, amount, label] = m;
  const metric = SHARE_METRIC[label.toLowerCase()];
  const expected = new Set<number>();
  for (const [id, claim] of Object.entries(catalog.verified_claims)) {
    const value = claim.expected?.value;
    if (!refs.includes(id) || claim.operation !== "contribution_share" || claim.operands.length !== 2) continue;
    if (claim.expected?.state !== "observed" || value == null) continue;
    const [member, total] = claim.operands;
    const samePeriods = (p: string[]) => p.length === periods.length && p.every((x, i) => x === periods[i]);
    if (
      member.subject.toLowerCase() === subject.toLowerCase() &&
      member.metric === metric &&
      total.metric === metric &&
      samePeriods(member.periods) &&
      samePeriods(total.periods) &&
      total.subject === "all_campaigns"
    ) {
      expected.add(Number(value) * 100);
    }
  }
  const shown = Number(amount.replace(",", "."));
  const decimals = amount.split(/[.,]/)[1]?.length ?? 0;
  const tolerance = 0.5 * 10 ** -decimals + 0.00005;
  return expected.size === 1 && [...expected].every((v) => Math.abs(v - shown) > tolerance);
}

/** `insight_verdict`: "unsupported" khi câu tỷ trọng mâu thuẫn claim đã kiểm, còn lại "uncertain" (không bao giờ "supported"). */
export function insightVerdict(c: InsightContent, catalog: InsightCatalog, periods: string[]): DraftInsight["verdict"] {
  const fields = [c.text, c.next_analysis].filter((f): f is string => f != null);
  return fields.some((f) => contradictsVerifiedShare(f, c.claim_refs, catalog, periods)) ? "unsupported" : "uncertain";
}

/** `bind_insights`: gắn vào revision của draft, tính lại hash, xóa mọi xác minh cũ (giữ verdict, giữ id nếu có). */
export function bindInsights(insights: MockInsights, reportId: string, revision: number, catalog: InsightCatalog): MockInsights {
  return {
    ...insights,
    insights: insights.insights.map((item, index) => ({
      ...item,
      insight_id: item.insight_id || newInsightId(reportId, revision, index),
      report_revision: revision,
      content_hash: insightContentHash(item),
      review_status: "pending",
      verification: null,
      operands: item.claim_refs.flatMap((ref) => (catalog.verified_claims[ref]?.operands ?? []).map(({ subject, metric, periods }) => ({
        claim_ref: ref, subject, metric, periods,
      }))),
    })),
  };
}

/* ───────────── Kiểm tra (ticket_service.py) ───────────── */

function invalid(message: string): never {
  throw new ApiRequestError(422, { code: "invalid_request", message });
}

/** `_check_insight`: khớp snapshot (id, revision, hash) và claim refs ⊆ catalog, không trùng. */
export function checkInsight(item: MockInsight, revision: number, catalog: InsightCatalog) {
  if (!item.insight_id || item.report_revision !== revision || item.content_hash !== insightContentHash(item))
    invalid("Business Insight không khớp snapshot của bản nháp.");
  const refs = new Set(item.claim_refs);
  if (!refs.size || refs.size !== item.claim_refs.length || [...refs].some((r) => !(r in catalog.verified_claims)))
    invalid("Claim refs của Business Insight không khớp bằng chứng.");
}

/** Chỉ xuất bản nhận định đã xác minh đúng snapshot (PR #153). */
/** Như backend `insight_publishable`: điều kiện duy nhất để 1 nhận định được xuất bản. */
export function insightPublishable(item: MockInsight, insights: MockInsights, revision: number): boolean {
  const r = item.verification;
  return !(
    item.review_status !== "verified" || !r || item.verdict === "unsupported" || !item.insight_id ||
    item.report_revision !== revision || item.content_hash !== insightContentHash(item) ||
    r.content_hash !== item.content_hash || r.report_revision !== revision || r.evidence_id !== insights.evidence_id
  );
}

/** Như backend `insight_gate`: null khi draft không có nhận định → không chặn approve. */
export function insightGate(insights: MockInsights | null, revision: number): InsightGate | null {
  if (!insights) return null;
  const publishable = insights.insights.filter((item) => insightPublishable(item, insights, revision)).length;
  return { total: insights.insights.length, publishable, blocking: insights.insights.length - publishable };
}

export function publishInsights(insights: MockInsights | null, revision: number): PublishedInsight[] | undefined {
  if (!insights) return undefined;
  const published: PublishedInsight[] = [];
  for (const item of insights.insights) {
    if (!insightPublishable(item, insights, revision)) continue;
    published.push({
      insight_id: item.insight_id, text: item.text, next_analysis: item.next_analysis ?? null,
      claim_refs: [...item.claim_refs], operands: item.operands ?? [],
    });
  }
  return published.length ? published : undefined;
}

/* ───────────── Schema (schemas.py: InsightEdit / Remove / Verify / Regenerate + ReportDecision) ───────────── */

type Issue = { type: string; loc: (string | number)[]; msg?: string; ctx?: { min_length?: number; max_length?: number; pattern?: string } };

function checkText(issues: Issue[], loc: (string | number)[], v: unknown, max: number, optional = false) {
  if (v == null) {
    if (!optional) issues.push({ type: "missing", loc, msg: "Field required" });
    return;
  }
  if (typeof v !== "string") return void issues.push({ type: "string_type", loc, msg: "Input should be a valid string" });
  if (v.length < 1) issues.push({ type: "string_too_short", loc, ctx: { min_length: 1 } });
  else if (v.length > max) issues.push({ type: "string_too_long", loc, ctx: { max_length: max } });
  else if (!/\S/.test(v)) issues.push({ type: "string_pattern_mismatch", loc, msg: "String should match pattern '\\S'", ctx: { pattern: "\\S" } });
}

function checkRefs(issues: Issue[], loc: (string | number)[], v: unknown, distinct: boolean) {
  if (!Array.isArray(v)) return void issues.push({ type: "missing", loc, msg: "Field required" });
  if (v.length < 1) issues.push({ type: "too_short", loc, msg: "Tuple should have at least 1 item after validation, not 0", ctx: { min_length: 1 } });
  else if (v.length > 32) issues.push({ type: "too_long", loc, msg: `Tuple should have at most 32 items after validation, not ${v.length}`, ctx: { max_length: 32 } });
  else if (distinct && (v.some((r) => typeof r !== "string" || !r.trim()) || new Set(v).size !== v.length))
    issues.push({ type: "value_error", loc: ["body", "insight_review", "edit"], msg: "Value error, claim_refs must be nonblank and distinct" });
}

/**
 * Validator Pydantic của `ReportDecision.insight_review` → 422 `validation` (chạy trước mọi bước khác, ticket không đổi).
 * Có `insight_review` thì bỏ luật "revise bắt buộc feedback" (chỉ regenerate cần feedback).
 */
export function validateInsightReview(body: ReportDecision) {
  const review = body.insight_review as (InsightReview & Record<string, unknown>) | undefined;
  if (!review) return;
  const issues: Issue[] = [];
  const at = (field: string) => ["body", "insight_review", String(review.action), field];
  switch (review.action) {
    case "edit":
      checkText(issues, at("insight_id"), review.insight_id, 80);
      checkText(issues, at("text"), review.text, 8000);
      checkText(issues, at("next_analysis"), review.next_analysis, 8000, true);
      checkRefs(issues, at("claim_refs"), review.claim_refs, true);
      break;
    case "verify":
      checkText(issues, at("insight_id"), review.insight_id, 80);
      checkText(issues, at("reason"), review.reason, 2000, true);
      if (typeof review.content_hash !== "string" || !/^[a-f0-9]{64}$/.test(review.content_hash))
        issues.push({ type: "string_pattern_mismatch", loc: at("content_hash"), msg: "String should match pattern '^[a-f0-9]{64}$'", ctx: { pattern: "^[a-f0-9]{64}$" } });
      checkRefs(issues, at("evidence_refs"), review.evidence_refs, false);
      break;
    case "remove":
      checkText(issues, at("insight_id"), review.insight_id, 80, true);
      break;
    case "regenerate":
      break;
    default:
      issues.push({ type: "union_tag_invalid", loc: ["body", "insight_review"], msg: "Input tag does not match any of the expected tags" });
  }
  if (!issues.length) {
    if (body.action !== "revise" || body.edited_summary != null || body.report_revision == null)
      issues.push({ type: "value_error", loc: ["body"], msg: "Value error, insight_review requires revise and report_revision, without edited_summary" });
    else if (review.action === "regenerate" && !body.feedback?.trim())
      issues.push({ type: "value_error", loc: ["body"], msg: "Value error, regenerate requires feedback" });
  }
  if (issues.length) throw new ApiRequestError(422, { code: VALIDATION_CODE, message: formatValidationDetail(issues)! });
}
