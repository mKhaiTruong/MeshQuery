import Image from "next/image";
import { cn } from "@/lib/cn";
import { Container, SectionTitle } from "./Container";

/** Ảnh chụp UI thật (mock mode, theme sáng, deviceScaleFactor 2, chỉ vùng cần show) ở public/landing, 1000×625. */
const FEATURES = [
  {
    src: "/landing/clarify-chips.webp",
    alt: "Màn hỏi của Manager: hệ thống hỏi lại kỳ còn thiếu bằng các chip bấm chọn",
    title: "Hỏi lại bằng chip",
    text: "Câu hỏi thiếu kỳ hay kênh, hệ thống không đoán mò mà hỏi lại. Manager chỉ cần bấm một chip để trả lời.",
  },
  {
    src: "/landing/gate1-plan.webp",
    alt: "Gate 1 của Analyst: tham số kế hoạch truy vấn và SQL mẫu chờ duyệt",
    title: "Duyệt trước khi chạy",
    text: "Analyst xem kế hoạch và SQL trước khi chạm vào dữ liệu. Chưa duyệt thì không có truy vấn nào được chạy.",
  },
  {
    src: "/landing/roas-reconcile.webp",
    alt: "Biểu đồ Reported ROAS và Reconciled ROAS theo campaign",
    title: "Đối soát ROAS",
    text: "So ROAS do nền tảng quảng cáo báo với doanh thu thật từ Sales. Chiến dịch nào trông đẹp nhưng thực tế lỗ sẽ lộ ra ngay.",
  },
  {
    src: "/landing/insight-listen.webp",
    alt: "Lời diễn giải có nút nghe báo cáo và nhận định kinh doanh đã xác minh",
    title: "Nhận định có nguồn",
    text: "Mỗi nhận định đều trỏ về con số đã kiểm chứng. Có thể nghe báo cáo, đọc tới đâu biểu đồ sáng tới đó.",
  },
] as const;

/**
 * Sản phẩm (port Features.astro): 4 hàng zigzag — hàng lẻ ảnh trái, hàng chẵn ảnh phải; mobile ảnh trên chữ dưới.
 * Ảnh nằm nổi trong khung gradient cùng tông blur của Hero, đáy khung mờ dần sang nền trang.
 */
export function Product() {
  return (
    <section id="product" className="relative scroll-mt-8 pt-28 md:pt-36">
      <Container>
        <SectionTitle>Sản phẩm</SectionTitle>
        <ol className="mt-12 flex flex-col gap-16 md:mt-16 md:gap-28">
          {FEATURES.map((f, i) => (
            <li key={f.src} className={cn("grid items-center gap-8 md:gap-14", i % 2 === 1 ? "md:grid-cols-[2fr_3fr]" : "md:grid-cols-[3fr_2fr]")}>
              <div
                className={cn(
                  "relative overflow-hidden rounded-[28px] bg-gradient-to-br from-indigo-200/70 via-purple-100/70 to-sky-200/70 p-5 sm:p-8 md:p-10",
                  i % 2 === 1 && "md:order-2",
                )}
              >
                <div aria-hidden className="pointer-events-none absolute -top-16 -left-16 size-64 rounded-full bg-indigo-400/30 blur-3xl" />
                <div aria-hidden className="pointer-events-none absolute -right-10 -bottom-10 size-56 rounded-full bg-cyan-300/30 blur-3xl" />
                <div className="relative aspect-[16/10] overflow-hidden rounded-2xl shadow-[0_24px_60px_-20px_rgba(30,58,95,0.35)] ring-1 ring-black/5">
                  <Image src={f.src} alt={f.alt} fill sizes="(min-width: 1200px) 640px, (min-width: 768px) 55vw, 100vw" quality={90} className="object-cover" />
                </div>
                {/* Đáy khung mờ dần sang nền trang. */}
                <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-1/3 bg-gradient-to-b from-transparent to-surface" />
              </div>
              <div className={cn("max-w-[380px]", i % 2 === 1 && "md:order-1 md:justify-self-end")}>
                <h3 className="text-2xl font-semibold tracking-tight text-fg">{f.title}</h3>
                <p className="mt-3 text-base leading-relaxed text-fg-subtle">{f.text}</p>
              </div>
            </li>
          ))}
        </ol>
      </Container>
    </section>
  );
}
