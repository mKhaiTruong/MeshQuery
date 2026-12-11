"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeftRight, BookOpenText, CheckCircle2, Database, FileSearch, Lightbulb, Table2 } from "lucide-react";
import type { PublishedReport, TicketView } from "@/lib/contract";
import { useTicket } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull, formatRoas } from "@/lib/format";
import { emptyResultCopy, groupByPeriod } from "@/lib/evidence";
import { buildDashboard } from "@/lib/dashboard-rules";
import { setGatePart, useGatePart } from "@/lib/gate-part";
import { PartTabs, REPORT_TABS } from "@/components/shell/PartTabs";
import { isDeterministicReport } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { Banner, Button, DomainChip, EmptyState, Skeleton } from "@/components/ui";
import { ResultSection } from "@/components/report/ResultSection";
import { ComparisonTable, RoasTable, ThresholdSentence, comparisonTitle } from "@/components/report/RoasTable";
import { DashboardCards, DashboardCharts, FlagPill, OutlineBars, ReportBox, periodTitle } from "@/components/report/Dashboard";
import { MetricResult } from "@/components/report/MetricResult";

/** M2 — Manager đọc PublishedReport. Không SQL, không bảng thô. */
export function PublishedReportScreen({ ticketId }: { ticketId: string }) {
  const q = useTicket(ticketId);
  const router = useRouter();
  const status = q.data?.ticket.status;
  useEffect(() => {
    if (status && status !== "published") router.replace("/tickets");
  }, [status, router]);

  if (q.isLoading)
    return (
      <div className="w-full space-y-4 px-4 py-2">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  if (q.isError)
    return q.error instanceof ApiRequestError && q.error.status === 404 ? (
      <EmptyState icon={<FileSearch className="size-8" />} title="Không tìm thấy ticket">
        <Link href="/tickets" className="text-brand-600 underline">
          Về danh sách
        </Link>
      </EmptyState>
    ) : (
      <div className="p-6">
        <Banner tone="danger" title="Không tải được ticket" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      </div>
    );

  const view = q.data!;
  const r = view.published_report;
  if (!r) return null;
  return <PublishedReportBody key={ticketId} view={view} report={r} />;
}

/** Thẻ trắng bo 16px, viền mảnh, bóng nhẹ (bảng màu v0). */
const CARD =
  "rounded-2xl border border-ink-line bg-report-card shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_16px_-8px_rgb(24_24_27/0.10)] dark:border-report-line dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
const CELL = "flex min-w-0 flex-col gap-3";

/** Kết luận nhanh: campaign bị cờ chênh (reported − reconciled) lớn nhất. Không có campaign bị cờ → null (ẩn khối). */
function quickTake(r: PublishedReport) {
  let top: PublishedReport["rows"][number] | undefined;
  let gap = -Infinity;
  for (const row of r.rows) {
    if (!row.flagged || row.reported_roas === null || row.reconciled_roas === null) continue;
    const g = row.reported_roas - row.reconciled_roas;
    if (g > gap) [top, gap] = [row, g];
  }
  return top;
}

/**
 * Thân màn báo cáo đã gửi (thanh đầu · Lời diễn giải · dashboard · bảng · Nguồn dữ liệu · Kết luận nhanh), chỉ xem.
 * Dùng ở màn kết quả Manager (M2) và màn Analyst xem ticket "Đã gửi". `audience` chỉ đổi chữ: chip trạng thái,
 * "Gửi bởi" trên thanh đầu (Analyst) và câu báo không có số liệu. Phần đang xem đọc từ store gate-part (thanh tab PartTabs ngay dưới "Lời diễn giải").
 */
export function PublishedReportBody({
  view,
  report: r,
  audience = "manager",
}: {
  view: TicketView;
  report: PublishedReport;
  audience?: "manager" | "analyst";
}) {
  // Phần đang xem: chọn ở thanh tab dưới "Lời diễn giải" (store gate-part). Mặc định: Manager → dashboard (sidebar đặt khi mở ticket),
  // Analyst → "all" (mặc định của store).
  const id = view.ticket.ticket_id;
  const part = useGatePart(id);
  // Analyst: rời ticket → về "Toàn bộ" (Manager do sidebar lo). Layout effect: dọn trước khi ticket mới đặt phần mặc định của nó.
  useLayoutEffect(() => (audience === "analyst" ? () => setGatePart(id, "all") : undefined), [audience, id]);
  const scroller = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  // Đổi phần: nếu đã cuộn quá đầu phần nội dung thì đưa nó về đầu khung.
  const shown = useRef(part);
  useEffect(() => {
    if (shown.current === part) return;
    shown.current = part;
    const box = scroller.current;
    const panel = panelRef.current;
    if (box && panel && box.scrollTop > panel.offsetTop) box.scrollTop = panel.offsetTop - 8;
  }, [part]);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  const { cards, charts } = buildDashboard(r);
  const deterministic = isDeterministicReport(r);
  // So sánh kỳ 1 domain: backend chỉ gửi lời diễn giải, không gửi số nào.
  const noNumbers = !deterministic && !r.rows.length && !r.comparisons?.length;
  // rows = []: Manager không có plan → số domain lấy từ `sources` (1 SourceRef / domain).
  const empty = emptyResultCopy({ audience, domains: r.sources.map((s) => s.domain) });
  const periods = deterministic ? [] : groupByPeriod(r.rows);
  // Có thể so nhiều chỉ số: mỗi chỉ số một bảng.
  const comparisons = [...new Set(r.comparisons?.map((c) => c.metric))].map((m) => r.comparisons!.filter((c) => c.metric === m));
  const paired = comparisons.length > 0;
  const take = quickTake(r);
  const showDash = part !== "tables";

  return (
    // Khung cao full: vùng nội dung cuộn riêng + chân trang "Kết luận nhanh" cố định ngoài vùng cuộn → nội dung không chui dưới thanh.
    <div className="app-bg flex min-h-0 min-w-0 flex-1 flex-col">
      <section ref={scroller} className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto" aria-label="Báo cáo">
        <div className={cn("@container mx-auto flex w-full max-w-[1600px] flex-col gap-5 px-4 sm:px-6 lg:px-8", take ? "pb-8" : "pb-5 lg:pb-7")}>
          {/* Đầu trang: icon · câu hỏi · trạng thái · người duyệt · giờ gửi. */}
          {/* Đầu trang 1 hàng: icon · câu hỏi (co lại, 1 dòng) | trạng thái · người duyệt · giờ. Màn hẹp: phần phải xuống dòng, thụt thẳng chữ. Kẻ mảnh dưới.
              Sát mép trên, cao đúng h-16 như thanh logo sidebar → vạch kẻ dưới thẳng hàng đáy thanh logo (màn hẹp 2 hàng: tối thiểu h-16, đệm dọc). */}
          <header className="-mb-1 flex min-h-16 min-w-0 shrink-0 flex-col justify-center gap-x-6 gap-y-1.5 border-b border-ink-line py-2.5 md:h-16 md:flex-row md:items-center md:py-0">
            <div className="flex min-w-0 flex-1 items-center gap-2.5">
              <OutlineBars className="size-[22px] shrink-0 text-report-icon" />
              <h1 className="min-w-0 truncate text-type-page font-semibold tracking-tight text-accent-strong" title={view.ticket.question}>
                {view.ticket.question}
              </h1>
            </div>
            <p className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 pl-8 text-type-meta text-ink-muted md:pl-0">
              <span className="inline-flex items-center gap-1 rounded-full bg-[#EAF8EF] px-2.5 py-0.5 font-semibold text-[#15803D] dark:border dark:border-[#4ADE80]/40 dark:bg-[#30D158]/15 dark:text-[#4ADE80]">
                <CheckCircle2 className="size-3.5" aria-hidden />
                {audience === "analyst" ? "Đã gửi" : "Đã có kết quả"}
              </span>
              <span>
                Duyệt bởi <b className="font-semibold text-accent-strong">{r.approved_by}</b>
              </span>
              {audience === "analyst" && (
                <span className="inline-flex items-center gap-4">
                  <span className="text-ink-muted/60" aria-hidden>
                    •
                  </span>
                  <span>
                    Gửi bởi <b className="font-semibold text-accent-strong">{view.ticket.created_by}</b>
                  </span>
                </span>
              )}
              <span className="inline-flex items-center gap-4">
                <span className="text-ink-muted/60" aria-hidden>
                  •
                </span>
                <span className="tabular-nums">
                  <span className="sr-only">Gửi lúc </span>
                  {formatDateTimeFull(r.published_at)}
                </span>
              </span>
            </p>
          </header>

          {/* Lời diễn giải: luôn hiện, mọi tab. */}
          <section className="flex gap-3 rounded-xl border border-report-line bg-report-summary px-5 py-4" aria-labelledby="report-summary">
            <BookOpenText className="mt-0.5 size-5 shrink-0 text-report-title dark:text-report-icon" aria-hidden />
            <div className="min-w-0 text-type-body text-report-body dark:text-report-summary-fg">
              <h2 id="report-summary" className="text-type-section font-semibold text-report-title">
                Lời diễn giải
              </h2>
              <p className="mt-1 font-medium whitespace-pre-line text-report-summary-fg">{r.summary_text}</p>
            </div>
          </section>

          {/* Tab cách "Lời diễn giải" xa hơn các khoảng khác (gap 20px + mt-4 = 36px). */}
          {!noNumbers && (
            <div className="mt-4">
              <PartTabs ticketId={id} part={part} parts={REPORT_TABS} label="Phần hiển thị của báo cáo" />
            </div>
          )}

          {noNumbers && (
            <div className={cn(CARD, "px-5 py-4 text-type-ui")}>
              <h2 className="font-semibold text-ink">Báo cáo này không kèm số liệu</h2>
              <p className="text-ink-muted">
                Hệ thống chỉ gửi phần diễn giải phía trên nên chưa có thẻ số, biểu đồ và bảng (không có nghĩa là kết quả bằng 0). Bảng thô chỉ có ở bước duyệt của Analyst.
              </p>
            </div>
          )}

          <div ref={panelRef} data-tour="part-content" className="flex flex-col gap-5">
            {/* Nhóm dashboard: thẻ số + biểu đồ xích gần nhau (12px); cách "Lời diễn giải" và bảng 20px để tách nhóm.
                Tab "Bảng chi tiết": ẩn cả nhóm (thẻ số lẫn biểu đồ). */}
            {showDash && (cards.length > 0 || charts.length > 0) && (
              <div className="flex flex-col gap-3">
                <DashboardCards cards={cards} />
                {charts.length > 0 && <DashboardCharts charts={charts} />}
              </div>
            )}

            {/* Các bảng · so sánh kỳ · nguồn dữ liệu: cao theo nội dung. Chỉ ẩn → giữ bộ lọc và bảng đang thu gọn. */}
            <div hidden={part === "dashboard"} className="grid gap-5 @min-[900px]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              {!noNumbers && (
                <div className={cn(CELL, !paired && "@min-[900px]:col-span-2")}>
                  {periods.map(([period, rows]) => {
                    const threshold = r.thresholds?.[period];
                    return (
                      <ReportBox
                        key={period}
                        title={`ROAS theo campaign ${periodTitle(period)}`}
                        icon={Table2}
                        action={threshold && <FlagPill on={onlyFlagged} onToggle={() => setOnlyFlagged((v) => !v)} />}
                      >
                        <RoasTable rows={rows} threshold={threshold} onlyFlagged={onlyFlagged && !!threshold} embedded />
                        {threshold && <ThresholdSentence t={threshold} className="space-y-1 border-t border-report-divider bg-report-sub px-4 py-2.5" />}
                      </ReportBox>
                    );
                  })}
                  {periods.length === 0 && (
                    <ReportBox title="Kết quả" icon={Table2} bodyClassName="p-4">
                      {deterministic ? (
                        // INT-02: metric_table / trend_table đóng băng lúc Gate 2 approve (rows = []). Manager không có plan → không có op.
                        <MetricResult metricTable={r.metric_table} trendTable={r.trend_table} />
                      ) : (
                        <ResultSection rows={[]} emptyTitle={empty.title} emptyHint={empty.hint} />
                      )}
                    </ReportBox>
                  )}
                </div>
              )}
              {paired && (
                <div className={CELL}>
                  {comparisons.map((items) => (
                    <ReportBox key={items[0].metric} title="So sánh kỳ" icon={ArrowLeftRight} aside={comparisonTitle(items[0])} bodyClassName="@min-[900px]:[&_table]:min-w-0">
                      <ComparisonTable items={items} rows={r.rows} embedded />
                    </ReportBox>
                  ))}
                </div>
              )}
              <div className={cn(CELL, "@min-[900px]:col-span-2")}>
                <ReportBox title="Nguồn dữ liệu" icon={Database} flat bodyClassName="grid gap-3 p-4 sm:grid-cols-2">
                  {r.sources.map((s) => (
                    <div key={s.domain + s.template_id} className="space-y-1.5 rounded-[10px] border border-report-divider bg-report-sub p-3">
                      <DomainChip domain={s.domain} />
                      <p className="text-type-note text-report-title">{s.metric_definition}</p>
                      <p className="text-type-meta text-report-muted">
                        Bảng: {s.tables.length ? <span className="font-mono text-type-label">{s.tables.join(", ")}</span> : <span className="italic">chưa khai báo</span>}
                      </p>
                      <p className="text-type-meta text-report-muted">
                        Mẫu: <code className="font-mono text-type-label">{s.template_id}</code>
                      </p>
                    </div>
                  ))}
                </ReportBox>
              </div>
            </div>
          </div>

        </div>
      </section>

      {/* Kết luận nhanh: chỉ khi có campaign bị cờ. Chân trang cố định (ngoài vùng cuộn), mọi tab, nền đặc cùng nền trang.
          Lớp mờ 32px ngay trên chân trang (phủ mép dưới vùng cuộn): nội dung mờ dần về nền trang trước khi tới thanh. */}
      {take && (
        <div className="relative shrink-0">
          <div className="app-bg-fade pointer-events-none absolute inset-x-0 bottom-full h-8" aria-hidden />
          <div className="mx-auto w-full max-w-[1600px] px-4 py-3 sm:px-6 lg:px-8">
            <section
              className="relative flex items-center gap-3.5 overflow-hidden rounded-[14px] border border-[#FED7AA] bg-[#FFF7ED] py-3 pr-4 pl-5 before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-brand-accent sm:pr-5 dark:border-report-line dark:bg-report-card"
              aria-labelledby="report-take"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-accent text-white" aria-hidden>
                <Lightbulb className="size-4" />
              </span>
              {(() => {
                // Số ROAS do mình ghép vào câu → tô cam trực tiếp, không cần tách bằng regex.
                const from = formatRoas(take.reported_roas!);
                const to = formatRoas(take.reconciled_roas!);
                const sentence = `${take.campaign_name} có mức chênh lớn (${from} → ${to}), cần kiểm tra đo lường và đối soát đơn hàng.`;
                return (
                  <div className="min-w-0 flex-1">
                    <h2 id="report-take" className="text-type-meta font-semibold tracking-[0.08em] text-[#C2410C] uppercase dark:text-[#FDBA74]">
                      Kết luận nhanh
                    </h2>
                    <p className="mt-0.5 line-clamp-2 text-type-body font-semibold text-[#0B1220] tabular-nums dark:text-[#F1F5FA]" title={sentence}>
                      {take.campaign_name} có mức chênh lớn (
                      <span className="font-bold text-[#C2410C] dark:text-[#FDBA74]">
                        {from} → {to}
                      </span>
                      ), cần kiểm tra đo lường và đối soát đơn hàng.
                    </p>
                  </div>
                );
              })()}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
