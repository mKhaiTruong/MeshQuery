"use client";
import { useEffect, useState, type CSSProperties } from "react";
import { cn } from "@/lib/cn";

/** Mốc thời gian (ms): logo vẽ 400–1700, chữ 1700–2500, giữ tới 2800, rời màn 2800 → gỡ ở ~3400. Khớp delay trong app/globals.css (.intro-*). */
const LEAVE_AT = 2800;
const LEAVE_MS = 600;
const SKIP_MS = 250;

/** Hình Waypoints (lucide, viewBox 24): 4 nút tròn + 3 đường nối, tách riêng để animate từng phần. */
const NODES: [number, number][] = [
  [12, 4.5],
  [4.5, 12],
  [19.5, 12],
  [12, 19.5],
];
const LINES = ["m10.2 6.3-3.9 3.9", "M7 12h10", "m13.8 17.7 3.9-3.9"];

const delay = (ms: number) => ({ "--d": `${ms}ms` }) as CSSProperties;

/**
 * Màn mở đầu trước màn đăng nhập: logo MeshQuery tự vẽ (nút → đường nối, ô xanh than nở ra sau), chữ trượt ra từ sau logo,
 * vệt sáng quét chữ, rồi cả cụm phóng nhẹ + mờ dần lộ LoginScreen (đã mount sẵn phía dưới).
 * Lớp phủ fixed; bấm chuột / phím bất kỳ / nút "Bỏ qua" → rời ngay. Xong gọi `onDone` để gỡ khỏi DOM.
 * Chỉ trang trí: nơi gọi (LoginGate) bỏ qua hẳn khi người dùng bật giảm chuyển động.
 */
export function IntroSplash({ onDone }: { onDone(): void }) {
  const [leave, setLeave] = useState<null | "auto" | "skip">(null);
  const skip = () => setLeave("skip");

  useEffect(() => {
    const t = window.setTimeout(() => setLeave((l) => l ?? "auto"), LEAVE_AT);
    return () => window.clearTimeout(t);
  }, []);
  useEffect(() => {
    if (!leave) return;
    const t = window.setTimeout(onDone, leave === "skip" ? SKIP_MS : LEAVE_MS);
    return () => window.clearTimeout(t);
  }, [leave, onDone]);
  useEffect(() => {
    const onKey = () => setLeave("skip");
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const fade = leave === "skip" ? "duration-[250ms]" : "duration-[600ms]";

  return (
    <div
      onPointerDown={skip}
      className={cn(
        "fixed inset-0 z-[200] flex cursor-pointer items-center justify-center overflow-hidden bg-[#F7F9FC] transition-opacity ease-[cubic-bezier(0.22,1,0.36,1)] select-none dark:bg-[#07101F]",
        // Màu chữ + vệt sáng theo theme (dùng trong .intro-shine).
        "[--intro-fg:#0B1220] [--intro-hi:#7FA6D6] dark:[--intro-fg:#FFFFFF] dark:[--intro-hi:#9CC3FF]",
        leave && "pointer-events-none opacity-0",
        fade,
      )}
    >
      {/* Quầng xanh rất mờ ở giữa (như nền login tối). */}
      <div
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_55%_45%_at_50%_50%,rgb(30_58_95/0.07),transparent_70%)] dark:bg-[radial-gradient(ellipse_55%_45%_at_50%_50%,rgb(10_91_216/0.16),transparent_70%)]"
        aria-hidden
      />

      <p className="sr-only">MeshQuery AI đang mở. Nhấn phím bất kỳ để bỏ qua.</p>

      <div className={cn("relative flex items-center transition-[transform,opacity] ease-[cubic-bezier(0.22,1,0.36,1)]", leave && "scale-[1.08] opacity-0", fade)} aria-hidden>
        {/* Logo: glow → ô xanh than nở từ giữa → nút tròn lần lượt → đường nối tự vẽ. */}
        <div className="relative size-20 shrink-0 sm:size-24">
          <span className="intro-glow absolute inset-0 rounded-[26px] bg-[#0A5BD8] blur-2xl" />
          <span className="intro-tile absolute inset-0 rounded-[24px] bg-[#1E3A5F] shadow-[0_20px_60px_-20px_rgb(10_91_216/0.6)] ring-1 ring-white/10 sm:rounded-[28px]" />
          <svg
            viewBox="0 0 24 24"
            className="absolute inset-0 m-auto size-10 overflow-visible text-white sm:size-12"
            fill="none"
            stroke="currentColor"
            strokeWidth={2.25}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {LINES.map((d, i) => (
              <path key={d} d={d} pathLength={1} className="intro-line" style={delay(1100 + i * 140)} />
            ))}
            {NODES.map(([cx, cy], i) => (
              <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r={2.5} className="intro-node" style={delay(450 + i * 140)} />
            ))}
          </svg>
        </div>

        {/* Chữ: cột rộng 0 → đủ chữ (logo dịch sang trái về giữa cụm), chữ trượt ra từ sau logo; "AI" hiện sau; vệt sáng quét 1 lần. */}
        <div className="intro-word-wrap grid grid-cols-[1fr]">
          <div className="min-w-0 overflow-hidden">
            <p className="intro-word flex items-baseline gap-[0.25em] pr-[0.1em] pl-4 text-4xl leading-tight font-semibold tracking-tight whitespace-nowrap sm:pl-5 sm:text-5xl">
              <span className="intro-shine">MeshQuery</span>
              <span className="intro-ai text-[1.05em] font-bold italic text-[#5F6B80] dark:text-[#A9C1DE]">AI</span>
            </p>
          </div>
        </div>
      </div>

      <button
        type="button"
        onClick={skip}
        className="absolute right-5 bottom-5 rounded-full px-3 py-1.5 text-xs font-medium text-[#52617A] transition-colors hover:bg-black/5 hover:text-[#0B1220] focus-visible:outline-2 focus-visible:outline-brand-accent dark:text-[#A9C1DE] dark:hover:bg-white/10 dark:hover:text-white"
      >
        Bỏ qua
      </button>
    </div>
  );
}
