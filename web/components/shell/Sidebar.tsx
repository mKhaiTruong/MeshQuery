"use client";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Check, ChevronsUpDown, Inbox, LogOut, Moon, PanelLeftClose, PanelLeftOpen, Plus, Sun, Waypoints } from "lucide-react";
import { DOMAINS, type DomainId, type TicketStatus, type TicketView } from "@/lib/contract";
import { DEMO_USERS, homePath } from "@/lib/demo-users";
import { USE_MOCK } from "@/lib/api";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { managerTicketHref, reachedAnalyst } from "@/lib/ticket-selectors";
import { domainLabel, type Tone } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { hideReport, useHiddenReports } from "@/lib/hidden-reports";
import { captureRows, captureTickets, flyBack } from "@/lib/ticket-flight";
import { SIDEBAR_COLLAPSED, SidebarResizer, useSidebarCollapsed, useSidebarWidth } from "./SidebarResizer";
import { useTicketTip } from "./SidebarTicket";
import { useTheme } from "@/lib/theme";
import { setGatePart } from "@/lib/gate-part";
import { RailTooltip } from "./RailTooltip";
import { QueuePanel, QueueRail } from "@/components/analyst/QueuePanel";
import { TourButton } from "@/components/onboarding/ProductTour";
import { managerNotifications, useNotifications } from "@/lib/notifications";
import { NotificationBell } from "./NotificationBell";
import { BrandAI } from "./BrandWordmark";
import {
  RailDivider,
  RailStatusButton,
  SectionDivider,
  SectionLabel,
  StatusAccordion,
  StatusIcon,
  newestFirst,
  statusLayout,
  ticketRowClass,
  useStatusAccordion,
  type StatusGroup,
} from "./StatusSections";

/* Giao diện theo v0 (app-sidebar.tsx); màu qua token sidebar-* (sáng/tối ở app/globals.css). Logic giữ như cũ. */

/** Vòng focus trong sidebar. */
const FOCUS = "outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sidebar-accent";
/** Vòng focus vẽ vào trong (mục nằm sát mép / trong vùng cuộn). */
const FOCUS_IN = "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";

function Divider() {
  return <div className="mx-3 h-px shrink-0 bg-sidebar-line" aria-hidden />;
}

/**
 * Nhóm trạng thái của Manager (khu "Trạng thái" + icon ở cột thu gọn), theo thứ tự hiện.
 * Icon / màu dùng chung với thẻ thông báo và chip "Ticket của tôi" (lib/status-colors.ts).
 */
type GroupId = "published" | "pending" | "failed" | "rejected";
const STATUS_GROUPS: { id: GroupId; label: string; tone: Tone; statuses: TicketStatus[] }[] = [
  { id: "published", label: "Có kết quả", tone: "published", statuses: ["published"] },
  { id: "pending", label: "Chờ duyệt", tone: "gate1", statuses: ["awaiting_plan_approval", "awaiting_report_review"] },
  { id: "failed", label: "Lỗi", tone: "failed", statuses: ["failed"] },
  { id: "rejected", label: "Từ chối", tone: "closed", statuses: ["rejected"] },
];
const GROUP_IDS = STATUS_GROUPS.map((g) => g.id);
const groupOf = (v: TicketView) => STATUS_GROUPS.find((g) => g.statuses.includes(v.ticket.status));
/** Các dòng accordion đang mở, nhớ trên trình duyệt này. */
const OPEN_KEY = "recent_open_groups";
/**
 * Ruột mục ticket Manager: chỉ câu hỏi 1 dòng (xem đủ ở thẻ nổi; analyst / thời gian đã có ở màn bên phải).
 * Con đầu là câu hỏi: hiệu ứng bay đo con đầu; con thứ 2 (icon trạng thái ở "Gần đây") là tùy chọn và mờ đi khi bay.
 */
function RecentBody({ question, label, current, unread, className }: {
  question: string;
  label: string;
  current: boolean;
  unread: boolean;
  className?: string;
}) {
  return (
    <span className={cn("text-fade block text-sidebar-fg", unread ? "font-bold" : current ? "font-semibold" : "font-normal", className)}>
      {question}
      <span className="sr-only">, {label}{unread && ", chưa xem"}</span>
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
              <Link href="/app" onClick={(e) => path === "/tickets" && fly(e, captureRows)} className={cn("flex min-w-0 items-center gap-2.5 rounded-lg", FOCUS)}>
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand-logo text-white">
                  <Waypoints className="size-4" strokeWidth={2.25} aria-hidden />
                </span>
                <span className="flex min-w-0 items-center gap-[0.25em] text-[17px] font-semibold tracking-tight whitespace-nowrap text-sidebar-fg">
                  <span className="truncate">MeshQuery</span>
                  <BrandAI className="text-sidebar-muted" />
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
                        "group flex h-10 items-center gap-2.5 overflow-hidden rounded-lg bg-brand-logo px-3 text-type-ui font-medium text-white transition-[background-color,transform] duration-200 ease-out-soft hover:bg-[#17304F] active:scale-[0.97] dark:bg-[#1E4E8C] dark:hover:bg-[#2A5E9E]",
                        FOCUS,
                      )}
                    >
                      <Plus className="size-4 shrink-0 transition-transform duration-300 ease-out-soft group-hover:rotate-90" aria-hidden />
                      <span className={cn("whitespace-nowrap", collapsed && "sr-only")}>Câu hỏi mới</span>
                    </Link>
                  </RailTooltip>
                  <RailTooltip enabled={collapsed} label="Ticket của tôi">
                    <Link
                      href="/tickets"
                      onClick={(e) => {
                        if (collapsed) expand();
                        if (path !== "/tickets") fly(e, captureTickets);
                      }}
                      aria-current={ticketsActive ? "page" : undefined}
                      className={cn(
                        // Viền 1px như khung nút; px-[11px] bù viền → icon thẳng hàng icon "Câu hỏi mới" (thu gọn: ô vuông 40px ôm icon).
                        "flex h-10 items-center gap-2.5 overflow-hidden rounded-lg border border-sidebar-line px-[11px] text-type-ui font-medium transition-colors duration-150",
                        ticketsActive ? "bg-sidebar-hover" : "hover:bg-sidebar-hover",
                        FOCUS,
                      )}
                    >
                      <Inbox className="size-4 shrink-0 text-sidebar-muted" aria-hidden />
                      <span className={cn("flex-1 text-left whitespace-nowrap", collapsed && "sr-only")}>Ticket của tôi</span>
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
 * Phần giữa sidebar Manager, cuộn chung (khung dùng chung với Analyst: components/shell/StatusSections.tsx):
 * - "Trạng thái": 4 dòng accordion (Có kết quả · Chờ duyệt · Lỗi · Từ chối), bấm → thả danh sách ticket của trạng thái đó.
 *   Mở 1 dòng tại một thời điểm (mở dòng khác → dòng cũ thu lại), nhớ trong localStorage; dòng chứa ticket đang mở tự mở; trạng thái 0 ticket không mở được. Chuông bên phải nhãn.
 * - "Gần đây": mọi ticket, mới nhất trên, không chia nhóm, icon trạng thái nhỏ bên phải.
 * Ticket có kết quả mở báo cáo; ticket lỗi hoặc bị từ chối mở đúng dòng trong "Ticket của tôi".
 * Nháy đúp ticket ở "Gần đây" → ẩn khỏi "Gần đây" (vẫn còn trong "Trạng thái"); chỉ hiện lại trong lúc báo cáo đó đang mở.
 * Trỏ / focus vào mục → thẻ nổi có đủ câu hỏi + trạng thái + giờ.
 * Thu gọn: chuông + 4 icon trạng thái; bấm icon → mở rộng, mở đúng dòng đó và cuộn tới.
 */
function RecentTickets({ collapsed, onExpand }: { collapsed: boolean; onExpand(): void }) {
  const q = useTickets();
  const { user } = useDemoUser();
  const hidden = useHiddenReports(user?.id);
  const router = useRouter();
  const path = usePathname();
  const statusId = useId();
  const recentId = useId();
  // Màn đang xem trước cú bấm đầu của nháy đúp (cú đó đã mở báo cáo).
  const before = useRef(path);
  const all = newestFirst((q.data ?? []).filter(reachedAnalyst));
  const isOpen = (v: TicketView) => path === `/tickets/${v.ticket.ticket_id}`;
  // Mở báo cáo → tab Dashboard (thanh tab ở màn kết quả); rời báo cáo → "Toàn bộ". Trước khi vẽ → không nháy "Toàn bộ".
  const openId = path.match(/^\/tickets\/([^/]+)$/)?.[1];
  useLayoutEffect(() => {
    if (!openId) return;
    setGatePart(openId, "dashboard");
    return () => setGatePart(openId, "all");
  }, [openId]);
  // Chuông: ticket của mình có kết quả / bị từ chối / lỗi mà chưa xem (mở ticket → tự tính đã xem).
  const allNotes = useMemo(() => managerNotifications(q.data ?? []), [q.data]);
  const notes = useNotifications("manager", allNotes, openId);
  const recent = all.filter((v) => isOpen(v) || !hidden.includes(v.ticket.ticket_id));
  const groups: StatusGroup<GroupId>[] = STATUS_GROUPS.map((g) => ({ ...g, items: all.filter((v) => groupOf(v)?.id === g.id) }));
  const { tipProps, onScroll, tip } = useTicketTip(all, "manager");
  const current = all.find(isOpen);
  const acc = useStatusAccordion({ storageKey: OPEN_KEY, ids: GROUP_IDS, currentId: current?.ticket.ticket_id, currentGroup: current && groupOf(current)?.id, collapsed, onExpand });
  const statusMin = statusLayout(groups, (g) => acc.expanded.includes(g.id)).minHeight;

  // Vừa rời "Ticket của tôi": các dòng trong bảng bay về "Gần đây" (thu gọn: không có danh sách → bỏ qua).
  useLayoutEffect(flyBack, []);

  /**
   * Bấm ticket: mở báo cáo. Bấm lại ticket đang mở: đóng, về /ask (ticket thu lại).
   * Ở "Gần đây", nháy đúp (ẩn ticket) vẫn đúng: cú 1 đã mở / đóng, cú 2 bị chặn, rồi onDoubleClick ẩn và về màn trước cú 1
   * (cú 1 bấm ticket đang mở → `before` = chính nó → về /ask, khớp với cú 1).
   */
  const linkHandlers = (id: string, href: string, current: boolean, hideable: boolean) => ({
    onClick: (e: ReactMouseEvent) => {
      if (hideable && e.detail > 1) return e.preventDefault(); // cú bấm thứ hai của nháy đúp
      before.current = path;
      // Ctrl / Cmd / Shift + bấm (mở tab mới…) → để trình duyệt xử lý như thường.
      if (current && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        router.push("/ask");
      }
    },
    onDoubleClick: hideable
      ? () => {
          if (!user) return;
          hideReport(user.id, id);
          router.replace(before.current === href ? "/ask" : before.current);
        }
      : undefined,
  });

  /** Mục ticket. `recent`: mục ở "Gần đây" (có [data-recent-id] cho hiệu ứng bay + icon trạng thái bên phải). */
  const row = (v: TicketView, recent: boolean, unread = false) => {
    const id = v.ticket.ticket_id;
    const g = groupOf(v);
    const label = g?.label ?? v.ticket.status;
    const href = managerTicketHref(v.ticket);
    const cur = isOpen(v);
    const common = {
      ...tipProps(id),
      ...(recent ? { "data-recent-id": id } : {}),
      className: ticketRowClass({ current: cur, clickable: !!href, inline: recent }),
    };
    const body = (
      <>
        <RecentBody question={v.ticket.question} label={label} current={cur} unread={unread && !cur} className={recent ? "min-w-0 flex-1" : undefined} />
        {recent && g && <StatusIcon tone={g.tone} className="size-3" />}
      </>
    );
    return (
      <li key={id} className="flex flex-col">
        {href ? (
          <Link href={href} aria-current={cur ? "page" : undefined} {...(v.ticket.status === "published" ? linkHandlers(id, href, cur, recent) : {})} {...common}>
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

  if (collapsed)
    return (
      <section aria-label="Trạng thái" className="flex min-h-0 flex-1 flex-col pt-5">
        {/* Bấm vùng trống của cột → mở rộng (chuột; bàn phím dùng các nút).
            Không px-3: rail 64px trừ viền 1px còn 63px, 12 + 40 + 12 tràn 1px → thanh cuộn ngang; căn giữa bằng items-center + chặn cuộn ngang. */}
        <div
          className="scrollbar-sidebar flex min-h-0 flex-1 cursor-pointer flex-col items-center gap-3 overflow-x-hidden overflow-y-auto pb-5"
          onClick={(e) => e.target === e.currentTarget && onExpand()}
        >
          <ul className="flex flex-col items-center gap-1">
            {/* Chuông trên các icon trạng thái; bấm → mở drawer thông báo (không cần mở rộng sidebar). */}
            <li>
              <NotificationBell variant="rail" role="manager" items={notes} />
            </li>
            <RailDivider />
            {groups.map((g) => (
              <RailStatusButton key={g.id} group={g} current={g.items.some(isOpen)} onClick={() => acc.openFromRail(g.id)} />
            ))}
          </ul>
        </div>
      </section>
    );

  return (
    // Khung giữa không cuộn, là size container (100cqh cho statusLayout). Thiếu chỗ nhả theo thứ tự: "Gần đây" co còn tiêu đề
    // (sát khối user) → ô nhóm đang mở 6 → 2 → 1 ticket → khu "Trạng thái" tự cuộn (dự phòng cuối).
    // pb-4: khi "Gần đây" còn tiêu đề, khoảng dưới tiêu đề (tới viền khối user) = khoảng trên (vạch ngăn my-4) = 16px.
    // pt-3 + pt-2 trong khu "Trạng thái" = 20px như cũ: đệm nằm trong vùng cuộn để badge chuông (nhô ~8px trên nhãn) không bị cắt.
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden px-3 pt-3 pb-4 [container-type:size]">
      <section data-tour="status-groups" aria-labelledby={statusId} onScroll={onScroll} style={{ minHeight: statusMin }} className="scrollbar-sidebar -mx-3 flex min-h-0 flex-initial flex-col gap-2 overflow-x-hidden overflow-y-auto overscroll-contain px-3 pt-2 transition-[min-height] duration-200 ease-out-soft motion-reduce:transition-none">
        <SectionLabel id={statusId} trailing={<NotificationBell role="manager" items={notes} className="-mr-1.5" />}>
          Trạng thái
        </SectionLabel>
        <StatusAccordion
          idPrefix={acc.idPrefix}
          groups={groups}
          expanded={acc.expanded}
          flash={acc.flash}
          notifications={notes}
          onToggle={acc.setGroupOpen}
          renderRow={(v, unread) => row(v, false, unread)}
          onScroll={onScroll}
        />
      </section>

      <SectionDivider />

      {/* flex-1 (cơ sở 0): chỉ nhận phần còn lại sau "Trạng thái" → co trước, thấp nhất còn tiêu đề. */}
      <section aria-labelledby={recentId} className="flex min-h-6 flex-1 flex-col gap-2">
        {/* Tiêu đề phải nằm ngay trước [data-recent-list] (hiệu ứng bay dùng previousElementSibling). */}
        <SectionLabel id={recentId}>Gần đây</SectionLabel>
        {recent.length === 0 ? (
          <p className="mx-1 rounded-lg border border-dashed border-sidebar-line px-4 py-6 text-center text-sm leading-relaxed text-sidebar-muted">
            Chưa có ticket nào. Câu hỏi bạn gửi sẽ xuất hiện ở đây.
          </p>
        ) : (
          // Danh sách tự cuộn (tiêu đề đứng yên); -mx-3 px-3 để thanh cuộn nằm sát mép sidebar như trước.
          <ul data-recent-list onScroll={onScroll} className="scrollbar-sidebar -mx-3 flex min-h-0 flex-1 flex-col gap-0.5 overflow-x-hidden overflow-y-auto overscroll-contain px-3">
            {recent.map((v) => row(v, true))}
          </ul>
        )}
      </section>
      {tip}
    </div>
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
    // before: lớp mờ 16px (8px đặc + 8px mờ dần) chỉ phủ khoảng đệm đáy pb-4 của phần giữa → không đè tiêu đề "Gần đây" khi nó bị đẩy sát đáy.
    <div
      ref={ref}
      data-user-block
      className={cn(
        "relative flex shrink-0 items-center bg-sidebar-bar px-3 py-3",
        collapsed ? "flex-col gap-1" : "gap-1",
        user?.role === "analyst" && "min-h-(--gate-bar-h)",
        "after:absolute after:inset-x-3 after:top-0 after:h-px after:bg-sidebar-line",
        "before:pointer-events-none before:absolute before:inset-x-0 before:bottom-full before:h-4 before:bg-linear-to-t before:from-sidebar before:from-[8px] before:to-transparent",
      )}
    >
      {open && (
        <div role="menu" aria-label="Tài khoản" className={cn("absolute bottom-full z-50 mb-2", collapsed ? "left-3 w-72" : "inset-x-3")}>
          <div className="animate-fade-in flex max-h-[calc(100dvh-5rem)] flex-col gap-0.5 overflow-y-auto rounded-xl border border-sidebar-line bg-sidebar-card p-1.5 text-sm text-sidebar-fg shadow-[0_12px_32px_-8px_rgb(24_24_27/0.18)]">
            <div className="px-3 py-2 text-xs text-sidebar-muted">
              Nguồn dữ liệu: <span className="font-medium text-sidebar-fg">{sources.map(domainLabel).join(", ") || "—"}</span>
            </div>
            <div className="mx-2 my-1 h-px bg-sidebar-line" aria-hidden />
            {/* Đổi user không cần mật khẩu: chỉ ở chế độ mock; backend thật (JWT) phải đăng xuất rồi đăng nhập lại. */}
            {USE_MOCK && (
              <div className="px-3 pt-1 pb-1.5 text-[11px] font-medium tracking-[0.14em] text-sidebar-muted uppercase">Đăng nhập với (demo)</div>
            )}
            {(USE_MOCK ? DEMO_USERS : []).map((u) => (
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
      {collapsed && <TourButton collapsed />}
      {collapsed && <ThemeToggle collapsed />}
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        title={user ? `${user.id} · ${user.label}` : undefined}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          // Viền 1px như "Ticket của tôi". Mở rộng: cao 44px, avatar cách viền đều 6px (5px + viền); thu gọn: ô vuông 40px ôm avatar.
          "flex items-center gap-3 overflow-hidden rounded-lg border border-sidebar-line text-left transition-colors duration-150 hover:bg-sidebar-hover aria-expanded:bg-sidebar-hover",
          collapsed ? "size-10 shrink-0 justify-center" : "min-w-0 flex-1 py-[5px] pr-2.5 pl-[5px]",
          FOCUS_IN,
        )}
      >
        <span className="relative flex size-8 shrink-0 items-center justify-center rounded-full bg-inverse text-[11px] font-semibold tracking-wide text-inverse-fg">
          {user ? initials(user.id) : "?"}
          <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full bg-ink-success ring-2 ring-sidebar" aria-hidden />
          <span className="sr-only">, đang trực tuyến</span>
        </span>
        <span className={cn("flex min-w-0 flex-1 flex-col whitespace-nowrap", collapsed && "sr-only")}>
          <span className="truncate text-type-ui font-semibold text-sidebar-fg">{user?.id}</span>
          <span className="truncate text-type-meta text-sidebar-muted">{role}</span>
        </span>
        {!collapsed && <ChevronsUpDown className="size-4 shrink-0 text-sidebar-muted" aria-hidden />}
      </button>
      {!collapsed && <ThemeToggle collapsed={false} />}
      {!collapsed && <TourButton collapsed={false} />}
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
