import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Khung nội dung của landing (port Container.astro của Astrolus): rộng tối đa 1200px, đệm 2 bên 24px như mockup. */
export function Container({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("mx-auto w-full max-w-[1200px] px-6", className)}>{children}</div>;
}

/** Tiêu đề section (≤ 3 chữ). */
export function SectionTitle({ children }: { children: ReactNode }) {
  return <h2 className="text-4xl font-bold tracking-tight text-fg md:text-[40px]">{children}</h2>;
}
