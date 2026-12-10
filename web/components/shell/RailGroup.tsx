"use client";
import { MessageSquareText } from "lucide-react";
import { cn } from "@/lib/cn";
import { RailTooltip } from "./RailTooltip";

const FOCUS_IN = "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";

/**
 * Ô icon của một nhóm trạng thái khi sidebar thu gọn (Manager "Gần đây" + hàng đợi Analyst): icon + chấm màu nhóm,
 * tooltip "Tên · số". `current`: nhóm chứa ticket đang mở → nền thẻ, icon cam. Bấm → nơi gọi mở rộng sidebar + cuộn tới nhóm.
 */
export function RailGroup({ label, count, dot, current, onClick }: { label: string; count: number; dot: string; current: boolean; onClick(): void }) {
  return (
    <li>
      <RailTooltip
        enabled
        label={
          <>
            <span className={cn("size-2 rounded-full", dot)} />
            {label} · {count}
          </>
        }
      >
        <button
          type="button"
          onClick={onClick}
          aria-label={`${label}, ${count} ticket. Mở rộng sidebar`}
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
          <span className={cn("absolute top-2 right-2 size-1.5 rounded-full ring-2", dot, current ? "ring-sidebar-card" : "ring-sidebar")} aria-hidden />
        </button>
      </RailTooltip>
    </li>
  );
}

/** Cột icon nhóm khi thu gọn: các nhóm cách nhau vạch ngắn; bấm vùng trống của cột → `onExpand`. */
export function RailGroups({
  groups,
  onExpand,
}: {
  groups: { key: string; label: string; count: number; dot: string; current: boolean; onClick(): void }[];
  onExpand(): void;
}) {
  return (
    <section aria-label="Nhóm ticket" className="flex min-h-0 flex-1 flex-col pt-5">
      {/* Bấm vùng trống của cột → mở rộng (chuột; bàn phím dùng các nút). */}
      <div
        className="scrollbar-sidebar flex min-h-0 flex-1 cursor-pointer flex-col items-center gap-3 overflow-y-auto px-3 pb-5"
        onClick={(e) => e.target === e.currentTarget && onExpand()}
      >
        <ul className="flex flex-col items-center gap-1">
          {groups.map((g, i) => [
            i > 0 && (
              <li key={`${g.key}-sep`} className="flex justify-center py-1.5" aria-hidden>
                <span className="h-px w-4 bg-sidebar-line" />
              </li>
            ),
            <RailGroup key={g.key} label={g.label} count={g.count} dot={g.dot} current={g.current} onClick={g.onClick} />,
          ])}
        </ul>
      </div>
    </section>
  );
}
