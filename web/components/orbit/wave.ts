import { flushSync } from "react-dom";

/**
 * Đổi bảng màu bằng một làn sóng biển: màu mới tràn từ góc TRÁI DƯỚI (chỗ nút Invert Color) lên góc PHẢI TRÊN.
 * Cách làm: View Transitions API chụp màn cũ / mới, rồi cắt ảnh mới bằng `clip-path: polygon(...)` có mép là hình sin
 * (mép sóng vuông góc với đường chéo, vừa tiến vừa "cuộn" nhờ lệch pha). Không hỗ trợ / giảm chuyển động → đổi ngay.
 * CSS đi kèm: `html.mq-wave::view-transition-*` trong globals.css (tắt crossfade mặc định).
 */
const CLASS = "mq-wave";
const DURATION_MS = 1300;

export function waveSwap(update: () => void, reduced: boolean) {
  if (reduced || typeof document.startViewTransition !== "function") {
    update();
    return;
  }
  const root = document.documentElement;
  root.classList.add(CLASS);
  const t = document.startViewTransition(() => flushSync(update));
  t.ready
    .then(() =>
      root.animate(
        { clipPath: waveFrames(window.innerWidth, window.innerHeight) },
        { duration: DURATION_MS, easing: "linear", pseudoElement: "::view-transition-new(root)" },
      ),
    )
    .catch(() => undefined);
  t.finished.finally(() => root.classList.remove(CLASS));
}

/** Các khung hình clip-path (cùng số điểm → trình duyệt nội suy mượt giữa các khung). */
function waveFrames(w: number, h: number, frames = 16, points = 64): string[] {
  const amp = Math.max(16, Math.min(w, h) * 0.028); // biên độ sóng
  const wavelength = Math.max(240, (w + h) / 5);
  const reach = (w + h) / Math.SQRT2; // khoảng cách góc trái dưới → góc phải trên, đo theo đường chéo
  const half = reach; // nửa chiều dài mép sóng (đủ phủ cả màn)
  const k = Math.SQRT1_2;
  // u: hướng sóng tiến (phải + lên), v: dọc theo mép sóng. Gốc toạ độ: góc trái dưới (0, h).
  const at = (s: number, t: number) => `${(s * k + t * k).toFixed(1)}px ${(h - s * k + t * k).toFixed(1)}px`;
  const ease = (x: number) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2);

  return Array.from({ length: frames + 1 }, (_, f) => {
    const p = f / frames;
    const front = -2 * amp + ease(p) * (reach + 4 * amp); // đầu: chưa chạm góc; cuối: phủ hết
    const phase = p * Math.PI * 3; // sóng cuộn khi tiến
    const edge = Array.from({ length: points + 1 }, (_, i) => {
      const t = -half + (2 * half * i) / points;
      return at(front + amp * Math.sin((2 * Math.PI * t) / wavelength + phase), t);
    });
    const behind = -reach - 4 * amp;
    return `polygon(${[...edge, at(behind, half), at(behind, -half)].join(", ")})`;
  });
}
