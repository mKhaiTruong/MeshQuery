"use client";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { cn } from "@/lib/cn";

export const SIDEBAR_MIN = 220;
export const SIDEBAR_MAX = 360;
export const SIDEBAR_DEFAULT = 260;
/** Độ rộng khi thu gọn: chỉ còn cột icon. */
export const SIDEBAR_COLLAPSED = 64;
const COLLAPSED_KEY = "sidebar_collapsed";
const KEY = "sidebar_width_v5"; // đổi số khi đổi mặc định, để bỏ độ rộng cũ đã lưu
const STEP = 16;

const clamp = (w: number) => Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, Math.round(w)));

/** Độ rộng sidebar (chung cho mọi vai), lưu localStorage. Lúc SSR / chưa lưu gì dùng mặc định 260px. */
export function useSidebarWidth() {
  const [width, setWidth] = useState(SIDEBAR_DEFAULT);

  // Đọc trước khi vẽ → vừa đăng nhập đã đúng độ rộng.
  useLayoutEffect(() => {
    try {
      const saved = Number(localStorage.getItem(KEY));
      if (saved) setWidth(clamp(saved));
    } catch {}
  }, []);

  /** Đổi độ rộng; `persist` = ghi localStorage (khi thả chuột / phím / double-click, không ghi mỗi lần kéo). */
  const resize = useCallback((w: number, persist = true) => {
    const next = clamp(w);
    setWidth(next);
    if (persist) {
      try {
        localStorage.setItem(KEY, String(next));
      } catch {}
    }
  }, []);

  return { width, resize };
}

/**
 * Sidebar thu gọn (chỉ còn icon) hay không, lưu localStorage. Không đụng độ rộng đã lưu → mở lại về đúng độ rộng trước đó.
 */
export function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState(false);

  // Đọc trước khi vẽ → tải lại trang không nháy sidebar rộng rồi mới thu.
  useLayoutEffect(() => {
    try {
      setCollapsed(localStorage.getItem(COLLAPSED_KEY) === "1");
    } catch {}
  }, []);

  const toggle = useCallback(() => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      } catch {}
      return !c;
    });
  }, []);

  /** Mở rộng (bấm một mục trên cột icon): lưu luôn trạng thái. Đang mở rộng thì không làm gì. */
  const expand = useCallback(() => {
    setCollapsed(false);
    try {
      localStorage.setItem(COLLAPSED_KEY, "0");
    } catch {}
  }, []);

  return { collapsed, toggle, expand };
}

/**
 * Thanh kéo mảnh ở mép phải sidebar: kéo chuột, double-click về mặc định, phím ←/→ đổi 16px
 * (Home / End về min / max). Vạch sidebar-line mảnh 1px luôn hiện (viền phải của sidebar); hover / focus / đang kéo → dày 4px.
 */
export function SidebarResizer({ width, resize }: { width: number; resize(w: number, persist?: boolean): void }) {
  const drag = useRef<{ startX: number; startW: number; frame: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  // Trong lúc kéo: không bôi đen chữ, con trỏ col-resize trên cả trang (chuột có thể ra khỏi thanh kéo).
  useEffect(() => {
    if (!dragging) return;
    const body = document.body.style;
    const prev = { userSelect: body.userSelect, cursor: body.cursor };
    body.userSelect = "none";
    body.cursor = "col-resize";
    return () => {
      body.userSelect = prev.userSelect;
      body.cursor = prev.cursor;
    };
  }, [dragging]);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault(); // không bắt đầu bôi đen chữ
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { startX: e.clientX, startW: width, frame: 0 };
    setDragging(true);
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const x = e.clientX;
    // Gộp theo khung hình → mượt, không render thừa giữa 2 frame.
    cancelAnimationFrame(d.frame);
    d.frame = requestAnimationFrame(() => resize(d.startW + x - d.startX, false));
  };

  const endDrag = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    cancelAnimationFrame(d.frame);
    drag.current = null;
    setDragging(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    resize(d.startW + e.clientX - d.startX); // ghi localStorage
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const next =
      e.key === "ArrowLeft" ? width - STEP : e.key === "ArrowRight" ? width + STEP : e.key === "Home" ? SIDEBAR_MIN : e.key === "End" ? SIDEBAR_MAX : null;
    if (next === null) return;
    e.preventDefault();
    resize(next);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Đổi độ rộng sidebar"
      aria-valuemin={SIDEBAR_MIN}
      aria-valuemax={SIDEBAR_MAX}
      aria-valuenow={width}
      tabIndex={0}
      title="Kéo để đổi độ rộng · double-click về mặc định"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onDoubleClick={() => resize(SIDEBAR_DEFAULT)}
      onKeyDown={onKeyDown}
      // Vùng bắt chuột rộng 8px nằm đè mép phải; vạch hiển thị chỉ 1px. Vòng focus = vạch dày lên (outline-none).
      className="group absolute inset-y-0 -right-1 z-20 w-2 cursor-col-resize touch-none outline-none"
    >
      <span
        aria-hidden
        className={cn(
          // Vẽ bằng border (như các kẻ ngang) → dày đúng bằng nhau ở mọi mức phóng màn hình. 
          "absolute inset-y-0 right-1/2 border-r transition-[border-width] motion-reduce:transition-none",
          dragging ? "border-r-4 border-sidebar-accent" : "border-sidebar-line group-hover:border-r-4 group-hover:border-sidebar-accent group-focus-visible:border-r-4 group-focus-visible:border-sidebar-accent",
        )}
      />
    </div>
  );
}
