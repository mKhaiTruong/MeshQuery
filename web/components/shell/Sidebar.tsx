"use client";
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Check, ChevronUp, History, LogOut, MessageSquare, Plus, Sparkles, Table2 } from "lucide-react";
import { DOMAINS, type DomainId, type TicketStatus, type TicketView } from "@/lib/contract";
import { DEMO_USERS, homePath } from "@/lib/demo-users";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { reachedAnalyst, sortRecent } from "@/lib/ticket-selectors";
import { domainLabel, ticketBadge } from "@/lib/copy";
import { cn } from "@/lib/cn";
import type { GatePart } from "@/lib/gate-part";
import { hideReport, useHiddenReports } from "@/lib/hidden-reports";
import { captureRows, captureTickets, flyBack } from "@/lib/ticket-flight";
import { SidebarResizer, useSidebarWidth } from "./SidebarResizer";
import { ALL_PART, DASHBOARD_PART, HEADING, ListTitle, TicketBlockBody, TicketParts, blockClass, useTicketTip, type TicketPart } from "./SidebarTicket";
import { QueuePanel } from "@/components/analyst/QueuePanel";

/** Mục "Câu hỏi mới" + "Ticket của tôi": cùng kiểu khối với ticket, cao bằng ô tìm kiếm của Analyst; đang chọn: nền và màu chữ như logo. */
const navItem = (active: boolean) => cn("flex h-9 items-center gap-2", blockClass(active), active && "border-transparent! bg-gradient-to-br from-brand-400 to-brand-600 bg-origin-border text-topbar!");

/** Nhãn trạng thái ngắn theo góc nhìn Manager (nhãn đầy đủ nằm ở thẻ nổi). */
const RECENT_LABEL: Record<Exclude<TicketStatus, "needs_clarification" | "unsupported">, string> = {
  published: "Có kết quả",
  awaiting_plan_approval: "Chờ duyệt",
  awaiting_report_review: "Chờ duyệt",
  failed: "Lỗi",
  rejected: "Từ chối",
};

/** Các phần của báo cáo, sổ xuống dưới ticket đang mở. */
const REPORT_PARTS: TicketPart[] = [
  DASHBOARD_PART,
  { id: "tables", label: "Bảng chi tiết", icon: Table2 },
  ALL_PART,
];

/** Sidebar: logo · nút tạo mới · nav · gần đây. Khối user ghim ở đáy. */
export function Sidebar() {
  const { user } = useDemoUser();
  const path = usePathname();
  const isManager = user?.role === "manager";
  const { width, resize } = useSidebarWidth();

  const isAnalyst = user?.role === "analyst";
  const askActive = path.startsWith("/ask");
  // Analyst không còn mục "Hàng đợi duyệt": hàng đợi (tab lọc + danh sách) nằm thẳng trong sidebar.
  const nav = isManager ? [{ href: "/tickets", label: "Ticket của tôi", icon: MessageSquare }] : [];

  // Manager đổi giữa "Ticket của tôi" và màn khác: ticket bay giữa bảng và "Gần đây" (bấm mở tab mới thì không).
  const fly = (e: ReactMouseEvent, capture: () => void) => isManager && !e.ctrlKey && !e.metaKey && !e.shiftKey && capture();

  return (
    // Độ rộng kéo được 220–360px (SidebarResizer), lưu localStorage; relative để đặt thanh kéo ở mép phải.
    <aside style={{ width }} className="relative flex shrink-0 flex-col bg-sidebar text-sidebar-fg">
      {/* Mọi phần thẳng lề 16px hai bên */}
      <Link href="/" onClick={(e) => path === "/tickets" && fly(e, captureRows)} className="flex items-center gap-3 px-4 pt-4 pb-3">
        <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-brand-400 to-brand-600 text-topbar shadow-md">
          <Sparkles className="size-4" aria-hidden />
        </span>
        <span className="text-lg leading-tight font-semibold whitespace-nowrap">
          MeshQuery <span className="text-sm font-medium text-sidebar-accent">AI</span>
        </span>
      </Link>

      {isManager && (
        <div className="px-4">
          {/* Màn /ask riêng: đang mở thì nổi như mục nav; đang ở /ask mà bấm lại → focus ô hỏi. */}
          <Link
            href="/ask"
            aria-current={askActive ? "page" : undefined}
            onClick={(e) => {
              if (askActive) document.getElementById("question")?.focus();
              if (path === "/tickets") fly(e, captureRows);
            }}
            className={navItem(askActive)}
          >
            <Plus className="size-3.5 shrink-0" aria-hidden />
            Câu hỏi mới
          </Link>
        </div>
      )}

      {isAnalyst ? (
        // Analyst: tìm kiếm, chip lọc và danh sách ticket ngay dưới logo (thay cột hàng đợi giữa).
        <nav aria-label="Hàng đợi duyệt" className="flex min-h-0 flex-1 flex-col">
          <QueuePanel />
        </nav>
      ) : (
        <>
          <nav aria-label="Điều hướng chính" className="mt-2 space-y-2 px-4">
            {nav.map(({ href, label, icon: Icon }) => {
              const active = path.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={(e) => path !== href && fly(e, captureTickets)}
                  aria-current={active ? "page" : undefined}
                  className={navItem(active)}
                >
                  <Icon className="size-3.5 shrink-0" aria-hidden />
                  {label}
                </Link>
              );
            })}
          </nav>
          {/* Màn "Ticket của tôi" đã có đủ ticket → ẩn "Gần đây". */}
          {isManager && path !== "/tickets" ? <RecentTickets /> : <div className="flex-1" />}
        </>
      )}
      {user && <UserMenu />}
      {/* Cuối aside → Tab tới thanh kéo sau khi qua hết mục sidebar */}
      <SidebarResizer width={width} resize={resize} />
    </aside>
  );
}

/**
 * Manager: 8 ticket, có kết quả (published) đứng trước: viền xanh lá, bấm mở báo cáo; còn lại không bấm được,
 * chữ mờ hơn. Ticket chưa sang Analyst thì không hiện.
 * Ticket mới trả về nhất và ticket đang mở sổ sẵn các phần.
 * Nháy đúp vào ticket có kết quả → ẩn khỏi đây; chỉ hiện lại trong lúc báo cáo đó đang mở.
 * Trỏ / focus vào mục → thẻ nổi có đủ câu hỏi + trạng thái.
 */
function RecentTickets() {
  const q = useTickets();
  const { user } = useDemoUser();
  const hidden = useHiddenReports(user?.id);
  const router = useRouter();
  const path = usePathname();
  // Màn đang xem trước cú bấm đầu của nháy đúp (cú đó đã mở báo cáo).
  const before = useRef(path);
  // Phần đã bấm ở ticket chưa mở → báo cáo mở ra ở phần đó.
  const [picked, setPicked] = useState<{ id: string; part: GatePart } | null>(null);
  const all = sortRecent((q.data ?? []).filter(reachedAnalyst));
  const isOpen = (v: TicketView) => path === `/tickets/${v.ticket.ticket_id}`;
  const items = all.filter((v) => isOpen(v) || !hidden.includes(v.ticket.ticket_id)).filter((v, i) => i < 8 || isOpen(v));
  const { tipProps, onScroll, tip } = useTicketTip(items, "manager");
  // Vừa rời "Ticket của tôi": các dòng trong bảng bay về đây.
  useLayoutEffect(flyBack, []);

  return (
    <section className="animate-fade-in mt-3 flex min-h-0 flex-1 flex-col">
      <h2 className={cn(HEADING, "shrink-0 px-4")}>
        <ListTitle icon={<History className="size-3.5 shrink-0 text-sidebar-accent" aria-hidden />} label="Gần đây" />
      </h2>
      <div
        data-recent-list
        onScroll={onScroll}
        className="scrollbar-sidebar mt-1 min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]"
      >
        {items.length === 0 ? (
          <p className="px-4 py-2 text-xs text-sidebar-muted">Chưa có câu hỏi nào.</p>
        ) : (
          // Phải 10px + rãnh thanh cuộn 6px = 16px
          <ul className="space-y-2 pr-2.5 pb-5 pl-4">
            {items.map((v) => {
              const id = v.ticket.ticket_id;
              const clickable = v.ticket.status === "published";
              const href = `/tickets/${id}`;
              const current = isOpen(v);
              const common = {
                ...tipProps(id),
                "data-recent-id": id,
                className: cn("block py-[7px]", blockClass(clickable, clickable)),
              };
              const body = (
                <TicketBlockBody
                  ticket={v.ticket}
                  label={RECENT_LABEL[v.ticket.status as keyof typeof RECENT_LABEL]}
                  tone={ticketBadge(v.ticket.status, "manager").tone}
                  muted={!clickable && !current}
                />
              );
              return (
                <li key={id}>
                  {clickable ? (
                    <Link
                      href={href}
                      aria-current={current ? "page" : undefined}
                      onClick={(e) => {
                        if (e.detail > 1) return e.preventDefault(); // cú bấm thứ hai của nháy đúp
                        before.current = path;
                        if (!current) setPicked(null);
                      }}
                      onDoubleClick={() => {
                        if (!user) return;
                        hideReport(user.id, id);
                        router.replace(before.current === href ? "/ask" : before.current);
                      }}
                      {...common}
                    >
                      {body}
                    </Link>
                  ) : (
                    // Chưa có kết quả để mở: không có href, vẫn focus được để xem thẻ nổi.
                    <div role="link" aria-disabled="true" tabIndex={0} {...common}>
                      {body}
                    </div>
                  )}
                  {clickable && (current || v === all[0]) && (
                    <TicketParts
                      ticketId={id}
                      parts={REPORT_PARTS}
                      initial={picked?.id === id ? picked.part : "dashboard"}
                      onPick={
                        current
                          ? undefined
                          : (part) => {
                              setPicked({ id, part });
                              router.push(href);
                            }
                      }
                    />
                  )}
                </li>
              );
            })}
          </ul>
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
function UserMenu() {
  const { user, switchUser } = useDemoUser();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  // Analyst: nguồn được cấp (theo domain của user) · Manager: hỏi được mọi nguồn
  const sources = user?.role === "manager" ? (Object.keys(DOMAINS) as DomainId[]) : (user?.domains ?? []);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  return (
    // Dải hết bề ngang, đậm hơn sidebar một bậc. Analyst: cao bằng thanh hành động Gate → 2 kẻ ngang thẳng hàng.
    // before: khoảng hở 8px + 20px mờ dần phủ mép dưới danh sách (danh sách chừa đáy 20px → thẻ cuối cuộn lên xem đủ).
    <div
      ref={ref}
      data-user-block
      className={cn(
        "relative mt-2 flex shrink-0 items-center border-t border-sidebar-line-strong bg-sidebar-bar px-4 py-1.5",
        user?.role === "analyst" && "min-h-(--gate-bar-h)",
        "before:pointer-events-none before:absolute before:inset-x-0 before:bottom-[calc(100%+1px)] before:h-7 before:bg-linear-to-t before:from-sidebar before:from-[8px] before:to-transparent",
      )}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        title={user ? `${user.id} · ${user.label}` : undefined}
        onClick={() => setOpen((v) => !v)}
        className="flex h-9 w-full items-center gap-2.5 rounded-full border border-sidebar-line-strong bg-sidebar-card pr-3 pl-1.5 text-left transition-colors hover:bg-sidebar-hover focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent aria-expanded:bg-sidebar-hover"
      >
        <span className="relative inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-sidebar-line-strong text-[11px] font-semibold text-white">
          {user ? initials(user.id) : "?"}
          <span className="absolute -right-px -bottom-px size-2 rounded-full bg-emerald-400 ring-2 ring-sidebar-card" aria-hidden />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] leading-4 font-semibold text-sidebar-fg">{user?.id}</span>
          <span className="block truncate text-[11px] leading-3.5 text-sidebar-muted">{user?.role === "analyst" ? "Data Analyst" : "Manager"}</span>
        </span>
        <ChevronUp className={cn("size-4 shrink-0 text-sidebar-muted transition-transform motion-reduce:transition-none", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div
          role="menu"
          className="absolute bottom-full left-4 z-50 mb-2 max-h-[calc(100dvh-5rem)] w-72 overflow-y-auto rounded-[var(--radius-md)] border border-sidebar-line-strong bg-sidebar-card p-1 text-sm text-sidebar-fg shadow-xl"
        >
          <div className="px-3 py-2 text-xs text-sidebar-muted">
            Nguồn dữ liệu: <span className="font-medium text-sidebar-fg">{sources.map(domainLabel).join(", ") || "—"}</span>
          </div>
          <div className="mb-1 border-t border-sidebar-line-strong" />
          <div className="px-3 py-2 text-xs font-semibold text-sidebar-muted">Đăng nhập với (demo)</div>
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
              className={cn("flex w-full items-center gap-2 rounded-md px-3 py-2 text-left hover:bg-sidebar-hover focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent", user?.id === u.id && "bg-sidebar-hover text-white [--color-sidebar-muted:white]")}
            >
              <Check className={cn("size-4", user?.id !== u.id && "invisible")} aria-hidden />
              <span className="font-medium">{u.id}</span>
              <span className="text-xs text-sidebar-muted">· {u.label}</span>
            </button>
          ))}
          {/* Đăng xuất → về màn đăng nhập bằng mã nhân viên (xóa cả cookie demo_user). */}
          <div className="my-1 border-t border-sidebar-line-strong" />
          <button
            role="menuitem"
            type="button"
            onClick={() => {
              setOpen(false);
              switchUser(null);
              router.push("/");
            }}
            className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left hover:bg-sidebar-hover focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent"
          >
            <LogOut className="size-4 text-sidebar-muted" aria-hidden />
            <span className="font-medium">Đăng xuất</span>
          </button>
        </div>
      )}
    </div>
  );
}
