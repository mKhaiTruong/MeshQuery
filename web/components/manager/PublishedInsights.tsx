import { Lightbulb } from "lucide-react";
import type { PublishedReport } from "@/lib/contract";

/**
 * Nhận định kinh doanh đã được Analyst duyệt (issue #146), ngay dưới "Lời diễn giải", cùng kiểu khối.
 * Không có bằng chứng / claim (Manager không có endpoint evidence). `null` / rỗng → không vẽ gì; backend cũng trả `null`
 * cho Analyst thiếu quyền domain nên khối chỉ hiện khi có dữ liệu.
 */
export function PublishedInsights({ report }: { report: PublishedReport }) {
  const items = report.business_insights ?? [];
  if (items.length === 0) return null;
  return (
    <section className="flex gap-3 rounded-xl border border-report-line bg-report-summary px-5 py-4" aria-labelledby="report-insights">
      <Lightbulb className="mt-0.5 size-5 shrink-0 text-report-title dark:text-report-icon" aria-hidden />
      <div className="min-w-0 flex-1 text-type-body text-report-body dark:text-report-summary-fg">
        <h2 id="report-insights" className="flex items-baseline gap-2 text-type-section font-semibold text-report-title">
          Nhận định kinh doanh
          <span className="text-type-meta font-normal text-report-muted tabular-nums">
            {items.length} nhận định
          </span>
        </h2>
        <ol className="mt-1 list-decimal space-y-2 pl-5 marker:font-semibold marker:text-report-muted">
          {items.map((item) => (
            <li key={item.insight_id}>
              <p className="font-medium break-words whitespace-pre-line text-report-summary-fg">{item.text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
