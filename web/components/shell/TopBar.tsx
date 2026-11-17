"use client";
import { HelpCircle, Search } from "lucide-react";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { Tooltip } from "@/components/common/ui";
import { useTopBarTitle } from "./title";

export function TopBar() {
  const { user } = useCurrentUser();
  const title = useTopBarTitle();
  return (
    <header className="flex h-16 shrink-0 items-center justify-between border-b border-divider bg-surface px-8">
      <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-3 text-sm">
        <span className="text-fg-muted">Workspace</span>
        <span className="text-fg-muted">/</span>
        <span className="truncate font-semibold text-fg">{title}</span>
      </nav>
      <div className="flex items-center gap-3">
        <Tooltip content="Tìm kiếm nhanh — sắp ra mắt sau MVP" side="bottom">
          <button
            type="button"
            disabled
            className="flex h-9 w-48 items-center gap-2 rounded-[var(--radius-md)] border border-border px-3 text-sm text-fg-muted"
          >
            <Search className="size-4" aria-hidden />
            <span className="flex-1 text-left">Tìm kiếm</span>
            <kbd className="rounded border border-border px-1.5 text-[10px]">⌘ K</kbd>
          </button>
        </Tooltip>
        <Tooltip content="Trợ giúp — sắp ra mắt" side="bottom">
          <button type="button" disabled aria-label="Trợ giúp" className="grid size-9 place-items-center rounded-full border border-border text-fg-subtle">
            <HelpCircle className="size-4" />
          </button>
        </Tooltip>
        <span className="grid size-9 place-items-center rounded-full bg-[#d7e6e8] text-xs font-bold text-[#293c59]" aria-label={user?.name}>
          {user?.initials ?? ""}
        </span>
      </div>
    </header>
  );
}
