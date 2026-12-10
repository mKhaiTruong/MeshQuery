"use client";
import { useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Tooltip bên phải mục sidebar khi thu gọn (chỉ còn icon). Portal + fixed → không bị sidebar cắt.
 * `enabled` = false thì chỉ render con, không hiện gì. Tooltip chỉ để nhìn (aria-hidden): mục bên trong tự có nhãn.
 */
export function RailTooltip({ label, enabled, children }: { label: ReactNode; enabled: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);

  const show = () => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos({ top: r.top + r.height / 2, left: r.right + 12 });
  };
  const hide = () => setPos(null);

  return (
    <div
      ref={ref}
      className="flex flex-col"
      onPointerEnter={enabled ? show : undefined}
      onPointerLeave={hide}
      onFocus={enabled ? show : undefined}
      onBlur={hide}
      onClick={hide}
    >
      {children}
      {enabled &&
        pos &&
        createPortal(
          <span
            aria-hidden
            style={{ top: pos.top, left: pos.left }}
            className="animate-fade-in pointer-events-none fixed z-50 flex -translate-y-1/2 items-center gap-1.5 rounded-md bg-inverse px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-inverse-fg shadow-[0_8px_24px_-8px_rgb(24_24_27/0.35)]"
          >
            {label}
          </span>,
          document.body,
        )}
    </div>
  );
}
