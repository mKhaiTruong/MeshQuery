"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Check, ChevronRight, ListChecks, MessageSquare, Plus, Sparkles } from "lucide-react";
import { DEMO_USERS } from "@/lib/demo-users";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { sortMine } from "@/lib/ticket-selectors";
import { cn } from "@/lib/cn";

/** Sidebar tối theo ảnh Figma 01-home-chat.png: logo · nút tạo mới · nav · gần đây · user. */
export function Sidebar() {
  const { user } = useDemoUser();
  const path = usePathname();
  const router = useRouter();
  const isManager = user?.role === "manager";

  const nav = !user
    ? []
    : isManager
      ? [{ href: "/tickets", label: "Ticket của tôi", icon: MessageSquare }]
      : [{ href: "/queue", label: "Hàng đợi duyệt", icon: ListChecks }];

  return (
    <aside className="flex w-64 shrink-0 flex-col bg-topbar text-topbar-fg">
      <Link href="/" className="flex items-center gap-3 px-5 pt-6 pb-5">
        <span className="inline-flex size-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 text-topbar shadow-md">
          <Sparkles className="size-5" aria-hidden />
        </span>
        <span className="text-lg font-semibold">
          MeshQuery <span className="text-sm font-medium text-brand-400">AI</span>
        </span>
      </Link>

      {isManager && (
        <div className="px-4">
          <button
            type="button"
            onClick={() => {
              router.push("/tickets");
              requestAnimationFrame(() => document.getElementById("question")?.focus());
            }}
            className="flex w-full items-center gap-2 rounded-full border border-white/15 bg-white/5 px-4 py-2 text-sm font-semibold hover:bg-white/10"
          >
            <Plus className="size-4" aria-hidden />
            Câu hỏi mới
          </button>
        </div>
      )}

      <nav aria-label="Điều hướng chính" className="mt-4 space-y-1 px-4">
        {nav.map(({ href, label, icon: Icon }) => {
          const active = path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-[var(--radius-md)] border-l-2 px-3 py-2.5 text-sm",
                active ? "border-brand-400 bg-white/10 font-medium text-white" : "border-transparent text-topbar-muted hover:bg-white/5 hover:text-topbar-fg",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="mx-4 mt-4 border-t border-white/10" />
      {isManager ? <RecentTickets /> : <div className="flex-1" />}

      <div className="border-t border-white/10 px-4 py-3">
        <p className="mb-3 flex items-center gap-2 text-xs text-topbar-muted">
          <span className="size-2 rounded-full bg-success" aria-hidden />
          Nguồn dữ liệu: Marketing, Sales
        </p>
        <UserMenu />
      </div>
    </aside>
  );
}

function RecentTickets() {
  const q = useTickets();
  const path = usePathname();
  const items = sortMine(q.data ?? []).slice(0, 8);
  return (
    <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-4 py-4">
      <h2 className="px-2 text-xs font-bold tracking-wider text-topbar-fg uppercase">Gần đây</h2>
      {items.length === 0 ? (
        <p className="mt-3 px-2 text-xs text-topbar-muted">Chưa có câu hỏi nào.</p>
      ) : (
        <ul className="mt-2 space-y-0.5">
          {items.map((v) => {
            const href = v.ticket.status === "published" ? `/tickets/${v.ticket.ticket_id}` : "/tickets";
            // Chỉ đánh dấu báo cáo đang mở; ticket chưa publish đều trỏ về /tickets nên không coi là "trang hiện tại".
            const current = v.ticket.status === "published" && path === href;
            return (
              <li key={v.ticket.ticket_id}>
                <Link
                  href={href}
                  title={v.ticket.question}
                  aria-current={current ? "page" : undefined}
                  className={cn(
                    "block truncate rounded-md px-2 py-1.5 text-[13px] hover:bg-white/5 hover:text-white",
                    current ? "bg-white/10 font-medium text-white" : "text-topbar-fg/85",
                  )}
                >
                  {v.ticket.question}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function initials(id: string) {
  return id.replace(/_.*/, "").slice(0, 2).toUpperCase();
}

function UserMenu() {
  const { user, switchUser } = useDemoUser();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-3 rounded-[var(--radius-md)] p-1.5 text-left hover:bg-white/5"
      >
        <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-full bg-divider text-xs font-semibold text-fg">
          {user ? initials(user.id) : "?"}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">{user?.id ?? "Chọn user"}</span>
          <span className="block truncate text-xs text-topbar-muted">{user?.label ?? "Đăng nhập demo"}</span>
        </span>
        <ChevronRight className="size-4 text-topbar-muted" aria-hidden />
      </button>
      {open && (
        <div role="menu" className="absolute bottom-full left-0 z-50 mb-2 w-72 rounded-[var(--radius-md)] border border-border bg-surface p-1 text-sm text-fg shadow-xl">
          <div className="px-3 py-2 text-xs font-semibold text-fg-muted">Đăng nhập với (demo)</div>
          {DEMO_USERS.map((u) => (
            <button
              key={u.id}
              role="menuitem"
              type="button"
              onClick={() => {
                setOpen(false);
                switchUser(u.id);
                router.push(u.role === "manager" ? "/tickets" : "/queue");
              }}
              className={cn("flex w-full items-center gap-2 rounded-md px-3 py-2 text-left hover:bg-canvas", user?.id === u.id && "bg-canvas")}
            >
              <Check className={cn("size-4 text-brand-600", user?.id !== u.id && "invisible")} aria-hidden />
              <span className="font-medium">{u.id}</span>
              <span className="text-xs text-fg-muted">· {u.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
