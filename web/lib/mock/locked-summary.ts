import type { QueryPlan } from "../contract";

/** Plan INT-02: lời tóm tắt phải đúng bản render tất định → không sửa tay được (backend `LOCKED_SUMMARY_OPS`, PR #81). */
const LOCKED_SUMMARY_OPS = new Set(["query_metric", "rank_metric", "filter_metric", "trend_analysis", "compare_period"]);

export const summaryLocked = (plan: QueryPlan | null) => LOCKED_SUMMARY_OPS.has(plan?.operations.at(-1)?.op ?? "");

/** Message 409 khi draft không tạo lại được, khớp backend develop (PR #81): INT-02 chỉ gợi ý từ chối. */
export function cannotRegenerateMessage(plan: QueryPlan | null): string {
  return summaryLocked(plan)
    ? "Báo cáo này không tạo lại được và lời tóm tắt cố định theo số liệu; hãy từ chối báo cáo"
    : "Báo cáo này không tạo lại được; hãy sửa lời qua edited_summary hoặc từ chối báo cáo";
}
