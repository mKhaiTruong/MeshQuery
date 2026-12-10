"use client";
import { useRef, type KeyboardEvent } from "react";
import { BarChart3, CalendarDays, Database, FileText, LayoutGrid, Table2, TableProperties, type LucideIcon } from "lucide-react";
import { setGatePart, type GatePart } from "@/lib/gate-part";
import { cn } from "@/lib/cn";

export type PartTab = { id: GatePart; label: string; icon: LucideIcon };

const ALL: PartTab = { id: "all", label: "Toàn bộ", icon: LayoutGrid };
const DASHBOARD: PartTab = { id: "dashboard", label: "Dashboard", icon: BarChart3 };
/** Màn kết quả (Manager + Analyst "Đã gửi"). */
export const REPORT_TABS: PartTab[] = [DASHBOARD, { id: "tables", label: "Bảng chi tiết", icon: Table2 }, ALL];
/** Gate 1 (cả ticket lỗi). */
export const GATE1_TABS: PartTab[] = [{ id: "plan", label: "Kế hoạch", icon: CalendarDays }, { id: "queries", label: "Truy vấn", icon: Database }, ALL];
/** Gate 2. */
export const GATE2_TABS: PartTab[] = [{ id: "report", label: "Báo cáo", icon: FileText }, { id: "evidence", label: "Đối chiếu", icon: TableProperties }, DASHBOARD, ALL];


/**
 * Thanh tab dạng segmented (thay link con dưới ticket ở sidebar trước đây): màn kết quả (Dashboard · Bảng chi tiết · Toàn bộ),
 * Gate 1 (Kế hoạch · Truy vấn · Toàn bộ), Gate 2 (Báo cáo · Đối chiếu · Dashboard · Toàn bộ).
 * Cùng store gate-part → đổi tab là đổi phần hiện bên dưới. Phím ←/→ chuyển tab (roving tabindex).
 */
export function PartTabs({ ticketId, part, parts, label = "Phần hiển thị" }: { ticketId: string; part: GatePart; parts: PartTab[]; label?: string }) {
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
            className={cn(
              "inline-flex h-[34px] shrink-0 items-center gap-2 rounded-full px-4 text-sm whitespace-nowrap transition-colors duration-150 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-accent/60",
              on
                ? "bg-[#E2EAF4] font-semibold text-[#0B1220] dark:bg-[#1E4E8C]/60 dark:text-white"
                : "font-medium text-[#52617A] hover:bg-[#E2EAF4]/60 hover:text-[#0B1220] dark:text-[#A9C1DE] dark:hover:bg-white/6 dark:hover:text-white",
            )}
          >
            <Icon className="size-4 shrink-0" aria-hidden />
            {label}
          </button>
        );
      })}
    </div>
  );
}
