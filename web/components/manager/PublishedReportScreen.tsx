"use client";
import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronLeft, FileSearch, Flag } from "lucide-react";
import { useTicket } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull, formatRoas } from "@/lib/format";
import { emptyResultCopy, groupByPeriod } from "@/lib/evidence";
import { Banner, Button, Card, DomainChip, EmptyState, Skeleton } from "@/components/ui";
import { TicketStatusBadge } from "@/components/shell/TicketStatusBadge";
import { ResultSection } from "@/components/report/ResultSection";
import { RoasPairChart } from "@/components/report/RoasPairChart";
import { MetricResult } from "@/components/report/MetricResult";
import { isDeterministicReport } from "@/lib/metric";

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
      <div className="mx-auto w-full max-w-5xl space-y-4 px-6 py-6">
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
  const periods = groupByPeriod(r.rows);
  const mainPeriod = periods[0]?.[0];
  const th = mainPeriod ? r.thresholds?.[mainPeriod] : undefined;
  const flagged = r.rows.filter((x) => x.flagged && x.period === mainPeriod).length;
  // rows = []: Manager không có plan → số domain lấy từ `sources` (1 SourceRef / domain).
  const empty = emptyResultCopy({ audience: "manager", domains: r.sources.map((s) => s.domain) });

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-5 px-6 py-6">
        <Link href="/tickets" className="inline-flex items-center gap-1 text-sm text-fg-subtle hover:text-fg">
          <ChevronLeft className="size-4" aria-hidden />
          Quay lại danh sách
        </Link>
        <div>
          <div className="flex flex-wrap items-start gap-3">
            <h1 className="min-w-0 flex-1 text-lg font-semibold">{view.ticket.question}</h1>
            <TicketStatusBadge status="published" role="manager" />
          </div>
          <p className="mt-1 text-xs text-fg-muted">
            Duyệt bởi {r.approved_by} · {formatDateTimeFull(r.published_at)}
          </p>
        </div>

        <Card>
          <p className="text-sm leading-6 whitespace-pre-line">{r.summary_text}</p>
        </Card>

        {th && (
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Cần chú ý" value={`${flagged} campaign`} icon={<Flag className="size-4 fill-flag text-flag" aria-hidden />} />
            <Stat label="Campaign có chi tiêu" value={String(th.campaigns_with_spend)} />
            <Stat label="Trung vị Reported ROAS" value={formatRoas(th.reported_roas_median)} />
          </div>
        )}

        {mainPeriod && (
          <Card>
            <h2 className="mb-2 text-sm font-semibold">Reported vs Reconciled ROAS theo campaign — {mainPeriod}</h2>
            <RoasPairChart rows={periods[0][1]} median={th?.reported_roas_median} />
          </Card>
        )}

        <Card>
          <h2 className="mb-3 text-sm font-semibold">{isDeterministicReport(r) ? "Kết quả chi tiết" : "Bảng chi tiết"}</h2>
          {isDeterministicReport(r) ? (
            // INT-02: metric_table / trend_table đóng băng lúc Gate 2 approve (rows = []). Manager không có plan → không có op.
            <MetricResult metricTable={r.metric_table} trendTable={r.trend_table} chart />
          ) : (
            <ResultSection
              rows={r.rows}
              thresholds={r.thresholds}
              comparisons={r.comparisons}
              emptyTitle={empty.title}
              emptyHint={empty.hint}
            />
          )}
        </Card>

        <section>
          <h2 className="mb-2 text-sm font-semibold">Nguồn dữ liệu</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {r.sources.map((s) => (
              <Card key={s.domain + s.template_id} className="space-y-2 p-4">
                <DomainChip domain={s.domain} />
                <p className="text-xs text-fg-subtle">
                  <span className="font-medium text-fg">Bảng:</span>{" "}
                  {s.tables.length ? s.tables.join(", ") : <span className="italic">chưa khai báo</span>}
                </p>
                <p className="text-sm">{s.metric_definition}</p>
                <p className="text-xs text-fg-muted">
                  Mẫu: <code>{s.template_id}</code>
                </p>
              </Card>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

function Stat({ label, value, icon }: { label: string; value: string; icon?: React.ReactNode }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className="mt-1 flex items-center gap-2 text-2xl font-semibold tabular-nums">
        {icon}
        {value}
      </div>
    </Card>
  );
}
