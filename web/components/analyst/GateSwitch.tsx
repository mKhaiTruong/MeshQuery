"use client";
import { FileSearch } from "lucide-react";
import type { TicketView } from "@/lib/contract";
import { useTicket } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { screenFor } from "@/lib/ticket-selectors";
import { formatDateTimeFull } from "@/lib/format";
import { Banner, Button, Card, EmptyState, Skeleton } from "@/components/ui";
import { TicketStatusBadge } from "@/components/shell/TicketStatusBadge";
import { PlanApprovalScreen } from "./PlanApprovalScreen";
import { ReportApprovalScreen } from "./ReportApprovalScreen";

/** Chọn A1 / A2 / chỉ đọc theo ticket.status (ui-flow mục 1). */
export function GateSwitch({ ticketId }: { ticketId: string }) {
  const q = useTicket(ticketId);

  if (q.isLoading)
    return (
      <div className="space-y-4 p-6">
        <Skeleton className="h-7 w-2/3" />
        <Skeleton className="h-5 w-1/2" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  if (q.isError)
    return q.error instanceof ApiRequestError && q.error.status === 404 ? (
      <EmptyState icon={<FileSearch className="size-8" />} title="Không tìm thấy ticket" />
    ) : (
      <div className="p-6">
        <Banner tone="danger" title="Không tải được ticket" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      </div>
    );

  const view = q.data!;
  const screen = screenFor("analyst", view);
  if (screen === "A1") return <PlanApprovalScreen key={view.ticket.ticket_id} view={view} />;
  // Key gồm draft revision: stub giữ nguyên report_id khi Gate 2 revise → vẫn phải remount để reset lời đã sửa.
  if (screen === "A2")
    return (
      <ReportApprovalScreen
        key={`${view.ticket.ticket_id}-${view.draft_report?.report_id}-${view.draft_report?.revision ?? 1}`}
        view={view}
      />
    );
  return <ReadonlyTicket view={view} />;
}

function ReadonlyTicket({ view }: { view: TicketView }) {
  const t = view.ticket;
  return (
    <div className="mx-auto w-full max-w-3xl p-6">
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="min-w-0 flex-1 text-base font-semibold">❝ {t.question} ❞</h1>
          <TicketStatusBadge status={t.status} role="analyst" priority={t.priority} />
        </div>
        <p className="text-xs text-fg-muted">
          {t.created_by} · {formatDateTimeFull(t.created_at)} · chỉ đọc
        </p>
        {t.status === "rejected" && <p className="text-sm">Lý do từ chối: {t.feedback}</p>}
        {(t.status === "unsupported" || t.status === "needs_clarification") && view.error && (
          <p className="text-sm text-fg-subtle">
            {view.error.message}
            {view.error.suggestions && ` — lựa chọn: ${view.error.suggestions.join(" · ")}`}
          </p>
        )}
        {t.status === "needs_clarification" && <p className="text-sm text-fg-muted">Đang chờ Manager chọn câu trả lời.</p>}
        {t.status === "published" && view.published_report && (
          <p className="text-sm">
            Đã publish bởi {view.published_report.approved_by} lúc {formatDateTimeFull(view.published_report.published_at)}.
          </p>
        )}
      </Card>
    </div>
  );
}
