"use client";
import { useCallback, useEffect, useId, useLayoutEffect, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import type { TicketView } from "@/lib/contract";
import type { Tone } from "@/lib/copy";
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
 * - `expanded`: các dòng đang mở, nhớ trong localStorage (`storageKey`, riêng mỗi vai).
 * - `currentId` / `currentGroup`: chọn ticket mới (route đổi sang ticket đó, từ accordion, "Gần đây", thông báo hay tìm kiếm)
 *   → chỉ giữ mở nhóm chứa nó, đóng các nhóm khác, ghi vào localStorage. Sau đó vẫn mở thêm nhóm bằng tay được;
 *   chỉ thu gọn lại khi chọn ticket khác (mount lại cùng ticket, vd mở rộng sidebar Analyst, không thu gọn).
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
      if (Array.isArray(saved)) setExpanded(ids.filter((id) => saved.includes(id)));
    } catch {}
  }, [storageKey, ids]);
  const setGroupOpen = useCallback(
    (id: Id, open: boolean) => {
      setExpanded((xs) => {
        if (xs.includes(id) === open) return xs;
        const next = open ? [...xs, id] : xs.filter((x) => x !== id);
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
  onToggle,
  isOpen,
  renderRow,
}: {
  idPrefix: string;
  groups: StatusGroup<Id>[];
  expanded: Id[];
  flash: Id | null;
  onToggle(id: Id, open: boolean): void;
  isOpen?(id: Id): boolean;
  renderRow(v: TicketView): ReactNode;
}) {
  return (
    <ul className="flex flex-col gap-0.5">
      {groups.map((g) => {
        const empty = g.items.length === 0;
        const open = !empty && (isOpen ? isOpen(g.id) : expanded.includes(g.id));
        const panelId = `${idPrefix}-${g.id}-panel`;
        return (
          <li key={g.id} id={`${idPrefix}-${g.id}`} className={cn("rounded-lg transition-colors duration-500", flash === g.id && "bg-sidebar-hover")}>
            <button
              type="button"
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={`${g.label}, ${g.items.length} ticket`}
              disabled={empty}
              onClick={() => onToggle(g.id, !open)}
              className={cn(
                "flex h-11 w-full items-center gap-3.5 rounded-lg px-3 text-left text-type-nav transition-colors duration-150",
                empty ? "cursor-default" : "hover:bg-sidebar-hover",
                FOCUS_IN,
              )}
            >
              <StatusIcon tone={g.tone} className="size-[22px]" strokeWidth={2.4} />
              <span className="min-w-0 flex-1 truncate font-medium text-sidebar-fg">{g.label}</span>
              <ChevronDown
                className={cn("size-4 shrink-0 text-sidebar-muted transition-transform duration-200 motion-reduce:transition-none", open && "rotate-180", empty && "opacity-40")}
                aria-hidden
              />
            </button>
            <div
              id={panelId}
              inert={!open}
              className={cn("grid transition-[grid-template-rows] duration-200 ease-out-soft motion-reduce:transition-none", open ? "grid-rows-[1fr]" : "grid-rows-[0fr]")}
            >
              <div className="min-h-0 overflow-hidden">
                {/* Thụt 36px: chữ ticket (px-3 của mục) thẳng hàng chữ tên trạng thái (px-3 + icon 22px + gap 14px). */}
                <ul className="flex flex-col gap-0.5 pt-0.5 pb-1.5 pl-[36px]">{g.items.map(renderRow)}</ul>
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
