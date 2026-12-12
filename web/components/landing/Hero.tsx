import Link from "next/link";
import { ArrowRight } from "lucide-react";
import type { CSSProperties } from "react";
import { Container } from "./Container";
import mesh from "./HeroMesh.module.css";

const POINTS = [
  { title: "Tiếng Việt không dấu", note: "“cp qc t10 kenh tiktok”" },
  { title: "2 cổng duyệt", note: "Plan + SQL · Báo cáo" },
  { title: "Chỉ đọc dữ liệu", note: "SQL mẫu · SQL Guard · RBAC" },
] as const;

const STACK = ["FastAPI", "LangGraph", "OpenAI", "PostgreSQL", "Next.js"] as const;

/** 5 khối màu lớn: vị trí (%) + cỡ (vw) + keyframes / thời gian / delay riêng → vệt sáng trôi chậm, lệch nhịp. */
const BLOBS = [
  { color: "#6366f1", opacity: 0.55, size: 52, top: -18, left: -12, anim: "a", dur: 22, delay: 0 }, // indigo-500
  { color: "#a78bfa", opacity: 0.6, size: 46, top: -10, left: 38, anim: "b", dur: 27, delay: -6 }, // violet-400
  { color: "#60a5fa", opacity: 0.5, size: 44, top: 22, left: 62, anim: "c", dur: 19, delay: -3 }, // blue-400
  { color: "#7dd3fc", opacity: 0.6, size: 50, top: 30, left: -8, anim: "d", dur: 30, delay: -12 }, // sky-300
  { color: "#c4b5fd", opacity: 0.7, size: 58, top: 8, left: 18, anim: "e", dur: 24, delay: -9 }, // lavender
] as const;

/** Nền mesh gradient full-bleed, cao bằng hero + 200px, đáy mờ dần sang nền trang. Tắt chuyển động khi giảm chuyển động. */
function HeroMesh() {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-[calc(100%+200px)] overflow-hidden">
      {BLOBS.map((b) => (
        <div
          key={b.anim}
          className={`${mesh.blob} ${mesh[b.anim]}`}
          style={
            {
              width: `${b.size}vw`,
              height: `${b.size}vw`,
              top: `${b.top}%`,
              left: `${b.left}%`,
              background: b.color,
              opacity: b.opacity,
              "--mesh-dur": `${b.dur}s`,
              "--mesh-delay": `${b.delay}s`,
            } as CSSProperties
          }
        />
      ))}
      <div className={mesh.streakWrap}>
        <div className={mesh.streak} />
      </div>
      <div className={mesh.dots} />
      <div className="absolute inset-x-0 bottom-0 h-[200px] bg-gradient-to-b from-transparent to-surface" />
    </div>
  );
}

/**
 * Hero (port HeroSection.astro): nền mesh gradient động tím / xanh (HeroMesh, CSS thuần; không dùng token primary
 * vì app định nghĩa primary là đen), 1 câu giới thiệu, nút "Dùng thử" là CTA duy nhất của trang → /app (màn đăng nhập).
 * Hàng logo khách hàng của template thay bằng hàng chữ công nghệ.
 */
export function Hero() {
  return (
    <section id="top" className="relative">
      <HeroMesh />
      <Container className="relative pt-36 text-center md:pt-44">
        {/* md+: đúng 2 dòng "Hỏi dữ liệu." / "Nhận báo cáo đã kiểm chứng."; mobile tự xuống dòng. */}
        <h1 className="mx-auto text-5xl leading-[1.05] font-bold tracking-tight text-balance text-fg md:text-5xl lg:text-6xl xl:text-7xl">
          Hỏi dữ liệu. <br className="hidden md:block" />
          <span className="md:whitespace-nowrap">
            Nhận báo cáo <span className="text-indigo-600">đã kiểm chứng.</span>
          </span>
        </h1>
        <p className="mx-auto mt-8 max-w-[680px] text-lg leading-relaxed text-slate-700">
          MeshQuery AI hiểu câu hỏi tiếng Việt, lập kế hoạch truy vấn trên dữ liệu Marketing và Sales, và chỉ gửi báo cáo cho
          Manager sau khi Analyst duyệt qua hai cổng.
        </p>
        <div className="mt-12 flex justify-center">
          <Link
            href="/app"
            className="inline-flex h-[52px] items-center gap-2.5 rounded-full bg-indigo-600 px-[30px] text-[17px] font-semibold text-white transition duration-300 hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-indigo-600 active:scale-95"
          >
            Dùng thử
            <ArrowRight className="size-[18px]" aria-hidden />
          </Link>
        </div>
        <p className="mt-4 text-sm text-slate-700">
          Tài khoản demo: <span className="font-mono">1111</span> (Manager) · <span className="font-mono">2222</span> (Analyst) — mật khẩu{" "}
          <span className="font-mono">demo123</span>
        </p>
        <ul className="mx-auto mt-16 grid max-w-[900px] gap-5 border-y border-border/60 py-7 text-left sm:grid-cols-3">
          {POINTS.map((p) => (
            <li key={p.title}>
              <div className="text-lg font-bold text-fg">{p.title}</div>
              <div className="mt-1.5 text-sm text-slate-700">{p.note}</div>
            </li>
          ))}
        </ul>
        <ul aria-label="Công nghệ" className="mt-10 flex flex-wrap justify-center gap-x-11 gap-y-3 text-[17px] font-bold tracking-tight text-slate-600/80">
          {STACK.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      </Container>
    </section>
  );
}
