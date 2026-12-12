"use client";
import { useRef, type KeyboardEvent } from "react";
import { setGatePart, type GatePart } from "@/lib/gate-part";
import type { PartTab } from "@/components/shell/PartTabs";
import { cn } from "@/lib/cn";

/**
 * Tab phần hiển thị dạng dọc (cột trái màn Gate 2 rộng): mỗi tab 1 hàng hết bề ngang, icon + nhãn; tab chọn nền nhạt + vạch trái
 * navy 3px. Cùng store gate-part với PartTabs ngang → đổi tab là đổi phần hiện bên phải. Phím ↑/↓ (vòng), Home / End; roving tabindex.
 */
export function VerticalPartTabs({
  ticketId,
  part,
  parts,
  label = "Phần hiển thị",
}: {
  ticketId: string;
  part: GatePart;
  parts: PartTab[];
  label?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = Math.max(0, parts.findIndex((t) => t.id === part));
  const onKeyDown = (e: KeyboardEvent) => {
    const last = parts.length - 1;
    const to =
      e.key === "ArrowDown" ? (current >= last ? 0 : current + 1)
      : e.key === "ArrowUp" ? (current <= 0 ? last : current - 1)
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : null;
    if (to === null) return;
    e.preventDefault();
    setGatePart(ticketId, parts[to].id);
    refs.current[to]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} aria-orientation="vertical" data-tour="part-tabs" onKeyDown={onKeyDown} className="flex flex-col gap-1">
      {parts.map(({ id, label: text, icon: Icon }, i) => {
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
              "relative flex h-10 w-full items-center gap-2.5 rounded-lg px-3.5 text-left text-type-ui font-semibold transition-colors duration-150",
              "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-accent/60",
              // Vạch trái 3px của tab đang chọn.
              "before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full",
              on
                ? "bg-[#E2EAF4] text-[#0B1220] before:bg-accent-strong dark:bg-[#1E4E8C]/45 dark:text-white dark:before:bg-white"
                : "text-[#1F2A3D] before:bg-transparent hover:bg-[#E2EAF4]/60 hover:text-[#0B1220] dark:text-[#A9C1DE] dark:hover:bg-white/6 dark:hover:text-white",
            )}
          >
            <Icon className="size-4 shrink-0" aria-hidden />
            {text}
          </button>
        );
      })}
    </div>
  );
}
