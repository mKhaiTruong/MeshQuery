"use client";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { cn } from "@/lib/cn";

/** Kích thước đã kéo của một màn Gate, theo tỉ lệ (tổng mỗi mảng = 100). Chưa kéo → không có khóa đó, dùng mặc định. */
export type GateLayout = { columns?: number[]; left?: number[]; right?: number[] };

const COUNT = { columns: 2, left: 3, right: 2 } as const;
const STEP = 16;
/** Kích thước tối thiểu (px): cột; bảng = tiêu đề + khoảng 2 dòng (khớp `min-h-20` của bảng). */
const MIN_COLUMN = 260;
const MIN_BOX = 80;

function readLayout(storageKey: string): GateLayout {
  const out: GateLayout = {};
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? "{}");
    for (const k of Object.keys(COUNT) as (keyof GateLayout)[]) {
      const v = saved?.[k];
      if (Array.isArray(v) && v.length === COUNT[k] && v.every((n) => Number.isFinite(n) && n > 0)) out[k] = v;
    }
  } catch {}
  return out;
}

export function useGateLayout(storageKey: string) {
  const [layout, setLayout] = useState<GateLayout>({});
  const latest = useRef(layout);

  // Đọc trước khi vẽ → không nháy từ kích thước mặc định sang kích thước đã lưu.
  useLayoutEffect(() => {
    latest.current = readLayout(storageKey);
    setLayout(latest.current);
  }, [storageKey]);

  const apply = useCallback((next: GateLayout, persist: boolean) => {
    latest.current = next;
    setLayout(next);
    if (persist) {
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {}
    }
  }, [storageKey]);

  /** Props của thanh kéo nằm sau phần tử thứ `index` trong nhóm `key`. */
  const handle = (key: keyof GateLayout, index: number) => ({
    // Tổng của 2 phần kề nhau giữ nguyên → phần còn lại không đổi.
    onResize(ratio: number, sizes: number[], persist: boolean) {
      const next = [...(latest.current[key] ?? toPercent(sizes))];
      const pair = next[index] + next[index + 1];
      next[index] = pair * ratio;
      next[index + 1] = pair - next[index];
      apply({ ...latest.current, [key]: next }, persist);
    },
    onReset: () => apply({ ...latest.current, [key]: undefined }, true),
  });

  return { layout, handle };
}

/** Bảng đang thu gọn (thấp hơn mức tối thiểu) → tính bằng trung bình các bảng đang mở. */
function toPercent(sizes: number[]) {
  const open = sizes.filter((s) => s >= MIN_BOX);
  const mean = open.reduce((a, b) => a + b, 0) / open.length;
  const filled = sizes.map((s) => (s >= MIN_BOX ? s : mean));
  const total = filled.reduce((a, b) => a + b, 0);
  return filled.map((s) => (s / total) * 100);
}

/**
 * Thanh kéo trong khe giữa 2 phần tử liền trước / liền sau nó. Kéo chuột, phím mũi tên đổi 16px (Home / End về min / max),
 * double-click về mặc định. Vạch chỉ hiện khi hover / focus / đang kéo.
 * `vertical`: giữa 2 cột (lưới 2 cột). Mặc định: giữa 2 bảng trong cột `tall`, ẩn khi một trong hai bảng thu gọn.
 */
export function SplitHandle({
  vertical,
  label,
  onResize,
  onReset,
}: {
  vertical?: boolean;
  label: string;
  onResize(ratio: number, sizes: number[], persist: boolean): void;
  onReset(): void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<{ start: number; last: number; from: ReturnType<typeof measure>; frame: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [now, setNow] = useState(50);

  // Trong lúc kéo: không bôi đen chữ, giữ con trỏ kéo trên cả trang.
  useEffect(() => {
    if (!dragging) return;
    const body = document.body.style;
    const prev = { userSelect: body.userSelect, cursor: body.cursor };
    body.userSelect = "none";
    body.cursor = vertical ? "col-resize" : "row-resize";
    return () => {
      body.userSelect = prev.userSelect;
      body.cursor = prev.cursor;
    };
  }, [dragging, vertical]);

  function measure() {
    const el = ref.current!;
    // clientWidth: không tính phần chừa cho thanh cuộn của cột, vốn nằm trong khe.
    const size = (x: Element | null) => (vertical ? (x as HTMLElement).clientWidth : (x as HTMLElement).offsetHeight);
    const sizes = [...el.parentElement!.children].filter((x) => x.getAttribute("role") !== "separator").map(size);
    const a = size(el.previousElementSibling);
    return { sizes, a, total: a + size(el.nextElementSibling) };
  }

  const resizeTo = (px: number, { sizes, total }: ReturnType<typeof measure>, persist: boolean) => {
    const min = Math.min(vertical ? MIN_COLUMN : MIN_BOX, total / 2);
    const ratio = Math.min(total - min, Math.max(min, px)) / total;
    setNow(Math.round(ratio * 100));
    onResize(ratio, sizes, persist);
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault(); // không bắt đầu bôi đen chữ
    (e.target as Element).setPointerCapture(e.pointerId); // vùng bắt chuột; thẻ ngoài có pointer-events: none
    const start = vertical ? e.clientX : e.clientY;
    drag.current = { start, last: start, from: measure(), frame: 0 };
    setDragging(true);
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    d.last = vertical ? e.clientX : e.clientY;
    cancelAnimationFrame(d.frame);
    d.frame = requestAnimationFrame(() => resizeTo(d.from.a + d.last - d.start, d.from, false));
  };

  const endDrag = () => {
    const d = drag.current;
    if (!d) return;
    cancelAnimationFrame(d.frame);
    drag.current = null;
    setDragging(false);
    if (d.last !== d.start) resizeTo(d.from.a + d.last - d.start, d.from, true); // bấm mà không kéo → không lưu
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const m = measure();
    const next =
      e.key === (vertical ? "ArrowLeft" : "ArrowUp")
        ? m.a - STEP
        : e.key === (vertical ? "ArrowRight" : "ArrowDown")
          ? m.a + STEP
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? m.total
              : null;
    if (next === null) return;
    e.preventDefault();
    resizeTo(next, m, true);
  };

  return (
    <div
      ref={ref}
      role="separator"
      aria-orientation={vertical ? "vertical" : "horizontal"}
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={now}
      tabIndex={0}
      onFocus={() => {
        const m = measure();
        setNow(Math.round((m.a / m.total) * 100));
      }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onDoubleClick={onReset}
      onKeyDown={onKeyDown}
      className={cn(
        "group pointer-events-none relative z-20 hidden outline-none",
        vertical
          ? // Phủ đúng khe giữa 2 cột (--column-gap của GateFrame).
            "w-(--column-gap) [container-type:size] @min-[900px]:col-start-2 @min-[900px]:row-start-1 @min-[900px]:-ml-(--column-gap) @min-[900px]:block"
          : // Lề âm → nằm đúng trong khe 16px, không làm khe rộng thêm. Chỉ hiện khi cả 2 bảng kề đang mở.
            "-my-4 h-4 tall:[:has(h2>button[aria-expanded=true])+&:has(+*_h2>button[aria-expanded=true])]:block",
      )}
    >
      {/* Vùng bắt chuột. Cột thấp có thanh cuộn nằm trong khe → vùng bắt của thanh dọc né sang phải thanh cuộn. */}
      <span
        title="Kéo để đổi kích thước · double-click về mặc định"
        className={cn(
          "pointer-events-auto absolute touch-none",
          vertical ? "inset-y-0 right-0 left-1.5 cursor-col-resize tall:left-0" : "inset-0 cursor-row-resize",
        )}
      />
      <span
        aria-hidden
        className={cn(
          "absolute rounded-full bg-brand-600 transition-opacity motion-reduce:transition-none",
          vertical ? "inset-y-0 left-[calc(50%-1px)] w-0.5" : "inset-x-0 top-[7px] h-0.5",
          dragging ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100",
        )}
      />
    </div>
  );
}
