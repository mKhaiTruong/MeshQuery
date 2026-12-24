"use client";
/**
 * Mặt bàn sống của Analyst (scene-gl.js). Bàn đáp lại tay người chơi: thẻ rơi xuống hoặc được chấm thì 1 vòng sáng / sóng lan ra
 * (`pulse`), mỗi ✓ thêm 1 đoạn mạch vàng chảy (`light`). Màu, nhịp đều ở biến CSS.
 */
import { useEffect, useLayoutEffect, useRef } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import "./scene-gl.js";
import m from "./scene.module.css";

interface TableScene {
  pulse(x: number, y: number, power?: number): void;
  light(part: number): void;
  clear(): void;
  sync(swap?: boolean): void;
  stop(): void;
}
declare global {
  var mqScene: (canvas: HTMLCanvasElement, options?: { still?: boolean }) => TableScene | null;
}

/** Trên trang chỉ có 1 bàn. null = chưa dựng xong hoặc máy không có WebGL → mọi lời gọi thành không làm gì. */
let live: TableScene | null = null;
export const scene = {
  pulse: (x: number, y: number, power?: number) => live?.pulse(x, y, power),
  light: (part: number) => live?.light(part),
  clear: () => live?.clear(),
};

export function Scene({ light }: { light: boolean }) {
  const reduced = useReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null);
  const own = useRef<TableScene | null>(null);
  useEffect(() => {
    const s = (own.current = live = mqScene(canvas.current!, { still: reduced }));
    return () => {
      s?.stop();
      if (live === s) live = null;
      own.current = null;
    };
  }, [reduced]);
  // Trước khi trình duyệt vẽ: làn sóng đổi theme chụp màn mới ngay sau đây, cảnh phải đổi cùng lúc với màu.
  useLayoutEffect(() => own.current?.sync(true), [light]);

  // Đổi canvas khi `reduced` đổi: mỗi canvas chỉ gắn 1 cảnh.
  return <canvas key={String(reduced)} ref={canvas} className={m.canvas} aria-hidden />;
}
