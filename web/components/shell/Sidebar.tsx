"use client";
import { Fragment, useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Check, ChevronDown, ChevronsUpDown, Inbox, LogOut, MessageSquareText, Moon, PanelLeftClose, PanelLeftOpen, Plus, Sun, Waypoints } from "lucide-react";
import { DOMAINS, type DomainId, type TicketStatus, type TicketView } from "@/lib/contract";
import { DEMO_USERS, homePath } from "@/lib/demo-users";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { reachedAnalyst, sortRecent } from "@/lib/ticket-selectors";
import { domainLabel, ticketBadge, type Tone } from "@/lib/copy";
import { STATUS_DOT } from "@/lib/status-colors";
import { cn } from "@/lib/cn";
import { hideReport, useHiddenReports } from "@/lib/hidden-reports";
import { captureRows, captureTickets, flyBack } from "@/lib/ticket-flight";
import { SIDEBAR_COLLAPSED, SidebarResizer, useSidebarCollapsed, useSidebarWidth } from "./SidebarResizer";
import { useTicketTip } from "./SidebarTicket";
import { useTheme } from "@/lib/theme";
import { setGatePart } from "@/lib/gate-part";
import { RailTooltip } from "./RailTooltip";
import { QueuePanel, QueueRail } from "@/components/analyst/QueuePanel";

/* Giao diện theo v0 (app-sidebar.tsx); màu qua token sidebar-* (sáng/tối ở app/globals.css). Logic giữ như cũ. */

/** Vòng focus trong sidebar. */
const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sidebar-accent";
/** Vòng focus vẽ vào trong (mục nằm sát mép / trong vùng cuộn). */
const FOCUS_IN = "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";

/** Nhãn mục in hoa giãn chữ ("KHÔNG GIAN LÀM VIỆC", "GẦN ĐÂY"), có thể kèm phần bên phải. */
function SectionLabel({ id, children, trailing, hidden }: { id: string; children: ReactNode; trailing?: ReactNode; hidden?: boolean }) {
  return (
    <div className="flex h-6 items-center justify-between gap-2 px-3">
      <h2 id={id} className={cn("text-[11px] font-semibold tracking-[0.16em] whitespace-nowrap text-sidebar-muted uppercase", hidden && "sr-only")}>
        {children}
      </h2>
      {trailing}
    </div>
  );
}

/** Badge số chữ mono. */
function CountBadge({ value, className }: { value: number; className?: string }) {
  return <span className={cn("min-w-6 shrink-0 rounded-md bg-sidebar-hover px-1.5 py-0.5 text-center font-mono text-[11px] leading-4 text-sidebar-muted tabular-nums", className)}>{value}</span>;
}

function Divider() {
  return <div className="mx-3 h-px shrink-0 bg-sidebar-line" aria-hidden />;
}

/** Nhãn trạng thái ngắn theo góc nhìn Manager (nhãn đầy đủ nằm ở thẻ nổi). */
const RECENT_LABEL: Record<Exclude<TicketStatus, "needs_clarification" | "unsupported">, string> = {
  published: "Có kết quả",
  awaiting_plan_approval: "Chờ duyệt",
  awaiting_report_review: "Chờ duyệt",
  failed: "Lỗi",
  rejected: "Từ chối",
};

/** Màu chấm của nhóm trong "Gần đây": dùng chung với chip trạng thái ở "Ticket của tôi" (lib/status-colors.ts). */
const GROUP_DOT: Record<Tone, string> = STATUS_DOT;

/** Các nhóm có thể lọc ở "Gần đây", theo thứ tự hiện; chấm màu như tiêu đề nhóm. */
const FILTER_GROUPS: { label: string; dot: string }[] = [
  { label: "Có kết quả", dot: GROUP_DOT.published },
  { label: "Chờ duyệt", dot: GROUP_DOT.gate1 },
  { label: "Lỗi", dot: GROUP_DOT.failed },
  { label: "Từ chối", dot: GROUP_DOT.closed },
];
const ALL_FILTER = "all";
const FILTER_KEY = "recent_filter";

/**
 * Tiêu đề "Gần đây" kiêm nút lọc: "GẦN ĐÂY ▾" (đang lọc: "GẦN ĐÂY ● ▾", chấm màu của nhóm), menu (kiểu menu user) "Tất cả" + các nhóm có chấm màu và số.
 * Nhóm không có ticket thì mờ và không chọn được. Bàn phím: ↑ ↓ đi giữa mục, Enter / Space chọn, Esc / Tab đóng.
 */
function RecentFilter({ value, counts, total, onChange }: { value: string; counts: Record<string, number>; total: number; onChange(v: string): void }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const options = [{ label: ALL_FILTER, dot: "" }, ...FILTER_GROUPS];
  const text = (v: string) => (v === ALL_FILTER ? "Tất cả" : v);

  useEffect(() => {
    if (!open) return;
    // Mở ra → focus mục đang chọn.
    menu.current?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus();
    const close = (e: MouseEvent) => !wrap.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const shut = () => {
    setOpen(false);
    btn.current?.focus();
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    const items = [...(menu.current?.querySelectorAll<HTMLElement>("[role=menuitemradio]:not([aria-disabled=true])") ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      shut();
    } else if (e.key === "Tab") setOpen(false);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      items[(at + step + items.length) % items.length]?.focus();
    } else if (e.key === "Home" || e.key === "End") {
      e.preventDefault();
      items[e.key === "Home" ? 0 : items.length - 1]?.focus();
    }
  };

  return (
    <div ref={wrap} className="relative min-w-0">
      <button
        ref={btn}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Gần đây, lọc: ${text(value)}`}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && !open) {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className={cn(
          // -ml-1.5 bù lề trong → chữ "GẦN ĐÂY" thẳng hàng các nhãn khác của sidebar.
          "-ml-1.5 flex h-6 max-w-full min-w-0 items-center gap-1.5 rounded-md px-1.5 text-[11px] font-medium tracking-[0.16em] whitespace-nowrap text-sidebar-muted uppercase transition-colors hover:bg-sidebar-hover hover:text-sidebar-fg aria-expanded:bg-sidebar-hover aria-expanded:text-sidebar-fg",
          FOCUS_IN,
        )}
      >
        <span className="shrink-0">Gần đây</span>
        {/* Đang lọc 1 nhóm: chỉ thêm chấm màu của nhóm (tên nhóm nằm trong aria-label); "Tất cả" thì không có chấm. */}
        {value !== ALL_FILTER && <span className={cn("size-2 shrink-0 rounded-full", FILTER_GROUPS.find((g) => g.label === value)?.dot)} aria-hidden />}
        <ChevronDown className={cn("size-3 shrink-0 transition-transform duration-200", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div
          ref={menu}
          role="menu"
          aria-label="Lọc theo trạng thái"
          onKeyDown={onKeyDown}
          className="animate-fade-in absolute top-full -left-1.5 z-50 mt-1.5 flex w-48 flex-col gap-0.5 rounded-xl border border-sidebar-line bg-sidebar-card p-1.5 text-sm text-sidebar-fg shadow-[0_12px_32px_-8px_rgb(24_24_27/0.18)]"
        >
          {options.map((o) => {
            const n = o.label === ALL_FILTER ? total : (counts[o.label] ?? 0);
            const empty = o.label !== ALL_FILTER && n === 0;
            const on = value === o.label;
            return (
              <button
                key={o.label}
                type="button"
                role="menuitemradio"
                aria-checked={on}
                aria-disabled={empty || undefined}
                tabIndex={-1}
                onClick={() => {
                  if (empty) return;
                  onChange(o.label);
                  shut();
                }}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left transition-colors duration-150",
                  empty ? "cursor-default opacity-45" : "hover:bg-sidebar-hover focus-visible:bg-sidebar-hover",
                  on && "font-medium",
                  FOCUS_IN,
                )}
              >
                {o.dot ? <span className={cn("size-2 shrink-0 rounded-full", o.dot)} aria-hidden /> : <span className="size-2 shrink-0" aria-hidden />}
                <span className="min-w-0 flex-1 truncate">{text(o.label)}</span>
                <span className="font-mono text-[11px] text-sidebar-muted tabular-nums">{n}</span>
                <Check className={cn("size-3.5 shrink-0 text-accent", !on && "invisible")} aria-hidden />
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

/**
 * Ruột mục ticket Manager: chỉ câu hỏi 1 dòng (xem đủ ở thẻ nổi; analyst / thời gian đã có ở màn bên phải).
 * Một con duy nhất: hiệu ứng bay chỉ đo con đầu (câu hỏi), dòng phụ thứ 2 là tùy chọn (`meta?.` / `children[1]?.`).
 */
function RecentBody({ question, label, current }: { question: string; label: string; current: boolean }) {
  return (
    // Ticket khác: medium, màu chữ chính; ticket đang mở: semibold để nổi hơn. Trạng thái đọc cho trình đọc màn hình.
    <span className={cn("block truncate text-sidebar-fg", current ? "font-semibold" : "font-medium")}>
      {question}
      <span className="sr-only">, {label}</span>
    </span>
  );
}

/** Sidebar: logo · nút tạo mới · nav · gần đây. Khối user ghim ở đáy. Thu gọn: cột icon 64px, tooltip bên phải. */
export function Sidebar() {
  const { user } = useDemoUser();
  const path = usePathname();
  const isManager = user?.role === "manager";
  const { width, resize } = useSidebarWidth();
  const { collapsed, toggle, expand } = useSidebarCollapsed();
  // Analyst bấm icon nhóm khi thu gọn → mở rộng rồi cuộn tới nhóm đó.
  const [queueTarget, setQueueTarget] = useState<string | null>(null);
  const clearQueueTarget = useCallback(() => setQueueTarget(null), []);

  const isAnalyst = user?.role === "analyst";
  const askActive = path.startsWith("/ask");
  const ticketsActive = path.startsWith("/tickets");
  // Số ticket cạnh "Ticket của tôi" (cùng truy vấn với "Gần đây" → không gọi thêm).
  const tickets = useTickets();
  const ticketCount = tickets.data?.length;

  // Manager đổi giữa "Ticket của tôi" và màn khác: ticket bay giữa bảng và "Gần đây" (bấm mở tab mới thì không).
  const fly = (e: ReactMouseEvent, capture: () => void) => isManager && !e.ctrlKey && !e.metaKey && !e.shiftKey && capture();

  return (
    // Độ rộng kéo được 220–360px (SidebarResizer), lưu localStorage; relative để đặt thanh kéo ở mép phải.
    <aside
      aria-label="Điều hướng"
      data-collapsed={collapsed || undefined}
      style={{ width: collapsed ? SIDEBAR_COLLAPSED : width }}
      className="sidebar-bg relative flex shrink-0 flex-col border-r border-sidebar-line bg-sidebar text-sidebar-fg"
    >
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {/* Đầu: logo + tên + "AI" · nút thu gọn. Thu gọn: chỉ ô logo, rê chuột / focus hiện nút mở rộng. */}
        <div className="flex h-16 shrink-0 items-center justify-between gap-2 px-4">
          {collapsed ? (
            <span className="group/mark relative flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand-logo text-white">
              <Waypoints
                className="size-4 transition-[opacity,transform] duration-200 ease-out-soft group-focus-within/mark:scale-75 group-focus-within/mark:opacity-0 group-hover/mark:scale-75 group-hover/mark:opacity-0"
                strokeWidth={2.25}
                aria-hidden
              />
              <button
                type="button"
                onClick={toggle}
                aria-label="Mở rộng sidebar"
                aria-expanded={false}
                title="Mở rộng sidebar"
                className="absolute inset-0 flex items-center justify-center rounded-lg opacity-0 outline-none transition-opacity duration-200 hover:opacity-100 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sidebar-accent"
              >
                <PanelLeftOpen className="size-4" aria-hidden />
              </button>
            </span>
          ) : (
            <>
              <Link href="/" onClick={(e) => path === "/tickets" && fly(e, captureRows)} className={cn("flex min-w-0 items-center gap-2.5 rounded-lg", FOCUS)}>
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand-logo text-white">
                  <Waypoints className="size-4" strokeWidth={2.25} aria-hidden />
                </span>
                <span className="flex min-w-0 items-center gap-[0.25em] text-[17px] font-semibold tracking-tight whitespace-nowrap text-sidebar-fg">
                  <span className="truncate">MeshQuery</span>
                  <span className="shrink-0 pr-[0.05em] text-[1.05em] font-bold tracking-tight text-sidebar-muted italic">
                    AI
                  </span>
                </span>
              </Link>
              <button
                type="button"
                onClick={toggle}
                aria-label="Thu gọn sidebar"
                aria-expanded
                title="Thu gọn sidebar"
                className={cn("flex size-8 shrink-0 items-center justify-center rounded-lg text-sidebar-muted transition-colors hover:bg-sidebar-hover hover:text-sidebar-fg", FOCUS)}
              >
                <PanelLeftClose className="size-4" aria-hidden />
              </button>
            </>
          )}
        </div>

        <Divider />

        {isAnalyst ? (
          collapsed ? (
            // Mỗi nhóm 1 icon (bấm → mở rộng + cuộn tới nhóm); vùng trống bấm → mở rộng.
            <QueueRail
              onExpand={expand}
              onOpen={(g) => {
                setQueueTarget(g);
                expand();
              }}
            />
          ) : (
            // Analyst: tìm kiếm, chip lọc và danh sách ticket ngay dưới logo (thay cột hàng đợi giữa).
            <nav aria-label="Hàng đợi duyệt" className="mt-3 flex min-h-0 flex-1 flex-col">
              <QueuePanel scrollTo={queueTarget} onScrolled={clearQueueTarget} />
            </nav>
          )
        ) : (
          <>
            {isManager && (
              <nav aria-label="Điều hướng chính" className="flex shrink-0 flex-col px-3 pt-3 pb-5">
                <div className="flex flex-col gap-1">
                  <RailTooltip enabled={collapsed} label="Câu hỏi mới">
                    {/* Màn /ask riêng: đang ở /ask mà bấm lại → focus ô hỏi. */}
                    <Link
                      href="/ask"
                      aria-current={askActive ? "page" : undefined}
                      onClick={(e) => {
                        // Thu gọn: bấm cũng mở rộng sidebar.
                        if (collapsed) expand();
                        if (askActive) document.getElementById("question")?.focus();
                        if (path === "/tickets") fly(e, captureRows);
                      }}
                      className={cn(
                        "group flex h-10 items-center gap-2.5 overflow-hidden rounded-lg bg-brand-logo px-3 text-sm font-medium text-white transition-[background-color,transform] duration-200 ease-out-soft hover:bg-[#17304F] active:scale-[0.97] dark:bg-[#1E4E8C] dark:hover:bg-[#2A5E9E]",
                        FOCUS,
                      )}
                    >
                      <Plus className="size-4 shrink-0 transition-transform duration-300 ease-out-soft group-hover:rotate-90" aria-hidden />
                      <span className={cn("whitespace-nowrap", collapsed && "sr-only")}>Câu hỏi mới</span>
                    </Link>
                  </RailTooltip>
                  <RailTooltip
                    enabled={collapsed}
                    label={
                      <>
                        Ticket của tôi
                        {ticketCount !== undefined && <span className="font-mono tabular-nums opacity-70">{ticketCount}</span>}
                      </>
                    }
                  >
                    <Link
                      href="/tickets"
                      onClick={(e) => {
                        if (collapsed) expand();
                        if (path !== "/tickets") fly(e, captureTickets);
                      }}
                      aria-current={ticketsActive ? "page" : undefined}
                      className={cn(
                        "flex h-10 items-center gap-2.5 overflow-hidden rounded-lg px-3 text-sm transition-colors duration-150",
                        ticketsActive ? "bg-sidebar-hover font-medium" : "hover:bg-sidebar-hover",
                        FOCUS,
                      )}
                    >
                      <Inbox className="size-4 shrink-0 text-sidebar-muted" aria-hidden />
                      <span className={cn("flex-1 text-left whitespace-nowrap", collapsed && "sr-only")}>Ticket của tôi</span>
                      {ticketCount !== undefined && !collapsed && <CountBadge value={ticketCount} className="bg-sidebar-card" />}
                    </Link>
                  </RailTooltip>
                </div>
              </nav>
            )}
            {/* Màn "Ticket của tôi" đã có đủ ticket → ẩn "Gần đây". */}
            {isManager && path !== "/tickets" ? (
              <>
                <Divider />
                <RecentTickets collapsed={collapsed} onExpand={expand} />
              </>
            ) : (
              <div className={cn("flex-1", collapsed && "cursor-pointer")} onClick={collapsed ? expand : undefined} aria-hidden />
            )}
          </>
        )}
      </div>
      {user && <UserMenu collapsed={collapsed} />}
      {/* Cuối aside → Tab tới thanh kéo sau khi qua hết mục sidebar. Thu gọn thì không kéo giãn. */}
      {!collapsed && <SidebarResizer width={width} resize={resize} />}
    </aside>
  );
}

/**
 * Manager: 8 ticket, chia nhóm theo trạng thái, có kết quả (published) đứng trước, bấm mở báo cáo; còn lại không bấm được.
 * Ticket chưa sang Analyst thì không hiện.
 * Chỉ ticket đang mở sổ các phần (Dashboard / Bảng chi tiết / Toàn bộ).
 * Nháy đúp vào ticket có kết quả → ẩn khỏi đây; chỉ hiện lại trong lúc báo cáo đó đang mở.
 * Trỏ / focus vào mục → thẻ nổi có đủ câu hỏi + trạng thái.
 * Thu gọn: mỗi nhóm trạng thái là một ô icon có chấm màu nhóm, tooltip "Nhóm · số ticket"; bấm → mở rộng + cuộn tới nhóm.
 */
function RecentTickets({ collapsed, onExpand }: { collapsed: boolean; onExpand(): void }) {
  const q = useTickets();
  const { user } = useDemoUser();
  const hidden = useHiddenReports(user?.id);
  const router = useRouter();
  const path = usePathname();
  const headingId = useId();
  // Màn đang xem trước cú bấm đầu của nháy đúp (cú đó đã mở báo cáo).
  const before = useRef(path);
  const all = sortRecent((q.data ?? []).filter(reachedAnalyst));
  const isOpen = (v: TicketView) => path === `/tickets/${v.ticket.ticket_id}`;
  // Mở báo cáo → tab Dashboard (thanh tab ở màn kết quả); rời báo cáo → "Toàn bộ". Trước khi vẽ → không nháy "Toàn bộ".
  const openId = path.match(/^\/tickets\/([^/]+)$/)?.[1];
  useLayoutEffect(() => {
    if (!openId) return;
    setGatePart(openId, "dashboard");
    return () => setGatePart(openId, "all");
  }, [openId]);
  const items = all.filter((v) => isOpen(v) || !hidden.includes(v.ticket.ticket_id)).filter((v, i) => i < 8 || isOpen(v));
  const { tipProps, onScroll, tip } = useTicketTip(items, "manager");
  // Lọc theo nhóm trạng thái (chỉ khi mở rộng), nhớ trong localStorage.
  const [filter, setFilter] = useState(ALL_FILTER);
  useLayoutEffect(() => {
    try {
      const saved = localStorage.getItem(FILTER_KEY);
      if (saved && (saved === ALL_FILTER || FILTER_GROUPS.some((g) => g.label === saved))) setFilter(saved);
    } catch {}
  }, []);
  const pickFilter = (v: string) => {
    setFilter(v);
    try {
      localStorage.setItem(FILTER_KEY, v);
    } catch {}
  };
  // Vừa rời "Ticket của tôi": các dòng trong bảng bay về đây (thu gọn: không có danh sách → bỏ qua).
  useLayoutEffect(flyBack, []);
  // Bấm icon nhóm ở cột thu gọn: mở rộng rồi cuộn tới nhóm đó + nháy nhẹ tiêu đề nhóm.
  const [target, setTarget] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  useEffect(() => {
    if (collapsed || !target) return;
    document.getElementById(`${headingId}-${target}`)?.closest("[role=group]")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    setFlash(target);
    setTarget(null);
  }, [collapsed, target, headingId]);
  useEffect(() => {
    if (!flash) return;
    const t = window.setTimeout(() => setFlash(null), 1200);
    return () => window.clearTimeout(t);
  }, [flash]);
  const openGroup = (label: string) => {
    // Đang lọc nhóm khác → bỏ lọc để nhóm cần tới có trong danh sách.
    if (filter !== ALL_FILTER && filter !== label) pickFilter(ALL_FILTER);
    setTarget(label);
    onExpand();
  };

  // Chia nhóm theo nhãn trạng thái ("Có kết quả" trước, giữ thứ tự trong nhóm).
  const groups: { label: string; dot: string; items: TicketView[] }[] = [];
  for (const v of items) {
    const label = RECENT_LABEL[v.ticket.status as keyof typeof RECENT_LABEL] ?? v.ticket.status;
    const g = groups.find((x) => x.label === label);
    if (g) g.items.push(v);
    else groups.push({ label, dot: GROUP_DOT[ticketBadge(v.ticket.status, "manager").tone], items: [v] });
  }
  // Trong mỗi nhóm: mới nhất lên đầu (updated_at, thiếu thì created_at; bằng nhau → id giảm dần). Thứ tự nhóm giữ nguyên.
  const time = (v: TicketView) => Date.parse(v.ticket.updated_at || v.ticket.created_at) || 0;
  for (const g of groups) g.items.sort((a, b) => time(b) - time(a) || b.ticket.ticket_id.localeCompare(a.ticket.ticket_id));
  const counts = Object.fromEntries(groups.map((g) => [g.label, g.items.length]));
  // Ticket bị lọc không render → không có [data-recent-id] → hiệu ứng bay tự bỏ qua.
  const shown = filter === ALL_FILTER ? groups : groups.filter((g) => g.label === filter);

  /** Bấm ticket có kết quả: mở báo cáo; nháy đúp: ẩn khỏi "Gần đây". */
  /**
   * Bấm ticket: mở báo cáo. Bấm lại ticket đang mở: đóng, về /ask (ticket thu lại).
   * Nháy đúp (ẩn ticket) vẫn đúng: cú 1 đã mở / đóng, cú 2 bị chặn, rồi onDoubleClick ẩn và về màn trước cú 1
   * (cú 1 bấm ticket đang mở → `before` = chính nó → về /ask, khớp với cú 1).
   */
  const linkHandlers = (id: string, href: string, current: boolean) => ({
    onClick: (e: ReactMouseEvent) => {
      if (e.detail > 1) return e.preventDefault(); // cú bấm thứ hai của nháy đúp
      before.current = path;
      // Ctrl / Cmd / Shift + bấm (mở tab mới…) → để trình duyệt xử lý như thường.
      if (current && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        router.push("/ask");
      }
    },
    onDoubleClick: () => {
      if (!user) return;
      hideReport(user.id, id);
      router.replace(before.current === href ? "/ask" : before.current);
    },
  });

  /**
   * Mục ticket (v0 ticket-card): không chọn → không khung, rê chuột nền nhạt; đang chọn → thẻ trắng bo 12px, viền mảnh,
   * bóng nhẹ, vạch accent trái. Link con nằm ngoài thẻ, ngay dưới, thụt vào có đường dọc.
   * Nền / viền đặt trên chính phần tử [data-recent-id] (2 con: câu hỏi + mã) → hiệu ứng bay chụp đúng thẻ.
   */
  const row = (v: TicketView, label: string) => {
    const id = v.ticket.ticket_id;
    const clickable = v.ticket.status === "published";
    const href = `/tickets/${id}`;
    const current = isOpen(v);
    const common = {
      ...tipProps(id),
      "data-recent-id": id,
      className: cn(
        "group relative flex flex-col gap-1 rounded-xl border px-3 py-1.5 text-sm leading-5 transition-[background-color,box-shadow,border-color] duration-200 ease-out-soft",
        current
          ? "border-sidebar-line bg-sidebar-card shadow-[0_2px_8px_-4px_rgb(24_24_27/0.14)] before:absolute before:inset-y-2 before:-left-px before:w-[3px] before:rounded-r-full before:bg-brand-accent"
          : "border-transparent",
        clickable ? !current && "hover:bg-sidebar-hover" : "cursor-default",
        FOCUS_IN,
      ),
    };
    const body = <RecentBody question={v.ticket.question} label={label} current={current} />;
    return (
      <li key={id} className="flex flex-col">
        {clickable ? (
          <Link href={href} aria-current={current ? "page" : undefined} {...linkHandlers(id, href, current)} {...common}>
            {body}
          </Link>
        ) : (
          // Chưa có kết quả để mở: không có href, vẫn focus được để xem thẻ nổi.
          <div role="link" aria-disabled="true" tabIndex={0} {...common}>
            {body}
          </div>
        )}
      </li>
    );
  };

  /** Thu gọn: mỗi nhóm trạng thái 1 ô icon (chấm màu nhóm), tooltip "Nhóm · số ticket". Bấm → mở rộng + cuộn tới nhóm. */
  const railGroup = (g: (typeof groups)[number]) => {
    const current = g.items.some(isOpen);
    const label = `${g.label} · ${g.items.length}`;
    return (
      <li key={g.label}>
        <RailTooltip
          enabled
          label={
            <>
              <span className={cn("size-2 rounded-full", g.dot)} />
              {label}
            </>
          }
        >
          <button
            type="button"
            onClick={() => openGroup(g.label)}
            aria-label={`${g.label}, ${g.items.length} ticket. Mở rộng sidebar`}
            aria-current={current ? "true" : undefined}
            className={cn(
              "relative flex size-10 items-center justify-center rounded-lg transition-[background-color,box-shadow,transform] duration-200 ease-out-soft active:scale-95",
              current
                ? "bg-sidebar-card text-sidebar-fg shadow-[0_0_0_1px_var(--color-sidebar-line),0_2px_8px_-4px_rgb(24_24_27/0.12)]"
                : "text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-fg",
              FOCUS_IN,
            )}
          >
            <MessageSquareText className={cn("size-4", current && "text-brand-accent")} aria-hidden />
            <span className={cn("absolute top-2 right-2 size-1.5 rounded-full ring-2", g.dot, current ? "ring-sidebar-card" : "ring-sidebar")} aria-hidden />
          </button>
        </RailTooltip>
      </li>
    );
  };

  if (collapsed)
    return (
      <section aria-label="Gần đây" className="flex min-h-0 flex-1 flex-col pt-5">
        {/* Bấm vùng trống của cột → mở rộng (chuột; bàn phím dùng các nút). */}
        <div
          className="scrollbar-sidebar flex min-h-0 flex-1 cursor-pointer flex-col items-center gap-3 overflow-y-auto px-3 pb-5"
          onClick={(e) => e.target === e.currentTarget && onExpand()}
        >
          <ul className="flex flex-col items-center gap-1">
            {groups.map((g, i) => (
              <Fragment key={g.label}>
                {i > 0 && (
                  <li className="flex justify-center py-1.5" aria-hidden>
                    <span className="h-px w-4 bg-sidebar-line" />
                  </li>
                )}
                {railGroup(g)}
              </Fragment>
            ))}
          </ul>
        </div>
      </section>
    );

  return (
    <section aria-labelledby={headingId} className="flex min-h-0 flex-1 flex-col gap-3 pt-5">
      {/* Tiêu đề phải nằm ngay trước [data-recent-list] (hiệu ứng bay dùng previousElementSibling). */}
      <div className="shrink-0 px-3">
        {/* Chính chữ "GẦN ĐÂY" là nút lọc (menu Tất cả / các nhóm). Chưa có ticket → chỉ là nhãn. */}
        {items.length > 0 ? (
          <div className="flex h-6 items-center px-3">
            <h2 id={headingId} className="flex min-w-0">
              <RecentFilter value={filter} counts={counts} total={items.length} onChange={pickFilter} />
            </h2>
          </div>
        ) : (
          <SectionLabel id={headingId}>Gần đây</SectionLabel>
        )}
      </div>
      <div data-recent-list onScroll={onScroll} className="scrollbar-sidebar flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-3 pb-5">
        {items.length === 0 ? (
          <p className="mx-1 rounded-lg border border-dashed border-sidebar-line px-4 py-6 text-center text-sm leading-relaxed text-sidebar-muted">
            Chưa có ticket nào. Câu hỏi bạn gửi sẽ xuất hiện ở đây.
          </p>
        ) : shown.length === 0 ? (
          <p className="mx-1 rounded-lg border border-dashed border-sidebar-line px-4 py-6 text-center text-sm leading-relaxed text-sidebar-muted">
            Không có ticket “{filter}” trong mục gần đây.{" "}
            <button type="button" onClick={() => pickFilter(ALL_FILTER)} className={cn("font-medium text-accent underline-offset-2 hover:underline", FOCUS)}>
              Xem tất cả
            </button>
          </p>
        ) : (
          shown.map((g, i) => (
            <div
              key={g.label}
              role="group"
              aria-labelledby={`${headingId}-${g.label}`}
              className={cn(
                "relative flex flex-col gap-1",
                // Kẻ ngăn giữa 2 nhóm: nằm giữa khoảng gap-6 (24px) → cách đều 12px trên/dưới; thụt theo lề danh sách (12px mỗi bên).
                i > 0 && "before:pointer-events-none before:absolute before:inset-x-0 before:-top-3 before:h-px before:bg-[#D6E2F0] dark:before:bg-white/10",
              )}
            >
              <div
                className={cn(
                  "-mx-1 flex items-center gap-2 rounded-md px-4 pb-0.5 transition-colors duration-500",
                  // Vừa bấm icon nhóm ở cột thu gọn → nháy nhẹ tiêu đề nhóm.
                  flash === g.label && "bg-sidebar-hover",
                )}
              >
                <span className={cn("size-2 shrink-0 rounded-full", g.dot)} aria-hidden />
                <h3 id={`${headingId}-${g.label}`} className="text-xs font-medium text-sidebar-muted">
                  {g.label}
                </h3>
              </div>
              <ul className="flex flex-col gap-0.5">{g.items.map((v) => row(v, g.label))}</ul>
            </div>
          ))
        )}
      </div>
      {tip}
    </section>
  );
}

function initials(id: string) {
  return id.replace(/_.*/, "").slice(0, 2).toUpperCase();
}

/** Khối người dùng ghim ở đáy sidebar (avatar + tên + vai trò), menu nguồn dữ liệu / đổi user / đăng xuất mở lên trên. */
function UserMenu({ collapsed }: { collapsed: boolean }) {
  const { user, switchUser } = useDemoUser();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  // Analyst: nguồn được cấp (theo domain của user) · Manager: hỏi được mọi nguồn
  const sources = user?.role === "manager" ? (Object.keys(DOMAINS) as DomainId[]) : (user?.domains ?? []);
  const ref = useRef<HTMLDivElement>(null);
  const role = user?.role === "analyst" ? "Data Analyst" : "Manager";

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const item = cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-sidebar-fg transition-colors duration-150 hover:bg-sidebar-hover focus-visible:bg-sidebar-hover", FOCUS_IN);

  return (
    // Analyst: cao bằng thanh hành động Gate → 2 kẻ ngang thẳng hàng (kẻ ngang vẽ bằng after, thụt 12px như v0).
    // before: khoảng hở 8px + 20px mờ dần phủ mép dưới danh sách (danh sách chừa đáy 20px → thẻ cuối cuộn lên xem đủ).
    <div
      ref={ref}
      data-user-block
      className={cn(
        "relative flex shrink-0 items-center bg-sidebar-bar px-3 py-3",
        collapsed ? "flex-col gap-1" : "gap-1",
        user?.role === "analyst" && "min-h-(--gate-bar-h)",
        "after:absolute after:inset-x-3 after:top-0 after:h-px after:bg-sidebar-line",
        "before:pointer-events-none before:absolute before:inset-x-0 before:bottom-full before:h-7 before:bg-linear-to-t before:from-sidebar before:from-[8px] before:to-transparent",
      )}
    >
      {open && (
        <div role="menu" aria-label="Tài khoản" className={cn("absolute bottom-full z-50 mb-2", collapsed ? "left-3 w-72" : "inset-x-3")}>
          <div className="animate-fade-in flex max-h-[calc(100dvh-5rem)] flex-col gap-0.5 overflow-y-auto rounded-xl border border-sidebar-line bg-sidebar-card p-1.5 text-sm text-sidebar-fg shadow-[0_12px_32px_-8px_rgb(24_24_27/0.18)]">
            <div className="px-3 py-2 text-xs text-sidebar-muted">
              Nguồn dữ liệu: <span className="font-medium text-sidebar-fg">{sources.map(domainLabel).join(", ") || "—"}</span>
            </div>
            <div className="mx-2 my-1 h-px bg-sidebar-line" aria-hidden />
            <div className="px-3 pt-1 pb-1.5 text-[11px] font-medium tracking-[0.14em] text-sidebar-muted uppercase">Đăng nhập với (demo)</div>
            {DEMO_USERS.map((u) => (
              <button
                key={u.id}
                role="menuitem"
                type="button"
                onClick={() => {
                  setOpen(false);
                  switchUser(u.id);
                  router.push(homePath(u));
                }}
                className={cn(item, user?.id === u.id && "font-medium")}
              >
                <Check className={cn("size-4 shrink-0 text-accent", user?.id !== u.id && "invisible")} aria-hidden />
                <span className="truncate">{u.id}</span>
                <span className="truncate text-xs font-normal text-sidebar-muted">· {u.label}</span>
              </button>
            ))}
            {/* Đăng xuất → về màn đăng nhập bằng mã nhân viên (xóa cả cookie demo_user). */}
            <div className="mx-2 my-1 h-px bg-sidebar-line" aria-hidden />
            <button
              role="menuitem"
              type="button"
              onClick={() => {
                setOpen(false);
                switchUser(null);
                router.push("/");
              }}
              className={cn(item, "text-ink-danger hover:bg-ink-danger/5 focus-visible:bg-ink-danger/5")}
            >
              <LogOut className="size-4 shrink-0" aria-hidden />
              Đăng xuất
            </button>
          </div>
        </div>
      )}
      {/* Thu gọn: nút đổi sáng/tối nằm trên avatar; mở rộng: bên phải khối user. */}
      {collapsed && <ThemeToggle collapsed />}
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        title={user ? `${user.id} · ${user.label}` : undefined}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex items-center gap-3 overflow-hidden rounded-lg px-1 py-1.5 text-left transition-colors duration-150 hover:bg-sidebar-hover aria-expanded:bg-sidebar-hover",
          collapsed ? "w-full" : "min-w-0 flex-1",
          FOCUS_IN,
        )}
      >
        <span className="relative flex size-8 shrink-0 items-center justify-center rounded-full bg-inverse text-[11px] font-semibold tracking-wide text-inverse-fg">
          {user ? initials(user.id) : "?"}
          <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full bg-ink-success ring-2 ring-sidebar" aria-hidden />
          <span className="sr-only">, đang trực tuyến</span>
        </span>
        <span className={cn("flex min-w-0 flex-1 flex-col whitespace-nowrap", collapsed && "sr-only")}>
          <span className="truncate text-sm font-semibold text-sidebar-fg">{user?.id}</span>
          <span className="truncate text-xs text-sidebar-muted">{role}</span>
        </span>
        {!collapsed && <ChevronsUpDown className="size-4 shrink-0 text-sidebar-muted" aria-hidden />}
      </button>
      {!collapsed && <ThemeToggle collapsed={false} />}
    </div>
  );
}

/** Nút đổi sáng/tối ở chân sidebar (Manager + Analyst); cùng trạng thái với màn đăng nhập (lib/theme.ts). */
function ThemeToggle({ collapsed }: { collapsed: boolean }) {
  const [theme, setTheme] = useTheme();
  const dark = theme === "dark";
  const label = dark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối";
  return (
    <RailTooltip enabled={collapsed} label={label}>
      <button
        type="button"
        onClick={() => setTheme(dark ? "light" : "dark")}
        aria-label={label}
        title={collapsed ? undefined : label}
        className={cn(
          "inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-sidebar-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg",
          FOCUS_IN,
        )}
      >
        {dark ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
      </button>
    </RailTooltip>
  );
}
