"use client";
import { useEffect, useId, useLayoutEffect, useRef, useState, type FocusEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { BarChart3, LayoutGrid, type LucideIcon } from "lucide-react";
import type { Ticket, TicketView } from "@/lib/contract";
import { TONE_CLASS, ticketBadge, type Tone } from "@/lib/copy";
import { formatDateTime } from "@/lib/format";
import { setGatePart, useGatePart, type GatePart } from "@/lib/gate-part";
import { cn } from "@/lib/cn";
import { Badge } from "@/components/ui";

/** Phần dùng chung của sidebar Analyst (QueuePanel) và Manager (Sidebar). */

/** Hàng tiêu đề danh sách: cùng chiều cao và lề cho mọi mục. */
export const HEADING = "flex h-8 w-full items-center gap-1";

/** Icon + chữ đậm 13px + số lượng trong pill (nếu có). */
export function ListTitle({ icon, label, count }: { icon: ReactNode; label: string; count?: ReactNode }) {
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      {icon}
      <span className="truncate text-[13px] font-semibold text-sidebar-fg">{label}</span>
      {count !== undefined && (
        <span className="shrink-0 rounded-full bg-sidebar-line px-1.5 py-px text-xs font-semibold text-sidebar-fg tabular-nums">{count}</span>
      )}
    </span>
  );
}

/**
 * Khối sáng hơn nền sidebar. `lit` (Manager: có kết quả · Analyst: đang mở): viền sáng, nền như khối thường.
 * Luôn có viền 1px + lề 11px → chữ không xê dịch. Vòng focus vẽ vào trong vì khối nằm trong vùng cuộn.
 */
export const blockClass = (lit: boolean, clickable = true) =>
  cn(
    "sidebar-tones rounded-[var(--radius-md)] border bg-sidebar-card px-[11px] text-[13px] leading-[18px] font-normal text-sidebar-fg transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent",
    lit ? "border-sidebar-accent" : "border-sidebar-line",
    clickable ? cn("hover:bg-sidebar-hover", !lit && "hover:border-sidebar-line-strong") : "cursor-default",
  );

/** Ruột khối ticket: câu hỏi (1 dòng, xem đủ ở thẻ nổi) + dòng phụ nhãn trạng thái · icon | thời gian. */
export function TicketBlockBody({
  ticket,
  label,
  tone,
  muted,
  icons,
}: {
  ticket: Ticket;
  label: string;
  tone: Tone;
  /** Ticket không bấm được: chữ mờ hơn. */
  muted?: boolean;
  icons?: ReactNode;
}) {
  const [time, date] = formatDateTime(ticket.created_at).split(" "); // "09:10 21/11"
  return (
    <>
      <p className={cn("truncate", muted && "text-sidebar-muted")}>{ticket.question}</p>
      <p className="mt-[7px] flex items-baseline gap-2 text-xs leading-4 text-sidebar-muted">
        <span className={cn("shrink-0 rounded-full px-1 text-[11px] leading-3.5 font-medium", TONE_CLASS[tone])}>{label}</span>
        {icons}
        <span className="ml-auto min-w-0 truncate font-mono text-[11px] leading-3.5">
          {time}
          {date && <span className="mx-1.5 opacity-50">·</span>}
          {date}
        </span>
      </p>
    </>
  );
}

export type TicketPart = { id: GatePart; label: string; icon: LucideIcon };
export const DASHBOARD_PART: TicketPart = { id: "dashboard", label: "Dashboard", icon: BarChart3 };
export const ALL_PART: TicketPart = { id: "all", label: "Toàn bộ", icon: LayoutGrid };

/**
 * Ticket đang mở: chọn phần hiện ở màn bên phải. Đóng ticket (hoặc ticket bị lọc khỏi danh sách) → về "Toàn bộ". `initial`: phần hiện khi vừa mở ticket.
 * Có `onPick` = ticket chưa mở: chưa mục nào được chọn, bấm mục thì gọi `onPick`.
 */
export function TicketParts({ ticketId, parts, initial = "all", onPick }: { ticketId: string; parts: TicketPart[]; initial?: GatePart; onPick?(part: GatePart): void }) {
  const open = !onPick;
  const part = useGatePart(ticketId);
  const ref = useRef<HTMLDivElement>(null);
  // Trước khi vẽ → không nháy "Toàn bộ".
  useLayoutEffect(() => {
    if (!open) return;
    setGatePart(ticketId, initial);
    return () => setGatePart(ticketId, "all");
  }, [ticketId, initial, open]);
  useEffect(() => {
    if (open) ref.current?.scrollIntoView({ block: "nearest" }); // ticket cuối danh sách: 3 mục không bị khuất
  }, [ticketId, open]);
  return (
    <div ref={ref} role="group" aria-label="Phần hiển thị của ticket" className="animate-fade-in mt-1 ml-3 scroll-mb-5 space-y-0.5 border-l border-sidebar-line-strong pl-2">
      {parts.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          aria-pressed={open ? part === id : undefined}
          onClick={() => (onPick ? onPick(id) : setGatePart(ticketId, id))}
          className="flex h-7 w-full items-center gap-2 rounded-[var(--radius-sm)] px-2 text-left text-[13px] text-sidebar-fg transition-colors hover:bg-sidebar-hover focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent aria-pressed:bg-sidebar-hover aria-pressed:font-semibold aria-pressed:text-white"
        >
          <Icon className="size-3.5 shrink-0" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}

/**
 * Trỏ / focus vào khối ticket → thẻ nổi có đủ câu hỏi + trạng thái; Esc để đóng.
 * Gắn `tipProps(id)` vào khối, `onScroll` vào vùng cuộn và render `tip`.
 */
export function useTicketTip(items: TicketView[], role: "manager" | "analyst") {
  const tipId = useId();
  const [at, setAt] = useState<{ id: string; el: HTMLElement; rect: DOMRect } | null>(null);
  // Lấy ticket từ danh sách mới nhất → badge trong thẻ nổi đổi theo khi trạng thái đổi.
  const view = at && items.find((v) => v.ticket.ticket_id === at.id);

  useEffect(() => {
    if (!at) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setAt(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [at]);

  const show = (id: string, el: HTMLElement) => setAt({ id, el, rect: el.getBoundingClientRect() });
  return {
    tipProps: (id: string) => ({
      "aria-describedby": at?.id === id ? tipId : undefined,
      onMouseEnter: (e: MouseEvent<HTMLElement>) => show(id, e.currentTarget),
      onMouseLeave: () => setAt(null),
      onFocus: (e: FocusEvent<HTMLElement>) => show(id, e.currentTarget),
      onBlur: () => setAt(null),
    }),
    onScroll: () => setAt((t) => t && { ...t, rect: t.el.getBoundingClientRect() }),
    tip: at && view ? <TicketTip id={tipId} view={view} role={role} rect={at.rect} /> : null,
  };
}

/** Thẻ nổi bên phải mục. Portal + fixed → không bị vùng cuộn cắt; mục ở nửa dưới màn thì thẻ mọc lên trên. */
function TicketTip({ id, view, role, rect }: { id: string; view: TicketView; role: "manager" | "analyst"; rect: DOMRect }) {
  const b = ticketBadge(view.ticket.status, role);
  const left = rect.right + 12;
  const vertical = rect.top > window.innerHeight / 2 ? { bottom: Math.max(8, window.innerHeight - rect.bottom) } : { top: Math.max(8, rect.top) };
  return createPortal(
    <div
      role="tooltip"
      id={id}
      style={{ left, maxWidth: `min(18rem, calc(100vw - ${left + 8}px))`, ...vertical }}
      className="animate-fade-in pointer-events-none fixed z-50 w-max rounded-[var(--radius-md)] border border-border bg-surface p-3 text-fg shadow-xl"
    >
      <p className="text-sm leading-snug font-medium break-words">{view.ticket.question}</p>
      <Badge tone={b.tone} className="mt-2 rounded-full">
        {b.label}
      </Badge>
    </div>,
    document.body,
  );
}
