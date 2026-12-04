"use client";
import { useEffect, useRef } from "react";

/**
 * Gắn ref vào khối nằm sát đáy màn (thanh hành động Gate, ô hỏi /ask): ghi chiều cao thật vào `--gate-bar-h`
 * (đổi khi chữ xuống dòng) để nút nổi DevPanel nằm phía trên, không che nút nào.
 */
export function useBottomBarHeight<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const root = document.documentElement.style;
    const ro = new ResizeObserver(() => root.setProperty("--gate-bar-h", `${el.offsetHeight}px`));
    ro.observe(el);
    return () => {
      ro.disconnect();
      root.removeProperty("--gate-bar-h");
    };
  }, []);
  return ref;
}
