import { flushSync } from "react-dom";

/**
 * Sóng biển dùng chung cho /manager: khung hình `clip-path: polygon(...)` có mép hình sin, tiến theo 1 hướng.
 * - Invert Color (`waveSwap`): View Transitions chụp màn cũ / mới, màu mới tràn từ góc TRÁI DƯỚI lên PHẢI TRÊN.
 * - Lớp lụa (`silk.tsx`): nội dung mới lộ ra từ trên xuống trong chat-div, kèm 1 dải lụa mỏng bám mép sóng.
 * CSS đi kèm Invert: `html.mq-wave::view-transition-*` trong globals.css (tắt crossfade mặc định).
 */

export interface WaveOptions {
  w: number;
  h: number;
  origin: [number, number]; // điểm sóng xuất phát (px trong khung)
  dir: [number, number]; // hướng sóng tiến (vector đơn vị)
  reach: number; // quãng sóng phải đi để phủ hết khung
  band?: number; // > 0: chỉ lấy 1 dải dày `band` px ngay sau mép (lớp lụa) thay vì cả vùng đã qua
  span?: number; // tổng quãng mép đi; nhiều lớp chạy cùng nhau phải dùng CÙNG span để khớp nhịp
  trail?: number; // độ lệch pha mép sau của dải → dải dày mỏng như lụa bay
  amp?: number;
  wavelength?: number;
  frames?: number;
  points?: number;
}

const ease = (x: number) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2);

/** Các khung hình clip-path (cùng số điểm → trình duyệt nội suy mượt giữa các khung). */
export function waveFrames(o: WaveOptions): string[] {
  const { w, h, origin, dir, reach, band = 0, trail = 0, frames = 16, points = 120 } = o;
  const amp = o.amp ?? Math.max(16, Math.min(w, h) * 0.028);
  const wavelength = o.wavelength ?? Math.max(240, (w + h) / 5);
  const [ux, uy] = dir;
  const [vx, vy] = [-uy, ux]; // dọc theo mép sóng
  const half = w + h; // nửa chiều dài mép (đủ phủ cả khung)
  const at = (s: number, t: number) => `${(origin[0] + s * ux + t * vx).toFixed(1)}px ${(origin[1] + s * uy + t * vy).toFixed(1)}px`;
  const edge = (front: number, phase: number) =>
    Array.from({ length: points + 1 }, (_, i) => {
      const t = -half + (2 * half * i) / points;
      return at(front + amp * Math.sin((2 * Math.PI * t) / wavelength + phase), t);
    });

  return Array.from({ length: frames + 1 }, (_, f) => {
    const p = f / frames;
    // đầu: mép chưa chạm khung; cuối: cả mép (và dải lụa phía sau) đã đi qua hết khung
    const front = -2 * amp + ease(p) * (o.span ?? reach + band + 4 * amp);
    const phase = p * Math.PI * 3; // sóng cuộn khi tiến
    const lead = edge(front, phase);
    const tail = band > 0 ? edge(front - band, phase + trail).reverse() : [at(-reach - band - 4 * amp, half), at(-reach - band - 4 * amp, -half)];
    return `polygon(${[...lead, ...tail].join(", ")})`;
  });
}

const CLASS = "mq-wave";
const INVERT_MS = 1300;

/** Đổi bảng màu: đổi state trong 1 View Transition, ảnh mới lộ ra theo sóng từ góc trái dưới. Không hỗ trợ / giảm chuyển động → đổi ngay. */
export function waveSwap(update: () => void, reduced: boolean) {
  if (reduced || typeof document.startViewTransition !== "function") {
    update();
    return;
  }
  const root = document.documentElement;
  root.classList.add(CLASS);
  const t = document.startViewTransition(() => flushSync(update));
  const w = window.innerWidth;
  const h = window.innerHeight;
  const k = Math.SQRT1_2;
  t.ready
    .then(() => {
      root.animate(
        { clipPath: waveFrames({ w, h, origin: [0, h], dir: [k, -k], reach: (w + h) * k }) },
        { duration: INVERT_MS, easing: "linear", pseudoElement: "::view-transition-new(root)" },
      );
    })
    .catch(() => undefined);
  t.finished.finally(() => root.classList.remove(CLASS));
}
