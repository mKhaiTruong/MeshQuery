import { redirect } from "next/navigation";
import { AUTO_LOGIN } from "@/lib/auth-token";
import { LandingHeader } from "@/components/landing/LandingHeader";
import { Hero } from "@/components/landing/Hero";
import { Product } from "@/components/landing/Product";
import { Results } from "@/components/landing/Results";
import { Journey } from "@/components/landing/Journey";
import { Team } from "@/components/landing/Team";
import { LandingFooter } from "@/components/landing/LandingFooter";

/**
 * "/" — trang giới thiệu MeshQuery AI. Dựa trên template Astrolus (Tailus UI, MIT), port sang React + Tailwind.
 * CTA duy nhất "Dùng thử" → /app (LoginGate → đăng nhập → RoleGuard chuyển theo vai).
 * Chạy thử trên máy (AUTO_LOGIN) → vào thẳng /manager.
 */
export default function LandingPage() {
  if (AUTO_LOGIN) redirect("/manager");
  return (
    <>
      <LandingHeader />
      <main>
        <Hero />
        <Product />
        <Results />
        <Journey />
        <Team />
      </main>
      <LandingFooter />
    </>
  );
}
