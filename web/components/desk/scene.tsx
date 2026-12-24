"use client";
/**
 * Cảnh của bàn Analyst: mặt bàn sống (scene-gl.js) + hình quanh bàn (scene.module.css). Bàn đáp lại tay người chơi: thẻ rơi xuống
 * hoặc được ✓ thì than hồng / sóng nước lan ra (`pulse`), thẻ ✗ thì gỗ quanh nó cháy sém (`scorch`), mỗi ✓ thêm 1 đoạn vòng ấn bắt
 * lửa (`light`). Màu, nhiệt, nhịp đều ở biến CSS.
 */
import { useEffect, useLayoutEffect, useRef } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import "./scene-gl.js";
import m from "./scene.module.css";

interface TableScene {
  pulse(x: number, y: number, power?: number): void;
  scorch(key: string, on: boolean, x?: number, y?: number): void;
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
  scorch: (key: string, on: boolean, x?: number, y?: number) => live?.scorch(key, on, x, y),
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

  return (
    <>
      {/* Đổi canvas khi `reduced` đổi: mỗi canvas chỉ gắn 1 cảnh. */}
      <canvas key={String(reduced)} ref={canvas} className={m.canvas} aria-hidden />
      {/* Chỗ đứng, cỡ, nhịp của từng hình: `:nth-child` trong scene.module.css (lab dùng chung). */}
      <div className={m.floor} aria-hidden>
        <i />
        <i />
        <i />
        <i data-of="flower" />
        <i data-of="flower" />
      </div>
      <div className={m.fringe} aria-hidden>
        <i />
        <i />
        <i />
        <i />
        <i />
      </div>
      <div className={m.bough} aria-hidden>
        <div>
          <i />
          <i data-of="spike" />
          <i data-of="leaf" />
          <i data-of="bloom" />
        </div>
      </div>
    </>
  );
}
