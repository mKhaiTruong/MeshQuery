import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Container } from "./Container";

const POINTS = [
  { title: "Tiếng Việt không dấu", note: "“cp qc t10 kenh tiktok”" },
  { title: "2 cổng duyệt", note: "Plan + SQL · Báo cáo" },
  { title: "Chỉ đọc dữ liệu", note: "SQL mẫu · SQL Guard · RBAC" },
] as const;

const STACK = ["FastAPI", "LangGraph", "OpenAI", "PostgreSQL", "Next.js"] as const;

/**
 * Hero (port HeroSection.astro): nền blur tím / xanh của Astrolus (class Tailwind trực tiếp, không dùng token primary
 * vì app định nghĩa primary là đen), 1 câu giới thiệu, nút "Dùng thử" là CTA duy nhất của trang → /app (màn đăng nhập).
 * Hàng logo khách hàng của template thay bằng hàng chữ công nghệ.
 */
export function Hero() {
  return (
    <section id="top" className="relative">
      <div aria-hidden className="pointer-events-none absolute inset-0 grid grid-cols-2 -space-x-52 opacity-40">
        <div className="h-56 bg-gradient-to-br from-indigo-600 to-purple-400 blur-[106px]" />
        <div className="h-32 bg-gradient-to-r from-cyan-400 to-sky-300 blur-[106px]" />
      </div>
      <Container className="relative pt-36 text-center md:pt-44">
        {/* md+: đúng 2 dòng "Hỏi dữ liệu." / "Nhận báo cáo đã kiểm chứng."; mobile tự xuống dòng. */}
        <h1 className="mx-auto text-5xl leading-[1.05] font-bold tracking-tight text-balance text-fg md:text-5xl lg:text-6xl xl:text-7xl">
          Hỏi dữ liệu. <br className="hidden md:block" />
          <span className="md:whitespace-nowrap">
            Nhận báo cáo <span className="text-indigo-600">đã kiểm chứng.</span>
          </span>
        </h1>
        <p className="mx-auto mt-8 max-w-[680px] text-lg leading-relaxed text-fg-subtle">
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
        <ul className="mx-auto mt-16 grid max-w-[900px] gap-5 border-y border-border/60 py-7 text-left sm:grid-cols-3">
          {POINTS.map((p) => (
            <li key={p.title}>
              <div className="text-lg font-bold text-fg">{p.title}</div>
              <div className="mt-1.5 text-sm text-fg-subtle">{p.note}</div>
            </li>
          ))}
        </ul>
        <ul aria-label="Công nghệ" className="mt-10 flex flex-wrap justify-center gap-x-11 gap-y-3 text-[17px] font-bold tracking-tight text-fg-muted/70">
          {STACK.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      </Container>
    </section>
  );
}
