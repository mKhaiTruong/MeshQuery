"use client";
import { useCallback, useEffect, useId, useLayoutEffect, useState, type ReactNode, type UIEventHandler } from "react";
import { ChevronDown } from "lucide-react";
import type { TicketView } from "@/lib/contract";
import type { Tone } from "@/lib/copy";
import type { NotificationItem } from "@/lib/notifications";
import { STATUS_COLORS, STATUS_ICON } from "@/lib/status-colors";
import { cn } from "@/lib/cn";
import { RailTooltip } from "./RailTooltip";

/**
 * Phần giữa sidebar dùng chung 2 vai (Manager: Sidebar.tsx, Analyst: QueuePanel.tsx):
 * khu "Trạng thái" (accordion theo nhóm) · vạch ngăn · khu "Gần đây" (danh sách phẳng), và ô icon trạng thái ở cột thu gọn.
 */

/** Vòng focus vẽ vào trong (mục nằm sát mép / trong vùng cuộn). */
export const FOCUS_IN = "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";

/** Một nhóm trạng thái (dòng accordion / ô icon ở rail). */
export type StatusGroup<Id extends string = string> = { id: Id; label: string; tone: Tone; items: TicketView[] };

/** Mới nhất trước (updated_at, thiếu thì created_at; bằng nhau → id giảm dần). */
const timeOf = (v: TicketView) => Date.parse(v.ticket.updated_at || v.ticket.created_at) || 0;
export const newestFirst = (xs: TicketView[]) => [...xs].sort((a, b) => timeOf(b) - timeOf(a) || b.ticket.ticket_id.localeCompare(a.ticket.ticket_id));

/** Nhãn mục in hoa giãn chữ ("TRẠNG THÁI", "GẦN ĐÂY"), có thể kèm phần bên phải (vd chuông). */
export function SectionLabel({ id, children, trailing, hidden }: { id: string; children: ReactNode; trailing?: ReactNode; hidden?: boolean }) {
  return (
    <div className="flex h-6 items-center justify-between gap-2 px-3">
      <h2 id={id} className={cn("text-type-label font-semibold tracking-[0.16em] whitespace-nowrap text-sidebar-muted uppercase", hidden && "sr-only")}>
        {children}
      </h2>
      {trailing}
    </div>
  );
}

/**
 * Thứ tự nhả chỗ ở phần giữa sidebar (khung giữa là size container `[container-type:size]`, 100cqh = chiều cao trong của nó):
 * 1. "Gần đây" (flex-1, cơ sở 0) chỉ nhận phần còn lại → danh sách nhóm dài thì nó co trước, còn tiêu đề (min-h-6) sát khối user;
 * 2. ô danh sách nhóm đang mở co 6 → 2 → 1 ticket (sàn 1 ticket, nhóm ít hơn thì theo nội dung);
 * 3. cuối cùng khu "Trạng thái" tự cuộn (min-height của nó không vượt phần còn lại sau vạch + tiêu đề "Gần đây").
 * Danh sách nhóm ngắn → "Gần đây" nhận hết phần còn lại như thường.
 * Số đo theo class: đệm trên pt-2 của khu (chỗ cho badge chuông) + nhãn 24 + khe 8, dòng nhóm h-11 + khe 2, vạch ngăn my-4 + 1px, tiêu đề "Gần đây" min-h-6, mục ticket 46 + khe 2 (+ đệm 2 / 6).
 */
const LABEL_H = 40; // pt-2 + nhãn h-6 + gap-2
const ROW_H = 44;
const ROW_GAP = 2;
const DIVIDER_H = 33;
const RECENT_MIN_H = 24; // = min-h-6 của khu "Gần đây" (đúng chiều cao tiêu đề h-6)
const listH = (n: number) => n * 48 + 6;

export function statusLayout<Id extends string>(groups: StatusGroup<Id>[], openOf: (g: StatusGroup<Id>) => boolean) {
  const list = groups.length * ROW_H + (groups.length - 1) * ROW_GAP;
  const rows = LABEL_H + list;
  const open = groups.filter((g) => g.items.length > 0 && openOf(g));
  const floor = (n: number) => `${Math.min(54, listH(n))}px`;
  const floors = open.map((g) => floor(g.items.length));
  const cap = `calc(100cqh - ${DIVIDER_H + RECENT_MIN_H}px)`;
  return {
    /** Sàn khi co của ô danh sách nhóm `g` (đang mở). */
    floor: (g: StatusGroup<Id>) => floor(g.items.length),
    /** min-height của danh sách accordion: dòng nhóm + sàn các nhóm mở (min-height tự động của flex cột = cao tự nhiên → phải đặt tay). */
    listMin: floors.length ? `calc(${list}px + ${floors.join(" + ")})` : `${list}px`,
    /** min-height của khu "Trạng thái": dòng nhóm + sàn các nhóm mở, không vượt phần còn lại (vượt thì khu tự cuộn). */
    minHeight: `min(${floors.length ? `calc(${rows}px + ${floors.join(" + ")})` : `${rows}px`}, ${cap})`,
  };
}

/** Vạch ngăn giữa khu "Trạng thái" và "Gần đây". */
export function SectionDivider() {
  return <div className="mx-3 my-4 h-px shrink-0 bg-sidebar-line" aria-hidden />;
}

/** Icon trơn theo trạng thái (STATUS_ICON, màu STATUS_COLORS[tone].text). */
export function StatusIcon({ tone, className, strokeWidth }: { tone: Tone; className?: string; strokeWidth?: number }) {
  const Icon = STATUS_ICON[tone];
  return <Icon className={cn("shrink-0", STATUS_COLORS[tone].text, className)} strokeWidth={strokeWidth} aria-hidden />;
}

/**
 * Khung mục ticket (v0 ticket-card), cao ~46px (py-3): không chọn → không khung, rê chuột nền nhạt; đang chọn → thẻ trắng bo 12px,
 * viền mảnh, bóng nhẹ, vạch accent trái. `inline`: câu hỏi + icon (trạng thái / ưu tiên…) trên 1 hàng; không thì xếp cột.
 */
export const ticketRowClass = ({ current, clickable = true, inline }: { current: boolean; clickable?: boolean; inline: boolean }) =>
  cn(
    "group relative flex rounded-xl border px-3 py-3 text-type-ui transition-[background-color,box-shadow,border-color] duration-200 ease-out-soft",
    inline ? "items-center gap-2" : "flex-col",
    current
      ? "border-sidebar-line bg-sidebar-card shadow-[0_2px_8px_-4px_rgb(24_24_27/0.14)] before:absolute before:inset-y-2 before:-left-px before:w-[3px] before:rounded-r-full before:bg-brand-accent"
      : "border-transparent",
    clickable ? !current && "hover:bg-sidebar-hover" : "cursor-default",
    FOCUS_IN,
  );

/** Ticket (kèm nhóm) đã thu gọn accordion theo, mỗi storageKey: mount lại cùng ticket thì không thu gọn lần nữa. */
const lastSelected = new Map<string, string>();

/**
 * Trạng thái accordion + mở từ cột thu gọn:
 * - `expanded`: dòng đang mở (tối đa 1: mở dòng khác → dòng cũ thu lại), nhớ trong localStorage (`storageKey`, riêng mỗi vai).
 * - `currentId` / `currentGroup`: chọn ticket mới (route đổi sang ticket đó, từ accordion, "Gần đây", thông báo hay tìm kiếm)
 *   → mở nhóm chứa nó, đóng các nhóm khác, ghi vào localStorage. Mount lại cùng ticket (vd mở rộng sidebar Analyst) không đổi gì.
 *   Ngoại lệ: Analyst đang tìm kiếm → StatusAccordion `isOpen` mở mọi nhóm có kết quả (không lưu); hết tìm thì về 1 nhóm.
 * - `reveal(id)`: mở dòng, chờ dòng thả xuống xong rồi cuộn tới + nháy nền (`flash`).
 * - `openFromRail(id)`: bấm icon trạng thái ở cột thu gọn (cùng component) → `reveal` + mở rộng sidebar.
 */
export function useStatusAccordion<Id extends string>({
  storageKey,
  ids,
  currentId,
  currentGroup,
  collapsed,
  onExpand,
}: {
  storageKey: string;
  /** Mọi id nhóm hợp lệ (hằng số module). */
  ids: readonly Id[];
  /** ticket_id đang mở (route). */
  currentId?: string;
  currentGroup?: Id;
  collapsed: boolean;
  onExpand(): void;
}) {
  const idPrefix = useId();
  const [expanded, setExpanded] = useState<Id[]>([]);
  useLayoutEffect(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
      // Chỉ 1 nhóm mở tại một thời điểm: bản lưu cũ (nhiều nhóm) → giữ nhóm đầu.
      if (Array.isArray(saved)) setExpanded(ids.filter((id) => saved.includes(id)).slice(0, 1));
    } catch {}
  }, [storageKey, ids]);
  const setGroupOpen = useCallback(
    (id: Id, open: boolean) => {
      setExpanded((xs) => {
        if (xs.includes(id) === open) return xs;
        // Mở nhóm này → thu gọn mọi nhóm khác (kể cả nhóm chứa ticket đang xem).
        const next = open ? [id] : xs.filter((x) => x !== id);
        try {
          localStorage.setItem(storageKey, JSON.stringify(next));
        } catch {}
        return next;
      });
    },
    [storageKey],
  );
  useEffect(() => {
    if (!currentId || !currentGroup) return;
    const key = `${currentId}:${currentGroup}`;
    if (lastSelected.get(storageKey) === key) return;
    lastSelected.set(storageKey, key);
    const next = [currentGroup];
    setExpanded(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {}
  }, [currentId, currentGroup, storageKey]);

  const [target, setTarget] = useState<Id | null>(null);
  const [flash, setFlash] = useState<Id | null>(null);
  useEffect(() => {
    if (collapsed || !target) return;
    setFlash(target);
    setTarget(null);
  }, [collapsed, target]);
  useEffect(() => {
    if (!flash) return;
    const scroll = window.setTimeout(() => document.getElementById(`${idPrefix}-${flash}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }), 220);
    const done = window.setTimeout(() => setFlash(null), 1200);
    return () => {
      window.clearTimeout(scroll);
      window.clearTimeout(done);
    };
  }, [flash, idPrefix]);
  const reveal = useCallback(
    (id: Id) => {
      setGroupOpen(id, true);
      setTarget(id);
    },
    [setGroupOpen],
  );
  const openFromRail = (id: Id) => {
    reveal(id);
    onExpand();
  };

  return { idPrefix, expanded, setGroupOpen, flash, reveal, openFromRail };
}

/**
 * Các dòng accordion (cao 44px, chữ 16px medium): icon 22px nét 2.4 · tên · chevron 16px (xoay khi mở; số ticket chỉ trong aria-label cho trình đọc màn hình); thả xuống bằng grid-rows 0fr → 1fr (tắt khi giảm chuyển động).
 * Đóng → `inert` (không Tab vào được). Nhóm 0 ticket: vẫn hiện, chevron mờ, không mở được.
 * `isOpen` (tuỳ chọn) ghi đè trạng thái mở (vd đang tìm kiếm → mở mọi nhóm có kết quả, không lưu).
 */
export function StatusAccordion<Id extends string>({
  idPrefix,
  groups,
  expanded,
  flash,
  notifications,
  onToggle,
  isOpen,
  renderRow,
  onScroll,
}: {
  idPrefix: string;
  groups: StatusGroup<Id>[];
  expanded: Id[];
  flash: Id | null;
  notifications: readonly NotificationItem[];
  onToggle(id: Id, open: boolean): void;
  isOpen?(id: Id): boolean;
  renderRow(v: TicketView, unread: boolean): ReactNode;
  /** Cuộn danh sách ticket trong 1 nhóm (vd ẩn thẻ nổi đang mở). */
  onScroll?: UIEventHandler<HTMLElement>;
}) {
  const openOf = (g: StatusGroup<Id>) => (isOpen ? isOpen(g.id) : expanded.includes(g.id));
  const layout = statusLayout(groups, openOf);
  const unread = new Set(notifications.filter((item) => !item.seen).map((item) => item.id));
  return (
    // Chuỗi co (thiếu chỗ): ul này → nhóm đang mở → khung thả xuống → danh sách ticket, mỗi tầng min-h-0; dòng nhóm và nhóm đóng shrink-0
    // → chỉ ô danh sách của nhóm đang mở thấp lại (tới sàn 1 ticket), các dòng nhóm luôn hiện đủ.
    <ul className="flex flex-col gap-0.5" style={{ minHeight: layout.listMin }}>
      {groups.map((g) => {
        const empty = g.items.length === 0;
        const open = !empty && openOf(g);
        const unreadCount = g.items.filter((item) => unread.has(item.ticket.ticket_id)).length;
        const panelId = `${idPrefix}-${g.id}-panel`;
        return (
          <li
            key={g.id}
            id={`${idPrefix}-${g.id}`}
            className={cn("flex flex-col rounded-lg transition-colors duration-500", !open && "shrink-0", flash === g.id && "bg-sidebar-hover")}
            // Nhóm mở co được tới dòng nhóm + sàn ô danh sách (không đè lên nhóm bên dưới).
            style={open ? { minHeight: `calc(${ROW_H}px + ${layout.floor(g)})` } : undefined}
          >
            <button
              type="button"
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={`${g.label}, ${g.items.length} ticket${unreadCount ? `, ${unreadCount} chưa xem` : ""}`}
              disabled={empty}
              onClick={() => onToggle(g.id, !open)}
              className={cn(
                "flex h-11 w-full shrink-0 items-center gap-3.5 rounded-lg px-3 text-left text-type-nav transition-colors duration-150",
                empty ? "cursor-default" : "hover:bg-sidebar-hover",
                FOCUS_IN,
              )}
            >
              <StatusIcon tone={g.tone} className="size-[22px]" strokeWidth={2.4} />
              <span className="min-w-0 flex-1 truncate font-medium text-sidebar-fg">{g.label}</span>
              <span className="relative flex size-4 shrink-0 items-center justify-center" aria-hidden>
                {unreadCount > 0 && (
                  <span className="pointer-events-none absolute inset-0 rounded-full border border-brand-accent opacity-0 motion-safe:animate-[status-chevron-ripple_2.6s_ease-out_infinite]" />
                )}
                <ChevronDown
                  className={cn(
                    "size-4 shrink-0 transition-transform duration-200 motion-reduce:transition-none",
                    unreadCount ? "text-sidebar-accent motion-safe:animate-[status-chevron-unread_2.6s_ease-in-out_infinite]" : "text-sidebar-muted",
                    open && "rotate-180",
                    empty && "opacity-40",
                  )}
                />
              </span>
            </button>
            <div
              id={panelId}
              inert={!open}
              // grid-cols-[minmax(0,1fr)]: cột mặc định `auto` giãn theo bề rộng chữ nowrap (text-fade) của ticket dài → tràn ngang.
              // min-h-0 + min-height (sàn 1 ticket khi mở, 0 khi đóng) chuyển động cùng grid-rows → mở / đóng vẫn trượt mượt, và co được khi thiếu chỗ.
              className={cn(
                "grid min-h-0 grid-cols-[minmax(0,1fr)] transition-[grid-template-rows,min-height] duration-200 ease-out-soft motion-reduce:transition-none",
                open ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
              )}
              style={{ minHeight: open ? layout.floor(g) : 0 }}
            >
              {/* pt / pb nằm ngoài vùng cuộn: mục ticket bị cắt ở mép dưới ô cuộn vẫn cách dòng nhóm kế 6px, không dính sát che mép trên dòng đó. */}
              <div className="flex min-h-0 flex-col overflow-hidden pt-0.5 pb-1.5">
                {/* Thụt 36px: chữ ticket (px-3 của mục) thẳng hàng chữ tên trạng thái (px-3 + icon 22px + gap 14px).
                    Cao tối đa ~6 dòng ticket (17.5rem); thiếu chỗ thì co tới sàn 2 ticket, tự cuộn bên trong. */}
                <ul onScroll={onScroll} className="scrollbar-sidebar flex max-h-[17rem] min-h-0 flex-col gap-0.5 overflow-x-hidden overflow-y-auto overscroll-contain pl-[36px]">
                  {g.items.map((item) => renderRow(item, unread.has(item.ticket.ticket_id)))}
                </ul>
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Ô icon trạng thái ở cột thu gọn, tooltip "Tên · số". `current`: nhóm chứa ticket đang mở → nền thẻ. Nhóm 0 ticket mờ. */
export function RailStatusButton({ group, current, onClick }: { group: StatusGroup; current: boolean; onClick(): void }) {
  const count = group.items.length;
  return (
    <li>
      <RailTooltip
        enabled
        label={
          <>
            <StatusIcon tone={group.tone} className="size-3.5" />
            {group.label} · {count}
          </>
        }
      >
        <button
          type="button"
          onClick={onClick}
          aria-label={`${group.label}, ${count} ticket. Mở rộng sidebar`}
          aria-current={current ? "true" : undefined}
          className={cn(
            "relative flex size-10 items-center justify-center rounded-lg transition-[background-color,box-shadow,transform] duration-200 ease-out-soft active:scale-95",
            current ? "bg-sidebar-card shadow-[0_0_0_1px_var(--color-sidebar-line),0_2px_8px_-4px_rgb(24_24_27/0.12)]" : "hover:bg-sidebar-hover",
            count === 0 && "opacity-50",
            FOCUS_IN,
          )}
        >
          <StatusIcon tone={group.tone} className="size-[22px]" strokeWidth={2.4} />
        </button>
      </RailTooltip>
    </li>
  );
}

/** Vạch ngắn giữa các icon ở cột thu gọn. */
export function RailDivider() {
  return (
    <li className="flex justify-center py-1.5" aria-hidden>
      <span className="h-px w-4 bg-sidebar-line" />
    </li>
  );
}
