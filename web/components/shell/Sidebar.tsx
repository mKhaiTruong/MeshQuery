"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, ChevronRight, History, LayoutGrid, MessageSquare, Plus, ShieldCheck, Sparkles } from "lucide-react";
import { DOMAINS, type ConversationSummary } from "@/lib/contract";
import { DEMO_USERS } from "@/lib/demo-users";
import { dayGroup } from "@/lib/format";
import { cn } from "@/lib/cn";
import { useConversations, useDomainStatus } from "@/hooks/queries";
import { useCurrentUser } from "@/hooks/useCurrentUser";

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid size-9 place-items-center rounded-[10px] bg-gradient-to-br from-brand-200 to-brand-400 text-sidebar">
        <Sparkles className="size-5" aria-hidden />
      </span>
      <span className="text-lg font-bold tracking-tight text-white">
        MeshQuery <span className="text-sm font-semibold text-brand-400">AI</span>
      </span>
    </div>
  );
}

function NavItem({ href, icon: Icon, label, active }: { href: string; icon: typeof MessageSquare; label: string; active: boolean }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex items-center gap-3 rounded-[var(--radius-md)] border-l-2 px-3 py-2.5 text-sm transition-colors",
        active
          ? "border-brand-400 bg-sidebar-active font-medium text-white"
          : "border-transparent text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-fg",
      )}
    >
      <Icon className="size-[18px]" aria-hidden />
      {label}
    </Link>
  );
}

function RecentList({ items, activeId }: { items: ConversationSummary[]; activeId?: string }) {
  const groups = new Map<string, ConversationSummary[]>();
  for (const it of items) {
    const g = dayGroup(it.updated_at);
    groups.set(g, [...(groups.get(g) ?? []), it]);
  }
  if (!items.length) return <p className="px-3 py-2 text-xs text-sidebar-muted">Chưa có hội thoại nào.</p>;
  return (
    <div className="space-y-3">
      {[...groups.entries()].map(([g, list]) => (
        <div key={g}>
          <p className="px-3 pb-1 text-[10px] font-semibold tracking-wider text-sidebar-muted/70">{g}</p>
          <ul>
            {list.map((c) => (
              <li key={c.session_id}>
                <Link
                  href={`/chat/${c.session_id}`}
                  title={c.title}
                  className={cn(
                    "flex items-center gap-2 rounded-md px-3 py-1.5 text-[13px] transition-colors",
                    c.session_id === activeId ? "bg-sidebar-active text-white" : "text-sidebar-fg/85 hover:bg-sidebar-hover",
                  )}
                >
                  <span className="min-w-0 flex-1 truncate">{c.title}</span>
                  {c.last_status === "awaiting_approval" && (
                    <span className="shrink-0 rounded-full bg-warning-soft px-1.5 py-0.5 text-[10px] font-semibold text-warning">Chờ duyệt</span>
                  )}
                  {(c.last_status === "processing" || c.last_status === "running") && (
                    <span className="size-1.5 shrink-0 animate-pulse rounded-full bg-brand-400" aria-label="Đang xử lý" />
                  )}
                  {c.last_status === "error" && <AlertTriangle className="size-3.5 shrink-0 text-[#f0b35a]" aria-label="Có lỗi" />}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function DataSourceStatus() {
  const { data } = useDomainStatus();
  if (!data) return <p className="flex items-center gap-2 text-[11px] text-sidebar-muted"><span className="size-2 rounded-full bg-sidebar-muted" /> Đang kiểm tra nguồn…</p>;
  const bad = data.filter((d) => d.status !== "ok");
  return (
    <p className="flex items-center gap-2 text-[11px] text-sidebar-muted">
      <span className={cn("size-2 rounded-full", bad.length ? "bg-[#f0b35a]" : "bg-[#5ed8a6]")} aria-hidden />
      {bad.length ? `Sự cố: ${bad.map((d) => DOMAINS[d.domain].label).join(", ")}` : "Tất cả nguồn dữ liệu hoạt động"}
    </p>
  );
}

function UserSwitcher() {
  const { user, switchUser } = useCurrentUser();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  if (!user) return <div className="h-11" />;
  return (
    <div ref={ref} className="relative">
      {open && (
        <div role="menu" className="absolute bottom-full left-0 mb-2 w-full rounded-[var(--radius-lg)] border border-sidebar-active bg-sidebar-hover p-1.5 shadow-xl">
          <p className="px-2.5 py-1.5 text-[10px] font-semibold tracking-wider text-sidebar-muted uppercase">Đăng nhập với vai trò (demo)</p>
          {DEMO_USERS.map((u) => (
            <button
              key={u.id}
              role="menuitemradio"
              aria-checked={u.id === user.id}
              onClick={() => {
                setOpen(false);
                if (u.id !== user.id) switchUser(u.id);
              }}
              className="flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left hover:bg-sidebar-active"
            >
              <Check className={cn("mt-0.5 size-3.5 shrink-0 text-brand-400", u.id !== user.id && "invisible")} aria-hidden />
              <span>
                <span className="block text-[13px] font-medium text-white">
                  {u.name} · <span className="font-normal text-sidebar-fg/80">{u.role_label}</span>
                </span>
                <span className="block text-[11px] text-sidebar-muted">
                  {u.allowed_domains.length === 2 ? "2 domain" : `chỉ ${u.allowed_domains.map((d) => DOMAINS[d].label).join(", ")}`}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-3 rounded-[var(--radius-md)] p-1.5 text-left hover:bg-sidebar-hover"
      >
        <span className="grid size-9 place-items-center rounded-full bg-[#d7e6e8] text-xs font-bold text-sidebar">{user.initials}</span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold text-white">{user.name}</span>
          <span className="block truncate text-[11px] text-sidebar-muted">{user.role_label}</span>
        </span>
        <ChevronRight className="size-4 text-sidebar-muted" aria-hidden />
      </button>
    </div>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user } = useCurrentUser();
  const { data: conversations, isLoading, isError, refetch } = useConversations();
  const activeId = pathname.startsWith("/chat/") ? pathname.split("/")[2] : undefined;

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col bg-sidebar px-4 pt-6 pb-4">
      <div className="px-2">
        <Logo />
      </div>
      <button
        type="button"
        onClick={() => router.push("/")}
        className="mt-7 flex items-center gap-2 rounded-full bg-sidebar-hover px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-sidebar-active"
      >
        <Plus className="size-4" aria-hidden /> Cuộc trò chuyện mới
      </button>

      <nav className="mt-5 space-y-1" aria-label="Điều hướng chính">
        <NavItem href="/" icon={MessageSquare} label="Trò chuyện" active={pathname === "/" || pathname.startsWith("/chat")} />
        <NavItem href="/catalog" icon={LayoutGrid} label="Khám phá dữ liệu" active={pathname.startsWith("/catalog")} />
        <NavItem href="/history" icon={History} label="Lịch sử truy vấn" active={pathname.startsWith("/history")} />
        {user && user.owned_domains.length > 0 && (
          <NavItem href="/admin" icon={ShieldCheck} label="Quản trị domain" active={pathname.startsWith("/admin")} />
        )}
      </nav>

      <div className="mt-5 border-t border-sidebar-active pt-4" />
      <p className="px-3 pb-2 text-xs font-bold tracking-wider text-sidebar-fg">GẦN ĐÂY</p>
      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
        {isLoading || !user ? (
          <div className="space-y-2 px-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-4 animate-pulse rounded bg-sidebar-active" />
            ))}
          </div>
        ) : isError ? (
          <button onClick={() => refetch()} className="px-3 text-xs text-sidebar-muted underline">
            Không tải được lịch sử · Thử lại
          </button>
        ) : (
          <RecentList items={conversations ?? []} activeId={activeId} />
        )}
      </div>

      <div className="mt-3 space-y-3 border-t border-sidebar-active pt-3">
        <div className="px-1">
          <DataSourceStatus />
        </div>
        <UserSwitcher />
      </div>
    </aside>
  );
}
