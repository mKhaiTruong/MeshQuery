import Image from "next/image";
import { Container, SectionTitle } from "./Container";

/** Ảnh chụp UI thật (mock mode, theme sáng, khung 1440×900) ở public/landing; chụp lại bằng scripts tạm, không phải dependency. */
const FEATURES = [
  {
    src: "/landing/clarify-chips.webp",
    alt: "Màn hỏi của Manager: hệ thống hỏi lại kỳ còn thiếu bằng các chip bấm chọn",
    title: "Hỏi lại bằng chip",
    caption: "Thiếu kỳ? Một cú bấm là đủ.",
  },
  {
    src: "/landing/gate1-plan.webp",
    alt: "Gate 1 của Analyst: kế hoạch truy vấn và SQL mẫu chờ duyệt",
    title: "Duyệt plan + SQL",
    caption: "Người duyệt trước khi chạm dữ liệu.",
  },
  {
    src: "/landing/roas-reconcile.webp",
    alt: "Biểu đồ đối soát Reported ROAS và Reconciled ROAS theo campaign",
    title: "Đối soát ROAS",
    caption: "Cột cam: báo cáo đẹp, thực tế thấp.",
  },
  {
    src: "/landing/insight-listen.webp",
    alt: "Báo cáo đã xuất bản với nhận định kinh doanh và nút nghe báo cáo",
    title: "Insight có nguồn",
    caption: "Nghe báo cáo, thấy biểu đồ sáng lên.",
  },
] as const;

/** Sản phẩm (port Features.astro): lưới 2×2, mỗi ô = ảnh chụp UI thật + tiêu đề + caption ngắn. */
export function Product() {
  return (
    <section id="product" className="scroll-mt-8 pt-28 md:pt-36">
      <Container>
        <SectionTitle>Sản phẩm</SectionTitle>
        <div className="mt-10 grid gap-px overflow-hidden rounded-[28px] border border-border bg-border md:grid-cols-2">
          {FEATURES.map((f) => (
            <figure key={f.src} className="flex flex-col gap-[22px] bg-surface p-6 transition-shadow duration-300 hover:z-[1] hover:shadow-2xl hover:shadow-brand-logo/20 md:p-8">
              <div className="relative aspect-[16/10] overflow-hidden rounded-2xl border border-border bg-paper">
                <Image src={f.src} alt={f.alt} fill sizes="(min-width: 1200px) 536px, (min-width: 768px) 45vw, 100vw" className="object-cover object-top-left" />
              </div>
              <figcaption>
                <div className="text-xl font-bold text-fg">{f.title}</div>
                <div className="mt-1.5 text-[15px] text-fg-subtle">{f.caption}</div>
              </figcaption>
            </figure>
          ))}
        </div>
      </Container>
    </section>
  );
}
