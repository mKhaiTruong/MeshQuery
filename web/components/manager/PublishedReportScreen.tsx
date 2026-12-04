"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeftRight, Database, FileSearch, FileText, Table2 } from "lucide-react";
import type { PublishedReport, TicketView } from "@/lib/contract";
import { useTicket } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull } from "@/lib/format";
import { emptyResultCopy, groupByPeriod } from "@/lib/evidence";
import { buildDashboard } from "@/lib/dashboard-rules";
import { useGatePart, useScrollToPart } from "@/lib/gate-part";
import { isDeterministicReport } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { Banner, Button, DomainChip, EmptyState, Skeleton } from "@/components/ui";
import { TicketStatusBadge } from "@/components/shell/TicketStatusBadge";
import { GateFrame, GateTicketBar } from "@/components/analyst/GateCommon";
import { BOX, FlagFilter, GateBox, SCROLL_BODY, TABLE_TEXT } from "@/components/analyst/GateBoxes";
import { ResultSection } from "@/components/report/ResultSection";
import { ComparisonTable, RoasTable, ThresholdSentence, comparisonTitle } from "@/components/report/RoasTable";
import { DashboardCards, DashboardCharts } from "@/components/report/Dashboard";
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
  return <Report key={ticketId} view={view} report={r} />;
}

/** "Bảng chi tiết", vùng nội dung ≥ 900px: bảng cao theo nội dung, thiếu chỗ thì cuộn bên trong; thu gọn thì không giãn. */
const FIT = "flex min-h-0 flex-col has-[h2>button[aria-expanded=true]]:grow";
const BODY = "min-h-0 overflow-y-auto";
const CELL = "flex min-h-0 min-w-0 flex-col gap-1.5";
/** Đường kẻ ngắn giữa các phần. */
const RULE = "mx-auto my-[5px] w-1/2 shrink-0 border-slate-400";

function Report({ view, report: r }: { view: TicketView; report: PublishedReport }) {
  // Phần đang xem, chọn ở sidebar.
  const part = useGatePart(view.ticket.ticket_id);
  const top = useScrollToPart(part);
  // "Dashboard" và "Toàn bộ": mọi khung cao theo nội dung, cả phần dưới thanh câu hỏi cuộn chung một thanh.
  const flow = part !== "tables";
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
  }, [part]);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  const { cards, charts } = buildDashboard(r);
  const deterministic = isDeterministicReport(r);
  // So sánh kỳ 1 domain: backend chỉ gửi lời diễn giải, không gửi số nào.
  const noNumbers = !deterministic && !r.rows.length && !r.comparisons?.length;
  // rows = []: Manager không có plan → số domain lấy từ `sources` (1 SourceRef / domain).
  const empty = emptyResultCopy({ audience: "manager", domains: r.sources.map((s) => s.domain) });
  const periods = deterministic ? [] : groupByPeriod(r.rows);
  // Có thể so nhiều chỉ số: mỗi chỉ số một bảng.
  const comparisons = [...new Set(r.comparisons?.map((c) => c.metric))].map((m) => r.comparisons!.filter((c) => c.metric === m));
  const paired = comparisons.length > 0;

  return (
    <section className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto" aria-label="Báo cáo">
      <GateFrame>
        <div ref={top} className={cn("shrink-0 px-(--gate-x) pt-2", flow && "sticky top-0 z-20 bg-canvas")}>
          <GateTicketBar
            ticket={view.ticket}
            version={
              <span className="inline-flex items-center gap-2.5">
                <TicketStatusBadge status="published" role="manager" />
                <span className="font-mono">
                  Duyệt bởi <b className="font-semibold text-fg">{r.approved_by}</b> · {formatDateTimeFull(r.published_at)}
                </span>
              </span>
            }
          />
        </div>

        {/* flow: cuộn ở đây. Bảng chi tiết: màn quá thấp mới cuộn cả khung. */}
        <div
          ref={body}
          className={cn(
            "flex flex-col gap-1.5 px-(--gate-x) pb-3",
            flow
              ? cn("pt-4", SCROLL_BODY)
              : "flex-1 pt-1.5 @min-[900px]:min-h-[420px]",
          )}
        >
          {flow && (
            <>
              <section className={cn(BOX, "shrink-0 border-x-4 border-x-brand-600 px-[13px] pt-2.5 pb-3 text-[13px] leading-5")}>
                <h2 className="mb-1 flex items-center gap-2 font-semibold text-primary">
                  <FileText className="size-[15px] shrink-0" aria-hidden />
                  Lời diễn giải
                </h2>
                <p className="whitespace-pre-line">{r.summary_text}</p>
              </section>
              {cards.length > 0 && <hr className={RULE} />}
              <DashboardCards cards={cards} />
              {charts.length > 0 && <DashboardCharts charts={charts} />}
            </>
          )}

          {noNumbers && (
            <div className={cn(BOX, "shrink-0 px-4 py-3 text-[13px] leading-5")}>
              <h2 className="font-semibold">Báo cáo này không kèm số liệu</h2>
              <p className="text-fg-subtle">
                Hệ thống chỉ gửi phần diễn giải{flow && " phía trên"} nên chưa có thẻ số, biểu đồ và bảng (không có nghĩa là kết quả bằng 0). Bảng thô chỉ có ở bước duyệt của Analyst.
              </p>
            </div>
          )}

          {/* Thẻ số / biểu đồ đã chừa 10px phía dưới cho bóng → bù lại để đường kẻ cách đều như các đường khác. */}
          {part === "all" && (cards.length > 0 || charts.length > 0) && <hr className={cn(RULE, "-mt-[5px]!")} />}

          {/* Các bảng · so sánh kỳ · nguồn dữ liệu. Chỉ ẩn → giữ bộ lọc và bảng đang thu gọn. */}
          <div
            hidden={part === "dashboard"}
            className={cn(
              "grid gap-1.5 @min-[900px]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]",
              flow ? "shrink-0" : "@min-[900px]:min-h-0 @min-[900px]:flex-1 @min-[900px]:content-start @min-[900px]:grid-rows-[minmax(0,max-content)_minmax(0,max-content)]",
            )}
          >
            {!noNumbers && (
              <div className={cn(CELL, !flow && periods.length > 1 && "overflow-y-auto", !paired && "@min-[900px]:col-span-2")}>
                {periods.map(([period, rows]) => {
                  const threshold = r.thresholds?.[period];
                  return (
                    <GateBox
                      key={period}
                      title="ROAS theo campaign"
                      icon={Table2}
                      tone="teal"
                      aside={<span className="shrink-0 text-xs text-fg-subtle">{period}</span>}
                      action={threshold && <FlagFilter on={onlyFlagged} onToggle={() => setOnlyFlagged((v) => !v)} />}
                      className={cn(FIT, periods.length > 1 && "shrink-0")}
                      bodyClassName={cn(BODY, TABLE_TEXT)}
                    >
                      <RoasTable rows={rows} threshold={threshold} onlyFlagged={onlyFlagged && !!threshold} embedded />
                      {threshold && <ThresholdSentence t={threshold} className="space-y-1 border-t border-border bg-canvas px-4 py-2" />}
                    </GateBox>
                  );
                })}
                {periods.length === 0 && (
                  <GateBox title="Kết quả" icon={Table2} tone="teal" className={FIT} bodyClassName={cn(BODY, "p-4", TABLE_TEXT)}>
                    {deterministic ? (
                      // INT-02: metric_table / trend_table đóng băng lúc Gate 2 approve (rows = []). Manager không có plan → không có op.
                      <MetricResult metricTable={r.metric_table} trendTable={r.trend_table} />
                    ) : (
                      <ResultSection rows={[]} emptyTitle={empty.title} emptyHint={empty.hint} />
                    )}
                  </GateBox>
                )}
              </div>
            )}
            {paired && (
              <div className={cn(CELL, !flow && comparisons.length > 1 && "overflow-y-auto")}>
                {comparisons.map((items) => (
                  <GateBox
                    key={items[0].metric}
                    title="So sánh kỳ"
                    icon={ArrowLeftRight}
                    tone="teal"
                    aside={<span className="truncate text-xs text-fg-subtle">{comparisonTitle(items[0])}</span>}
                    className={cn(FIT, comparisons.length > 1 && "shrink-0")}
                    bodyClassName={cn(BODY, TABLE_TEXT, "@min-[900px]:[&_table]:min-w-0")}
                  >
                    <ComparisonTable items={items} rows={r.rows} embedded />
                  </GateBox>
                ))}
              </div>
            )}
            {part === "all" && !noNumbers && <hr className={cn(RULE, "@min-[900px]:col-span-2")} />}
            <div className={cn(CELL, "@min-[900px]:col-span-2")}>
              <GateBox title="Nguồn dữ liệu" icon={Database} className={FIT} bodyClassName={cn(BODY, "grid grid-cols-[repeat(auto-fit,minmax(min(280px,100%),1fr))] gap-x-6 gap-y-3 px-4 pt-2.5 pb-3")}>
                {r.sources.map((s) => (
                  <div key={s.domain + s.template_id} className="space-y-1">
                    <DomainChip domain={s.domain} />
                    <p>{s.metric_definition}</p>
                    <p className="text-xs text-fg-subtle">
                      Bảng: {s.tables.length ? s.tables.join(", ") : <span className="italic">chưa khai báo</span>}
                    </p>
                    <p className="text-xs text-fg-subtle">
                      Mẫu: <code>{s.template_id}</code>
                    </p>
                  </div>
                ))}
              </GateBox>
            </div>
          </div>
        </div>
      </GateFrame>
    </section>
  );
}
