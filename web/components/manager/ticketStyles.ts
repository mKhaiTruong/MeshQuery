/** Shared constants and class strings of the Manager ticket screens. */
/** Số lượt làm rõ tối đa mỗi ticket (backend `MAX_CLARIFICATIONS`): lượt sau → 409. */
export const MAX_CLARIFICATIONS = 3;
export const UC03 ="Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?";
/** Nút / ô phụ của thanh lọc (lọc, sắp xếp, làm mới, chọn ngày): nền surface, viền report-line, bo 10px. */
export const fieldCls =
  "inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-report-line bg-surface px-2.5 text-[13px] text-fg-subtle transition-colors hover:bg-report-hover focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/30";
/** Khối chung như ReportBox / bảng ROAS: bo 12px, viền report-line, nền report-card, bóng nhẹ. */
export const BOX =
  "rounded-xl border border-report-line bg-report-card shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_12px_rgb(24_24_27/0.05)] dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
export const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600";
