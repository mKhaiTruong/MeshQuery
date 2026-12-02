"use client";
import { usePathname } from "next/navigation";
import { useDemoUser } from "@/hooks/useDemoUser";
import { initials } from "./Sidebar";

/** Header trắng: breadcrumb "Workspace / <màn>" + avatar (theo ảnh Figma 01-home-chat.png). */
export function TopBar() {
  const { user } = useDemoUser();
  const path = usePathname();
  const title = path.startsWith("/tickets/")
    ? "Kết quả"
    : path.startsWith("/tickets")
      ? "Ticket của tôi"
      : path.startsWith("/queue")
        ? "Hàng đợi duyệt"
        : "Chọn user";
  return (
    <header className="flex h-16 shrink-0 items-center gap-4 border-b border-divider bg-surface px-8">
      <nav aria-label="Breadcrumb" className="flex items-center gap-3 text-sm">
        <span className="text-fg-muted">Workspace</span>
        <span className="text-fg-muted">/</span>
        <span aria-current="page" className="font-semibold text-fg">
          {title}
        </span>
      </nav>
      <div className="flex-1" />
      {user && (
        <span title={user.label} className="inline-flex size-9 items-center justify-center rounded-full bg-divider text-xs font-semibold text-fg">
          {initials(user.id)}
        </span>
      )}
    </header>
  );
}
