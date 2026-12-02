"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { RefreshCw } from "lucide-react";
import { useTickets } from "@/hooks/tickets";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useForbidden } from "@/lib/forbidden";
import { QUEUE_FILTER_STATUS, sortQueue, type QueueFilter } from "@/lib/ticket-selectors";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Banner, Button, Skeleton } from "@/components/ui";
import { TicketStatusBadge } from "@/components/shell/TicketStatusBadge";

const FILTERS: { id: QueueFilter; label: string }[] = [
  { id: "gate1", label: "Gate 1" },
  { id: "gate2", label: "Gate 2" },
  { id: "failed", label: "Lỗi" },
  { id: "all", label: "Tất cả" },
];
const LS = "queue_filter";

export function QueuePanel() {
  const q = useTickets();
  const { user } = useDemoUser();
  const forbidden = useForbidden(user?.id);
  const path = usePathname();
  const activeId = path.split("/")[2];
  // Mặc định "Cần xử lý" = Gate 1 + Gate 2 + Lỗi
  const [filters, setFilters] = useState<Set<QueueFilter>>(new Set(["gate1", "gate2", "failed"]));

  useEffect(() => {
    try {
      const v = localStorage.getItem(LS);
      if (v) setFilters(new Set(JSON.parse(v)));
    } catch {}
  }, []);

  const toggle = (f: QueueFilter) => {
    const next = f === "all" ? new Set<QueueFilter>(["all"]) : new Set([...filters].filter((x) => x !== "all"));
    if (f !== "all") {
      if (next.has(f)) next.delete(f);
      else next.add(f);
    }
    if (next.size === 0) next.add("all");
    setFilters(next);
    try {
      localStorage.setItem(LS, JSON.stringify([...next]));
    } catch {}
  };

  const statuses = filters.has("all") ? null : new Set([...filters].map((f) => QUEUE_FILTER_STATUS[f as Exclude<QueueFilter, "all">]));
  const items = sortQueue(q.data ?? []).filter((v) => !statuses || statuses.has(v.ticket.status));

  return (
    <aside className="flex w-80 shrink-0 flex-col border-r border-border bg-surface">
      <div className="space-y-2 border-b border-divider px-4 py-3">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold">Hàng đợi</h2>
          <span className="text-xs text-fg-muted">{items.length} ticket</span>
          <div className="flex-1" />
          <Button size="sm" variant="ghost" aria-label="Làm mới hàng đợi" onClick={() => q.refetch()} loading={q.isFetching && !q.isLoading}>
            <RefreshCw className="size-3.5" aria-hidden />
          </Button>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Lọc hàng đợi">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              aria-pressed={filters.has(f.id)}
              onClick={() => toggle(f.id)}
              className={cn(
                "rounded-full border px-2.5 py-0.5 text-xs",
                filters.has(f.id) ? "border-primary bg-primary text-primary-fg" : "border-border text-fg-subtle hover:bg-canvas",
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>
      <div className="scrollbar-thin flex-1 overflow-y-auto">
        {q.isLoading ? (
          <div className="space-y-2 p-3">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        ) : q.isError ? (
          <div className="p-3">
            <Banner tone="danger" title="Không tải được hàng đợi" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
          </div>
        ) : items.length === 0 ? (
          <p className="px-4 py-10 text-center text-sm text-fg-muted">Không còn ticket nào cần xử lý 🎉</p>
        ) : (
          <ul>
            {items.map((v) => {
              const t = v.ticket;
              const active = t.ticket_id === activeId;
              return (
                <li key={t.ticket_id}>
                  <Link
                    href={`/queue/${t.ticket_id}`}
                    className={cn(
                      // Vòng focus vẽ vào trong (-offset) vì danh sách nằm trong vùng cuộn, vẽ ra ngoài sẽ bị cắt.
                      "block border-b border-l-[3px] border-b-divider px-4 py-3 hover:bg-canvas focus-visible:bg-canvas focus-visible:-outline-offset-2",
                      active ? "border-l-brand-400 bg-canvas" : "border-l-transparent",
                    )}
                  >
                    <p className="line-clamp-2 text-sm font-medium">{t.question}</p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <TicketStatusBadge status={t.status} role="analyst" priority={t.priority} locked={forbidden.includes(t.ticket_id)} />
                      <span className="text-xs text-fg-muted">
                        {t.created_by} · {formatDateTime(t.created_at)}
                      </span>
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </aside>
  );
}
