"use client";
import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Bell,
  Check,
  Clock,
  MessageSquareReply,
  X,
  type LucideIcon,
} from "lucide-react";
import type { Role } from "@/lib/contract";
import {
  ALL_TICKETS_HREF,
  NOTIFICATION_TABS,
  markSeen,
  timeAgo,
  waitedFor,
  type NotificationItem,
  type NotificationKind,
} from "@/lib/notifications";
import { STATUS_COLORS, STATUS_ICON } from "@/lib/status-colors";
import { cn } from "@/lib/cn";
import { RailTooltip } from "./RailTooltip";

/** Vòng focus vẽ vào trong (như các nút khác trong sidebar). */
const FOCUS_IN = "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";
/** Vòng focus trong drawer (nền surface). */
const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-accent";
/** Chữ cam nhỏ đủ tương phản: tông đậm ở nền sáng, brand-accent ở nền tối. */
const ACCENT_TEXT = "text-brand-accent-hover dark:text-brand-accent";

/** Icon theo loại: dùng chung STATUS_ICON (như menu lọc "Gần đây"); riêng "Manager phản hồi" có icon trả lời. */
const ICON: Record<NotificationKind, LucideIcon> = {
  published: STATUS_ICON.published,
  rejected: STATUS_ICON.closed,
  failed: STATUS_ICON.failed,
  gate1: STATUS_ICON.gate1,
  gate2: STATUS_ICON.gate2,
  reply: MessageSquareReply,
};

const badgeText = (n: number) => (n > 99 ? "99+" : String(n));

/** Badge đỏ góc trên phải chuông; 0 → ẩn. Viền 2px màu nền sidebar tách badge khỏi icon. */
function Badge({ count, className }: { count: number; className: string }) {
  if (count <= 0) return null;
  return (
    <span
      className={cn(
        "pointer-events-none absolute flex h-4 min-w-4 items-center justify-center rounded-full bg-[#FF3B30] px-1 text-[10px] leading-none font-semibold text-white tabular-nums ring-2 ring-sidebar",
        className,
      )}
      aria-hidden
    >
      {badgeText(count)}
    </span>
  );
}

/**
 * Chuông thông báo dùng chung 2 vai; mỗi vai truyền mọi thông báo của mình kèm cờ đã xem (lib/notifications.ts).
 * `inline`: hàng tiêu đề danh sách · `rail`: cột thu gọn. Bấm → drawer phải (portal lên body, không bị sidebar cắt).
 */
export function NotificationBell({
  role,
  items,
  variant = "inline",
  className,
}: {
  role: Role;
  items: NotificationItem[];
  variant?: "inline" | "rail";
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const unseen = items.filter((n) => !n.seen).length;
  const label = `Thông báo, ${unseen} mục chưa xem`;

  const button =
    variant === "rail" ? (
      <RailTooltip enabled={!open} label={unseen ? `Thông báo · ${badgeText(unseen)}` : "Thông báo"}>
        <button
          type="button"
          data-tour="notifications"
          aria-label={label}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => setOpen(true)}
          className={cn(
            "relative flex size-10 items-center justify-center rounded-lg text-sidebar-muted transition-[background-color,transform] duration-200 ease-out-soft hover:bg-sidebar-hover hover:text-sidebar-fg active:scale-95",
            FOCUS_IN,
            className,
          )}
        >
          <Bell className="size-4" aria-hidden />
          <Badge count={unseen} className="top-1 right-0.5" />
        </button>
      </RailTooltip>
    ) : (
      <button
        type="button"
        data-tour="notifications"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        title="Thông báo"
        onClick={() => setOpen(true)}
        className={cn(
          "relative flex size-7 shrink-0 items-center justify-center rounded-md text-sidebar-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg aria-expanded:bg-sidebar-hover aria-expanded:text-sidebar-fg",
          FOCUS_IN,
          className,
        )}
      >
        <Bell className="size-4" aria-hidden />
        <Badge count={unseen} className="-top-1 -right-1.5" />
      </button>
    );

  return (
    <>
      {button}
      {open && createPortal(<NotificationDrawer role={role} items={items} unseen={unseen} onClose={() => setOpen(false)} />, document.body)}
    </>
  );
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Ngăn kéo thông báo bên phải (~440px, mobile full width): header "Thông báo" + chip "N mới" + "Đánh dấu đã đọc" + ×,
 * tab theo loại (có số), thẻ thông báo cuộn được, footer "Mở toàn bộ ticket".
 * Nền mờ như Modal; bấm nền / Esc đóng; Tab chạy vòng trong drawer; đóng → trả focus về chuông.
 * Trượt vào bằng @starting-style (Tailwind `starting:`), tắt khi giảm chuyển động.
 */
function NotificationDrawer({ role, items, unseen, onClose }: { role: Role; items: NotificationItem[]; unseen: number; onClose(): void }) {
  const router = useRouter();
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const tabsId = useId();
  const tabs = NOTIFICATION_TABS[role];
  const [tab, setTab] = useState("all");
  const shown = tab === "all" ? items : items.filter((n) => n.tab === tab);
  const countOf = (id: string) => (id === "all" ? items.length : items.filter((n) => n.tab === id).length);
  // Thời gian tương đối tự cập nhật khi drawer mở.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(t);
  }, []);

  // Focus tab đang chọn; Esc đóng; Tab / Shift+Tab chạy vòng trong drawer; đóng → trả focus nơi mở (chuông).
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    panel.current?.querySelector<HTMLElement>("[role=tab][aria-selected=true]")?.focus();
    const onKey = (e: KeyboardEvent) => {
      const box = panel.current;
      if (!box) return;
      if (e.key === "Escape") {
        e.preventDefault();
        closeRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const xs = [...box.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.getClientRects().length > 0);
      if (!xs.length) return;
      const first = xs[0];
      const last = xs[xs.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !box.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !box.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  const go = (href: string) => {
    onClose();
    router.push(href);
  };
  const open = (n: NotificationItem) => {
    markSeen(role, [n]);
    go(n.href);
  };
  // ← → Home End giữa các tab (focus đi theo tab được chọn).
  const onTabKey = (e: ReactKeyboardEvent) => {
    const at = tabs.findIndex((t) => t.id === tab);
    const to = ({ ArrowRight: (at + 1) % tabs.length, ArrowLeft: (at - 1 + tabs.length) % tabs.length, Home: 0, End: tabs.length - 1 } as Record<string, number>)[e.key];
    if (to === undefined) return;
    e.preventDefault();
    setTab(tabs[to].id);
    document.getElementById(`${tabsId}-${tabs[to].id}`)?.focus();
  };

  return (
    <div
      className="animate-overlay-in fixed inset-0 z-[90] bg-black/25 backdrop-blur-[5px] dark:bg-black/40"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="fixed inset-y-0 right-0 flex w-full flex-col border-l border-sidebar-line bg-surface text-fg shadow-[-24px_0_60px_-24px_rgb(24_24_27/0.35)] transition-transform duration-200 ease-out starting:translate-x-full motion-reduce:transition-none sm:w-[440px]"
      >
        {/* Header */}
        <div className="flex shrink-0 items-center gap-2 px-5 pt-5 pb-3">
          <h2 id={titleId} className="text-lg font-semibold tracking-tight">
            Thông báo
          </h2>
          {unseen > 0 && (
            <span className={cn("rounded-full bg-brand-accent/12 px-2 py-0.5 text-xs font-semibold tabular-nums dark:bg-brand-accent/20", ACCENT_TEXT)}>
              {badgeText(unseen)} mới
            </span>
          )}
          <button
            type="button"
            disabled={!unseen}
            onClick={() => markSeen(role, items.filter((n) => !n.seen))}
            className={cn(
              "ml-auto inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-sm font-medium whitespace-nowrap text-fg-muted transition-colors hover:bg-fg/5 hover:text-fg disabled:pointer-events-none disabled:opacity-50",
              FOCUS,
            )}
          >
            <Check className="size-4" aria-hidden />
            Đánh dấu đã đọc
          </button>
          <button
            type="button"
            aria-label="Đóng thông báo"
            onClick={onClose}
            className={cn("inline-flex size-8 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-fg/5 hover:text-fg", FOCUS)}
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>

        {/* Tab theo loại, mỗi tab có số */}
        <div role="tablist" aria-label="Loại thông báo" onKeyDown={onTabKey} className="flex shrink-0 gap-1 overflow-x-auto border-b border-report-line px-4 pt-1 pb-3">
          {tabs.map((t) => {
            const on = t.id === tab;
            return (
              <button
                key={t.id}
                id={`${tabsId}-${t.id}`}
                type="button"
                role="tab"
                aria-selected={on}
                aria-controls={`${tabsId}-panel`}
                tabIndex={on ? 0 : -1}
                onClick={() => setTab(t.id)}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm whitespace-nowrap transition-colors",
                  on ? "bg-brand-accent/10 font-semibold text-fg dark:bg-brand-accent/15" : "text-fg-muted hover:bg-fg/5 hover:text-fg",
                  FOCUS,
                )}
              >
                {t.label}
                <span
                  className={cn(
                    "min-w-5 rounded-full px-1.5 text-center text-[11px] leading-[18px] font-semibold tabular-nums",
                    on ? cn("bg-brand-accent/15 dark:bg-brand-accent/25", ACCENT_TEXT) : "bg-fg/8 text-fg-muted",
                  )}
                >
                  {countOf(t.id)}
                </span>
              </button>
            );
          })}
        </div>

        {/* Danh sách thẻ, cuộn trong drawer */}
        <div id={`${tabsId}-panel`} role="tabpanel" aria-labelledby={`${tabsId}-${tab}`} className="min-h-0 flex-1 overflow-y-auto p-4">
          {shown.length === 0 ? (
            <div className="flex flex-col items-center gap-3 px-6 py-16 text-center text-fg-muted">
              <span className="flex size-12 items-center justify-center rounded-full bg-fg/5">
                <Bell className="size-5" aria-hidden />
              </span>
              <p className="text-sm">Không có thông báo mới</p>
            </div>
          ) : (
            <ul className="flex flex-col gap-2.5">
              {shown.map((n) => (
                <NotificationCard key={n.id} n={n} role={role} now={now} onOpen={() => open(n)} />
              ))}
            </ul>
          )}
        </div>

        {/* Footer cố định */}
        <div className="shrink-0 border-t border-report-line px-5 py-3.5">
          <button
            type="button"
            onClick={() => go(ALL_TICKETS_HREF[role])}
            className={cn("group inline-flex items-center gap-1.5 rounded-md text-sm font-semibold", ACCENT_TEXT, FOCUS)}
          >
            Mở toàn bộ ticket
            <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none" aria-hidden />
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * Thẻ thông báo: ô icon tròn (màu trạng thái) · mã + người gửi · tiêu đề + câu hỏi · thời gian + domain · nút điều hướng.
 * Nút phủ cả thẻ (after:inset-0) → bấm chỗ nào trên thẻ cũng mở ticket. Chưa đọc: chấm cam góc phải trên; đã đọc nhạt hơn.
 */
function NotificationCard({ n, role, now, onOpen }: { n: NotificationItem; role: Role; now: number; onOpen(): void }) {
  const Icon = ICON[n.kind];
  const when = role === "analyst" ? waitedFor(n.time, now) : timeAgo(n.time, now);
  return (
    <li
      className={cn(
        "relative flex gap-3 rounded-xl border border-report-line bg-report-card p-3.5 transition-colors hover:border-brand-accent/40",
        n.seen && "opacity-70",
      )}
    >
      <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-full", STATUS_COLORS[n.tone].pill)} aria-hidden>
        <Icon className="size-4" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1 pr-4">
        <p className="flex min-w-0 items-center gap-1.5 text-xs text-fg-muted">
          <span className="font-mono font-semibold text-fg">#{n.code}</span>
          {n.sender && (
            <>
              <span aria-hidden>·</span>
              <span className="truncate">{n.sender}</span>
            </>
          )}
        </p>
        <p className="text-sm font-semibold text-fg">{n.title}</p>
        <p title={n.question} className="line-clamp-2 text-sm leading-snug text-fg-muted">
          {n.question}
        </p>
        <p className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-fg-muted">
          <Clock className="size-3.5 shrink-0" aria-hidden />
          <time dateTime={n.time} className="shrink-0">
            {when}
          </time>
          {n.domains && (
            <>
              <span aria-hidden>·</span>
              <span className="truncate">{n.domains}</span>
            </>
          )}
        </p>
        <div className="mt-2">
          <button
            type="button"
            onClick={onOpen}
            aria-label={`${n.action}: ${n.title}, ticket ${n.code}${n.seen ? "" : ", chưa đọc"}`}
            className={cn(
              "inline-flex h-7 items-center gap-1 rounded-md border border-report-line bg-surface px-2.5 text-xs font-medium text-fg transition-colors hover:bg-fg/5",
              // Phủ cả thẻ để bấm đâu cũng mở.
              "after:absolute after:inset-0 after:rounded-xl",
              FOCUS,
            )}
          >
            {n.action}
            <ArrowRight className="size-3.5" aria-hidden />
          </button>
        </div>
      </div>
      {!n.seen && <span className="pointer-events-none absolute top-3.5 right-3.5 size-2 rounded-full bg-brand-accent" aria-hidden />}
    </li>
  );
}
