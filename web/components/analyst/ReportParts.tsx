"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { CheckCircle2, ChevronRight, ChevronsUp, ClipboardList, MinusCircle, XCircle } from "lucide-react";
import type { CheckResult, DomainResult, Ticket } from "@/lib/contract";
import { usePlan } from "@/hooks/tickets";
import { ApiRequestError } from "@/lib/api-error";
import { type SummaryMode } from "@/lib/ticket-selectors";
import { cellNumber, formatCell, formatDateTimeFull } from "@/lib/format";
import { TONE_CLASS, domainLabel, ticketBadge } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui";
import { GATE_PILL } from "./GateCommon";
import { BOX_PILL, GateBox } from "./GateBoxes";
import { PlanOverview, QueryBlocks, QueryRow } from "./PlanParts";

/**
 * Đầu cột trái (mockup kết quả Manager): trạng thái · ưu tiên · giờ tạo | câu hỏi lớn (xuống dòng) | "Đã làm rõ" | phiên bản · người tạo.
 */
export function ReportHeader({ ticket, version, clarifications }: { ticket: Ticket; version: string; clarifications?: string[] }) {
  const badge = ticketBadge(ticket.status, "analyst");
  const clarified = clarifications?.filter((c) => c.trim()).join(" · ");
  const dot = (
    <span className="text-ink-muted/60" aria-hidden>
      •
    </span>
  );
  return (
    <header className="space-y-2.5 border-b border-ink-line pb-4">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-muted">
        {badge.label && <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 font-semibold", TONE_CLASS[badge.tone])}>{badge.label}</span>}
        {ticket.priority === "high" && (
          <span className="inline-flex items-center gap-1 rounded-full bg-[#FFEFF1] px-2.5 py-0.5 font-semibold text-[#E11D48] dark:bg-[#F87171]/15 dark:text-[#FCA5A5]">
            <ChevronsUp className="size-3.5" aria-hidden />
            Ưu tiên Cao
          </span>
        )}
        <span className="tabular-nums">
          <span className="sr-only">Tạo lúc </span>
          {formatDateTimeFull(ticket.created_at)}
        </span>
      </p>
      <h1 className="text-[28px] leading-9 font-bold tracking-tight break-words text-accent-strong">{ticket.question}</h1>
      {clarified && (
        <p className="text-xs leading-5 text-ink-muted">
          <span className="font-medium">Đã làm rõ:</span> {clarified}
        </p>
      )}
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted">
        <span className="whitespace-nowrap">{version}</span>
        {dot}
        <span>
          Tạo bởi <b className="font-semibold text-accent-strong">{ticket.created_by}</b>
        </span>
      </p>
    </header>
  );
}

const CHECK_TEXT: Record<CheckResult | "skipped", string> = { pass: "đạt", fail: "không đạt", skipped: "chưa chạy" };

/** Kiểm tra tự động ở góc trái thanh đáy: đạt = xanh, không đạt = nền đỏ + chữ, chưa chạy = xám. */
export function Check({ label, v }: { label: string; v: CheckResult | "skipped" }) {
  const Icon = v === "pass" ? CheckCircle2 : v === "fail" ? XCircle : MinusCircle;
  return (
    <span
      className={cn(
        GATE_PILL,
        v === "pass" && "border-success/20 bg-success-soft text-success",
        v === "fail" && "border-danger bg-danger font-semibold text-white",
        v === "skipped" && "border-border bg-canvas text-fg-subtle",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
      <span className={cn(v === "pass" && "sr-only")}>{CHECK_TEXT[v]}</span>
    </span>
  );
}

/** 1 mục dữ liệu thô, mặc định đóng: mũi tên + tên đậm · `right` là trạng thái lỗi. Tiêu đề dính đỉnh khi cuộn. */
function Disclosure({ title, right, children }: { title: string; right?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  // Vừa mở → cuộn mục này lên đầu mảng để thấy được nhiều nội dung nhất (không cuộn cả trang).
  useEffect(() => {
    const el = ref.current;
    const body = el?.parentElement;
    if (open && el && body) body.scrollTop += el.getBoundingClientRect().top - body.getBoundingClientRect().top;
  }, [open]);
  return (
    <div ref={ref}>
      <h3 className="sticky top-0 z-10 bg-surface">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
          className="flex h-7 w-full items-center gap-2.5 px-4 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600"
        >
          <ChevronRight className={cn("size-4 shrink-0 text-fg-subtle transition-transform motion-reduce:transition-none", open && "rotate-90")} aria-hidden />
          <span className="truncate text-[13px] leading-5 font-semibold text-fg">{title}</span>
          {right && <span className="ml-auto flex shrink-0">{right}</span>}
        </button>
      </h3>
      <div id={id} hidden={!open} className="border-t border-border">
        {open && children}
      </div>
    </div>
  );
}

/** Domain có nhiều bảng thô → thêm kỳ sau tên; không rõ kỳ hoặc trùng kỳ → thêm mã truy vấn. */
export function rawTitle(r: DomainResult, all: DomainResult[]): string {
  const name = `Bảng thô ${domainLabel(r.domain)}`;
  const same = all.filter((x) => x.domain === r.domain);
  if (same.length < 2) return name;
  const period = (x: DomainResult) => {
    const col = x.columns.indexOf("period");
    const values = new Set(col < 0 ? [] : x.rows.map((row) => String(row[col])));
    return values.size === 1 ? [...values][0] : null;
  };
  const own = period(r);
  return `${name} · ${own && same.filter((x) => period(x) === own).length === 1 ? own : r.query_id}`;
}

export const SourceError = () => <span className={cn(BOX_PILL, "bg-danger-soft text-danger")}>Lỗi nguồn</span>;

export function RawResult({ r, title }: { r: DomainResult; title: string }) {
  return (
    <Disclosure title={title} right={r.status === "source_error" && <SourceError />}>
      <RawTable r={r} />
    </Disclosure>
  );
}

/** `large` ("Đối chiếu"): chữ lớn hơn, cột số thẳng hàng với tiêu đề cột. */
export function RawTable({ r, large }: { r: DomainResult; large?: boolean }) {
  const pad = large ? "px-3 first:pl-4 last:pr-4" : "px-3";
  const numeric = r.columns.map((_, j) => r.rows.some((row) => cellNumber(row[j]) !== null));
  return (
    <div className="scrollbar-subtle overflow-x-auto">
      <table className={cn("w-full whitespace-nowrap", large ? "text-[13px] leading-5" : "text-xs")}>
        <thead className="bg-canvas text-fg-subtle">
          <tr>
            {r.columns.map((c, j) => (
              <th key={c} scope="col" className={cn(pad, "py-1.5 font-mono font-medium", large && "text-xs", large && numeric[j] ? "text-right" : "text-left")}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.rows.map((row, i) => (
            <tr key={i} className="border-t border-divider">
              {row.map((v, j) => (
                <td key={j} className={cn(pad, "py-1.5 tabular-nums", large && numeric[j] ? "text-right font-mono" : cellNumber(v) !== null && "text-right")}>
                  {formatCell(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Hướng dẫn khi draft không trình bày lại được (409), chỉ gợi ý việc UI + backend cho làm (issue #77):
 * INT-02 có lời → Duyệt bản hiện tại hoặc Từ chối; INT-02 chưa có lời → chỉ còn Từ chối; còn lại → tự sửa lời.
 */
export function cannotRegenerateHint(mode: SummaryMode): string {
  if (mode === "locked")
    return "Bản nháp hiện tại giữ nguyên. Lời diễn giải do hệ thống viết từ bảng số và đã khớp số liệu nên không cần sửa: bấm Duyệt để gửi Manager, hoặc Từ chối.";
  if (mode === "unavailable")
    return "Bản nháp hiện tại giữ nguyên nhưng chưa có lời diễn giải và không nhập tay được, nên chỉ còn Từ chối.";
  return "Bản nháp hiện tại giữ nguyên. Hãy tự sửa lời diễn giải rồi Duyệt, hoặc Từ chối.";
}

/** INT-02 chưa có lời: backend từ chối mọi lời nhập tay → Yêu cầu sửa nếu còn trình bày lại được, không thì Từ chối (issue #77). */
export function unavailableHint(regenerable: boolean, failedCheck: string): string {
  const why = "Lời của loại báo cáo này chỉ do hệ thống viết từ bảng số, không nhập tay được.";
  return regenerable
    ? `${why} Bấm Yêu cầu sửa để hệ thống trình bày lại, hoặc Từ chối.`
    : `${why} ${failedCheck} không đạt nên bản nháp cũng không trình bày lại được: chỉ còn Từ chối.`;
}

/**
 * 422 khi approve do lời diễn giải: `invalid_request` (thiếu lời / số không khớp evidence — PR #48, #50)
 * hoặc `validation` (Pydantic, vd quá 8000 ký tự). Ticket, draft, revision không đổi → sửa lời rồi gửi lại.
 */
export function summaryRejected(e: ApiRequestError): boolean {
  return e.status === 422 && (e.body.code === "invalid_request" || e.isValidation);
}

/** Thu gọn sẵn, chỉ tải plan khi mở. */
export function ExecutedPlan({ ticketId, revision }: { ticketId: string; revision: number }) {
  const [opened, setOpened] = useState(false);
  const q = usePlan(ticketId, opened);
  return (
    <GateBox
      title="Plan đã chạy"
      icon={ClipboardList}
      look="report"
      index={1}
      defaultOpen={false}
      onOpen={() => setOpened(true)}
      aside={<span className="truncate text-xs text-fg-subtle">Revision {revision} · Đã duyệt ở Gate 1</span>}
      bodyClassName=""
    >
      {q.data ? (
        <div className="space-y-2 bg-canvas p-3">
          <PlanOverview plan={q.data} />
          <div>
            <h3 className="px-1 pt-1 pb-2 text-[13px] leading-5 font-semibold text-fg">Truy vấn ({q.data.queries.length})</h3>
            <QueryBlocks queries={q.data.queries} render={(x) => <QueryRow key={x.query_id} query={x} readonly />} />
          </div>
        </div>
      ) : q.isError ? (
        <p className="px-4 py-3 text-fg-muted">Không tải được plan.</p>
      ) : (
        <div className="px-4 py-3">
          <Skeleton className="h-60 w-full" />
        </div>
      )}
    </GateBox>
  );
}
