import { Sparkle } from "lucide-react";
import { cn } from "@/lib/cn";

/**
 * Chữ "AI" nghiêng của logo "MeshQuery AI" kèm ngôi sao cam (lucide Sparkle, 4 cánh) ở góc trên phải như dấu mũ.
 * Dùng chung ở LoginScreen, header Sidebar, IntroSplash. Mọi kích thước theo em → tỉ lệ theo cỡ chữ nơi đặt.
 * - leading-none: hộp chữ = 1em → vị trí sao ổn định dù dòng cha dùng line-height nào.
 * - pr-[0.42em]: chừa chỗ cho sao (nằm trong phần đệm phải) + nét nghiêng của chữ I, để khung overflow-hidden (IntroSplash)
 *   không cắt mất và sao không chạm chữ phía sau.
 * - `intro`: sao "bật" vào sau chữ ở cuối màn intro (.intro-star: scale 0 → 1.35 → 1, xoay -90° → 0, từ 2450ms), lúc tới nơi
 *   có vòng sáng cam toả ra 1 lần (.intro-star-ring) + glow lóe rồi dịu, sau đó lấp lánh 2 nhịp rồi đứng yên.
 *   Keyframes ở app/globals.css; tắt khi giảm chuyển động (sao hiện tĩnh, không vòng sáng).
 * Màu chữ truyền qua `className`; sao luôn brand-accent (fill + stroke, cả chế độ tối).
 */
export function BrandAI({ className, intro }: { className?: string; intro?: boolean }) {
  return (
    <span className={cn("relative inline-block shrink-0 pr-[0.42em] text-[1.05em] leading-none font-bold tracking-tight italic", className)}>
      AI
      {/* Vòng sáng: cùng hộp + tâm với sao, nằm dưới sao. */}
      {intro && <span className="intro-star-ring pointer-events-none absolute top-[-0.22em] right-0 size-[0.46em] rounded-full bg-brand-accent" aria-hidden />}
      <Sparkle className={cn("pointer-events-none absolute top-[-0.22em] right-0 size-[0.46em] fill-brand-accent text-brand-accent", intro && "intro-star")} aria-hidden />
    </span>
  );
}
