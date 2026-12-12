"use client";
import { useState } from "react";
import { Menu, Waypoints, X } from "lucide-react";
import { BrandAI } from "@/components/shell/BrandWordmark";
import { cn } from "@/lib/cn";
import { Container } from "./Container";

const LINKS = [
  { href: "#product", label: "Sản phẩm" },
  { href: "#results", label: "Kết quả" },
  { href: "#journey", label: "Hành trình" },
  { href: "#team", label: "Đội ngũ" },
] as const;

/**
 * Header landing (port AppHeader.astro): logo + 4 link neo, không có nút hành động (CTA duy nhất nằm ở Hero).
 * Dưới md: nút menu mở / đóng danh sách link (useState thay cho script DOM của Astrolus); bấm link → đóng menu.
 */
export function LandingHeader() {
  const [open, setOpen] = useState(false);
  return (
    <header className="absolute inset-x-0 top-0 z-20">
      <Container className="flex items-center justify-between gap-4 py-5">
        <a href="#top" className="flex items-center gap-2.5 rounded-lg text-fg" onClick={() => setOpen(false)}>
          <span className="flex size-[34px] shrink-0 items-center justify-center rounded-[9px] bg-brand-logo text-white">
            <Waypoints className="size-5" strokeWidth={2} aria-hidden />
          </span>
          <span className="flex items-center gap-[0.25em] text-[19px] font-bold tracking-tight">
            MeshQuery
            <BrandAI />
          </span>
        </a>

        <nav aria-label="Điều hướng trang giới thiệu" className="hidden gap-7 text-[15px] font-medium md:flex">
          {LINKS.map((l) => (
            <a key={l.href} href={l.href} className="text-fg-subtle transition-colors hover:text-fg">
              {l.label}
            </a>
          ))}
        </nav>

        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-controls="landing-menu"
          aria-label={open ? "Đóng menu" : "Mở menu"}
          className="-mr-2 flex size-10 items-center justify-center rounded-lg text-fg md:hidden"
        >
          {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
        </button>
      </Container>

      <nav
        id="landing-menu"
        aria-label="Điều hướng trang giới thiệu"
        hidden={!open}
        className={cn("mx-6 rounded-3xl border border-border bg-surface p-6 shadow-2xl shadow-fg/10 md:hidden")}
      >
        <ul className="flex flex-col gap-5 text-base font-medium">
          {LINKS.map((l) => (
            <li key={l.href}>
              <a href={l.href} onClick={() => setOpen(false)} className="block text-fg-subtle hover:text-fg">
                {l.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
