"use client";
import { useEffect, useId, useState, type FocusEvent, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Ticket, TicketView } from "@/lib/contract";
import { ticketBadge } from "@/lib/copy";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Badge } from "@/components/ui";

/** Phần dùng chung của sidebar Analyst (QueuePanel) và Manager (Sidebar). */

/**
 * Mục ticket của hàng đợi Analyst, cùng kiểu mục "Gần đây" của Manager. `lit` (đang chọn): thẻ trắng bo 12px, viền mảnh, bóng nhẹ,
 * vạch accent trái 3px. Còn lại không khung, rê chuột thì nền đậm hơn. Vòng focus vẽ vào trong vì khối nằm trong vùng cuộn.
 */
export const blockClass = (lit: boolean, clickable = true) =>
  cn(
    "relative rounded-xl border px-3 text-sm leading-5 text-sidebar-fg transition-[background-color,box-shadow,border-color] duration-200 ease-out-soft focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent",
    lit
      ? "border-sidebar-line bg-sidebar-card shadow-[0_2px_8px_-4px_rgb(24_24_27/0.14)] before:absolute before:inset-y-2 before:-left-px before:w-[3px] before:rounded-r-full before:bg-brand-accent"
      : "border-transparent",
    clickable ? !lit && "hover:bg-sidebar-hover" : "cursor-default",
  );

/** Ruột khối ticket: câu hỏi (1 dòng, xem đủ ở thẻ nổi) + dòng phụ: [chip trạng thái] · icon | "09:10 · 21/11". Không truyền `label` → không có chip. */
export function TicketBlockBody({
  ticket,
  label,
  chipClass,
  current,
  muted,
  icons,
}: {
  ticket: Ticket;
  /** Chip trạng thái; bỏ trống khi danh sách đã chia nhóm theo trạng thái. */
  label?: string;
  /** Màu chip trạng thái (nền nhạt + chữ cùng tông). */
  chipClass?: string;
  /** Ticket đang mở: câu hỏi đậm hơn. */
  current?: boolean;
  /** Ticket không bấm được: chữ mờ hơn. */
  muted?: boolean;
  icons?: ReactNode;
}) {
  const [time, date] = formatDateTime(ticket.created_at).split(" "); // "09:10 21/11"
  return (
    <>
      <p className={cn("text-fade", current ? "font-semibold" : "font-medium", muted && "text-sidebar-muted")}>{ticket.question}</p>
      <p className="mt-1 flex items-center gap-1.5 text-xs leading-4 text-sidebar-muted">
        {label && <span className={cn("shrink-0 rounded-full px-1.5 text-[11px] leading-4 font-medium", chipClass)}>{label}</span>}
        {icons}
        <span className="ml-auto min-w-0 truncate text-[11px] leading-4 tabular-nums">
          {time}
          {date && <span className="mx-1 opacity-60">·</span>}
          {date}
        </span>
      </p>
    </>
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
  const [time, date] = formatDateTime(view.ticket.created_at).split(" ");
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
      {/* Pill trạng thái bên trái, thời gian (cùng định dạng dòng phụ của ticket: "09:10 · 21/11") bên phải. */}
      <div className="mt-2 flex items-center justify-between gap-3">
        <Badge tone={b.tone} className="rounded-full">
          {b.label}
        </Badge>
        <span className="shrink-0 text-xs text-fg-muted tabular-nums">
          {time}
          {date && <span className="mx-1 opacity-60">·</span>}
          {date}
        </span>
      </div>
    </div>,
    document.body,
  );
}
