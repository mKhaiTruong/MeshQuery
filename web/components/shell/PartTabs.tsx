"use client";
import { useRef, type KeyboardEvent } from "react";
import { BarChart3, CalendarDays, Database, FileText, LayoutGrid, Table2, TableProperties, type LucideIcon } from "lucide-react";
import { setGatePart, type GatePart } from "@/lib/gate-part";
import { cn } from "@/lib/cn";

export type PartTab = { id: GatePart; label: string; icon: LucideIcon };
/**
 * Dấu báo cam ở góc trên phải chữ tab (vd biến thể cần duyệt). `icon` → icon cam trơn (không nền, nhấp nháy nhẹ);
 * không có icon: `count` → badge số, không có → chấm 8px. `label` nối vào aria-label của tab.
 */
export type TabBadge = { count?: number; label: string; title?: string; icon?: LucideIcon };

const ALL: PartTab = { id: "all", label: "Toàn bộ", icon: LayoutGrid };
const DASHBOARD: PartTab = { id: "dashboard", label: "Dashboard", icon: BarChart3 };
/** Màn kết quả (Manager + Analyst "Đã gửi"). */
export const REPORT_TABS: PartTab[] = [DASHBOARD, { id: "tables", label: "Bảng chi tiết", icon: Table2 }, ALL];
/** Gate 1 (cả ticket lỗi). */
export const GATE1_TABS: PartTab[] = [{ id: "plan", label: "Kế hoạch", icon: CalendarDays }, { id: "queries", label: "Truy vấn", icon: Database }, ALL];
/** Gate 2. */
export const GATE2_TABS: PartTab[] = [{ id: "report", label: "Kết quả truy vấn", icon: FileText }, { id: "evidence", label: "Nhận định", icon: TableProperties }, DASHBOARD];


/**
 * Thanh tab dạng segmented (thay link con dưới ticket ở sidebar trước đây): màn kết quả (Dashboard · Bảng chi tiết · Toàn bộ),
 * Gate 1 (Kế hoạch · Truy vấn · Toàn bộ), Gate 2 (Kết quả truy vấn · Nhận định · Dashboard).
 * Cùng store gate-part → đổi tab là đổi phần hiện bên dưới. Phím ←/→ chuyển tab (roving tabindex).
 * `badges` (tuỳ chọn): dấu báo theo id tab; không truyền thì không đổi gì.
 */
export function PartTabs({
  ticketId,
  part,
  parts,
  label = "Phần hiển thị",
  badges,
}: {
  ticketId: string;
  part: GatePart;
  parts: PartTab[];
  label?: string;
  badges?: Partial<Record<GatePart, TabBadge>>;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = Math.max(0, parts.findIndex((t) => t.id === part));
  const onKeyDown = (e: KeyboardEvent) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    const to = e.key === "Home" ? 0 : e.key === "End" ? parts.length - 1 : (current + step + parts.length) % parts.length;
    if (!step && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    setGatePart(ticketId, parts[to].id);
    refs.current[to]?.focus();
  };
  return (
    <div
      role="tablist"
      data-tour="part-tabs"
      aria-label={label}
      onKeyDown={onKeyDown}
      className="inline-flex max-w-full self-start overflow-x-auto rounded-full border border-[#D6E2F0] bg-[#F1F6FC] p-1 dark:border-[#2B5A93]/50 dark:bg-[#0F2A4F]"
    >
      {parts.map(({ id, label, icon: Icon }, i) => {
        const on = i === current;
        const badge = badges?.[id];
        return (
          <button
            key={id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            onClick={() => setGatePart(ticketId, id)}
            aria-label={badge ? `${label}, ${badge.label}` : undefined}
            title={badge?.title}
            className={cn(
              "inline-flex h-[34px] shrink-0 items-center gap-2 rounded-full px-4 text-type-ui font-bold whitespace-nowrap transition-colors duration-150 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-accent/60",
              on
                ? "bg-[#D5E1EF] text-[#0B1220] dark:bg-[#1E4E8C]/60 dark:text-white"
                : "text-[#1F2A3D] hover:bg-[#E2EAF4]/60 hover:text-[#0B1220] dark:text-[#A9C1DE] dark:hover:bg-white/6 dark:hover:text-white",
            )}
          >
            <Icon className="size-4 shrink-0" aria-hidden />
            {badge ? (
              <span className="relative">
                {label}
                <Badge badge={badge} on={on} />
              </span>
            ) : (
              label
            )}
          </button>
        );
      })}
    </div>
  );
}

/**
 * Cam cảnh báo (STATUS_COLORS.clarify). Có icon: icon 13px tô nhạt + lớp tròn ping phía sau. Không icon: badge số / chấm, viền 2px cùng màu nền tab,
 * 1 lớp ping mờ. Hiệu ứng tắt khi giảm chuyển động.
 */
function Badge({ badge, on }: { badge: TabBadge; on: boolean }) {
  if (badge.icon) {
    const Icon = badge.icon;
    // Lớp tròn cùng tâm phía sau icon toả ra (animate-ping) như badge chấm; bỏ pulse của icon cho đỡ rối.
    return (
      <span className="pointer-events-none absolute -top-1.5 -right-3.5 flex size-[13px]" aria-hidden>
        <span className="absolute inset-0 animate-[ping_2.2s_cubic-bezier(0,0,0.2,1)_infinite] rounded-full bg-[#FF9F0A] opacity-50 motion-reduce:hidden" />
        <Icon className="relative size-[13px] fill-current/30 text-[#FF9F0A]" />
      </span>
    );
  }
  const ring = on ? "ring-[#E2EAF4] dark:ring-[#1A3F70]" : "ring-[#F1F6FC] dark:ring-[#0F2A4F]";
  const count = badge.count;
  return (
    <span className={cn("pointer-events-none absolute flex", count ? "-top-2 -right-4" : "-top-0.5 -right-2.5")} aria-hidden>
      <span className="absolute inset-0 animate-ping rounded-full bg-[#FF9F0A] opacity-50 motion-reduce:hidden" />
      {count ? (
        <span className={cn("relative flex h-4 min-w-4 items-center justify-center rounded-full bg-[#FF9F0A] px-1 text-[10px] leading-none font-semibold text-[#0B1220] tabular-nums ring-2", ring)}>
          {count > 99 ? "99+" : count}
        </span>
      ) : (
        <span className={cn("relative size-2 rounded-full bg-[#FF9F0A] ring-2", ring)} />
      )}
    </span>
  );
}
