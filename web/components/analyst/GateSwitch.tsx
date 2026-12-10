"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, FileSearch, Info, XCircle, type LucideIcon } from "lucide-react";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { usePlan, useTicket, useTickets } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { reachedAnalyst, screenFor } from "@/lib/ticket-selectors";
import { TONE_CLASS, ticketBadge } from "@/lib/copy";
import { formatDateTimeFull } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Banner, Button, EmptyState, Skeleton } from "@/components/ui";
import { GateHeader } from "./GateCommon";
import { PlanApprovalScreen } from "./PlanApprovalScreen";
import { ReportApprovalScreen } from "./ReportApprovalScreen";
import { PublishedReportBody } from "@/components/manager/PublishedReportScreen";

/** Chọn A1 / A2 / chỉ đọc theo ticket.status (ui-flow mục 1). */
export function GateSwitch({ ticketId }: { ticketId: string }) {
  const q = useTicket(ticketId);
  // Ticket Gate 1: tải plan cùng lúc (danh sách ở sidebar đã cho biết trạng thái) và chỉ mở màn khi có đủ cả hai.
  const listed = useTickets().data?.find((v) => v.ticket.ticket_id === ticketId);
  const known = q.data ?? listed;
  const gate = known && screenFor("analyst", known);
  const gate1 = gate === "A1";
  const planQ = usePlan(ticketId, gate1);

  // Màn đã mở thì giữ nguyên dù plan tải lại (Revise xóa plan cũ khỏi cache): không mount lại, không mất dialog / toast.
  const [openedId, setOpenedId] = useState<string | null>(null);
  useEffect(() => {
    if (!gate1) setOpenedId(null);
    else if (planQ.isFetched) setOpenedId(ticketId);
  }, [gate1, planQ.isFetched, ticketId]);

  // Câu hỏi chưa tới Analyst (chưa rõ / không hỗ trợ) → về hàng đợi.
  const router = useRouter();
  const away = !!q.data && !reachedAnalyst(q.data);
  useEffect(() => {
    if (away) router.replace("/queue");
  }, [away, router]);
  if (away) return null;

  if (q.isLoading || (gate1 && planQ.isLoading && openedId !== ticketId))
    return (
      <div className={cn("space-y-4 p-6", (gate1 || gate === "A2") && "gate-wait")}>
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

  return <OpenTicket key={q.data!.ticket.ticket_id} view={q.data!} planQ={planQ} />;
}

/** Đủ lâu để animation mở màn (.gate-enter, 520ms) chạy xong. */
const ENTER_MS = 600;

/** Key theo ticket: animation chỉ chạy lúc mở ticket, không chạy lại khi revision mới làm màn bên trong mount lại. */
function OpenTicket({ view, planQ }: { view: TicketView; planQ: ReturnType<typeof usePlan> }) {
  const [entering, setEntering] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setEntering(false), ENTER_MS);
    return () => clearTimeout(t);
  }, []);

  const screen = screenFor("analyst", view);
  if (screen === "A1") return <PlanApprovalScreen view={view} planQ={planQ} entering={entering} />;
  // Key gồm draft revision: stub giữ nguyên report_id khi Gate 2 revise → vẫn phải remount để reset lời đã sửa.
  if (screen === "A2")
    return <ReportApprovalScreen key={`${view.draft_report?.report_id}-${view.draft_report?.revision ?? 1}`} view={view} entering={entering} />;
  // Đã gửi: xem đầy đủ báo cáo như phần "Toàn bộ" của màn kết quả Manager, chỉ xem.
  if (view.ticket.status === "published" && view.published_report) return <PublishedReportBody view={view} report={view.published_report} audience="analyst" />;
  return <ReadonlyTicket view={view} />;
}

/** Icon dải đáy theo trạng thái chỉ đọc. */
const READONLY_ICON: Partial<Record<TicketStatus, LucideIcon>> = {
  published: CheckCircle2,
  rejected: XCircle,
};

function ReadonlyTicket({ view }: { view: TicketView }) {
  const t = view.ticket;
  const b = ticketBadge(t.status, "analyst");
  const Icon = READONLY_ICON[t.status] ?? Info;
  const lines: string[] = [];
  if (t.status === "rejected") lines.push(`Lý do từ chối: ${t.feedback ?? ""}`);
  if (t.status === "published" && view.published_report)
    lines.push(`Đã publish bởi ${view.published_report.approved_by} lúc ${formatDateTimeFull(view.published_report.published_at)}.`);
  // Không có chi tiết → vẫn nói rõ trạng thái.
  if (lines.length === 0) lines.push(b.label);
  return (
    <div className="mx-auto w-full max-w-[960px] px-6 py-6">
      <GateHeader
        ticket={t}
        footer={
          // Dải đáy theo màu trạng thái.
          <div className={cn("flex items-start gap-2.5 border-t border-border px-5 py-3 text-sm", TONE_CLASS[b.tone])}>
            <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
            <div className="min-w-0 space-y-1">
              {lines.map((l) => (
                <p key={l}>{l}</p>
              ))}
            </div>
          </div>
        }
      />
    </div>
  );
}
