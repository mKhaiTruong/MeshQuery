"use client";
import { useEffect, useId, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Sparkles } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { homePath, userForEmployeeCode } from "@/lib/demo-users";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui";
import { LoginIllustration } from "./LoginIllustration";
import styles from "./LoginScreen.module.css";

/** Thời gian "đang xử lý" tối thiểu để spinner kịp hiện (đăng nhập demo chạy đồng bộ). */
const SUBMIT_MS = 350;

/** Màn đăng nhập demo bằng mã nhân viên (thay màn chọn user). Mã → user demo ở lib/demo-users.ts. */
export function LoginScreen() {
  const { switchUser } = useDemoUser();
  const router = useRouter();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const inputId = useId();
  const errorId = useId();

  // Minh họa chạy ngay và lặp liên tục; chỉ đứng yên khi máy bật giảm chuyển động.
  const reducedMotion = usePrefersReducedMotion();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (pending) return;
    setPending(true);
    window.setTimeout(() => {
      const user = userForEmployeeCode(code);
      if (user) {
        // Manager luôn vào màn mặc định dù đang ở link nào; Analyst: RoleGuard đưa về trang theo vai.
        if (user.role === "manager") router.replace(homePath(user));
        return switchUser(user.id);
      }
      setPending(false);
      setError(code.trim() ? "Mã nhân viên không đúng. Kiểm tra lại rồi thử lại." : "Hãy nhập mã nhân viên.");
    }, SUBMIT_MS);
  };

  return (
    // Khung: đúng 1 màn hình, thẻ ở giữa, không cuộn (màn < 600px mới cuộn) — xem LoginScreen.module.css.
    <div className={cn(styles.shell, "bg-border/60")}>
      {/* Thẻ min(92vw,1440px) × min(88dvh,860px), bo góc lớn cả 4 góc; 2 cột luôn cao bằng thẻ. */}
      <div className={cn(styles.card, "rounded-3xl bg-surface shadow-xl")}>
        {/* Cột minh họa: ẩn trên mobile. Minh hoạ co theo chiều cao cột, tiêu đề + mô tả luôn đủ ở dưới. */}
        <div className="hero-bg relative hidden min-h-0 overflow-hidden rounded-3xl md:block md:rounded-r-none">
          <LoginIllustration reducedMotion={reducedMotion} />
        </div>

        {/* Nền brand-50 tách cột nhập mã khỏi cột minh họa; card form giữ nền trắng để nổi lên.
            Logo + form căn giữa dọc; khoảng cách co theo chiều cao màn (clamp với dvh). */}
        <div className="flex min-h-0 flex-col items-center justify-center overflow-hidden rounded-3xl bg-brand-50 px-6 py-[clamp(1rem,6dvh,3rem)] sm:px-10 md:rounded-l-none">
          <div className="animate-login-in w-full max-w-sm">
            {/* Logo ~1.5 lần logo cũ (size-9 → size-14, chữ 18px → 27px) */}
            <div className="flex items-center justify-center gap-3.5">
              <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-topbar shadow-md">
                <Sparkles className="size-8" aria-hidden />
              </span>
              <span className="text-[27px] leading-tight font-semibold text-fg">
                MeshQuery <span className="text-[21px] font-medium text-brand-700">AI</span>
              </span>
            </div>
            <h1 className="mt-[clamp(0.75rem,3dvh,1.5rem)] text-center text-2xl font-semibold text-fg">Đăng nhập</h1>
            <p className="mt-1 text-center text-sm text-fg-muted">Nhập mã nhân viên để vào hệ thống.</p>

            <form
              noValidate
              onSubmit={submit}
              className="mt-[clamp(0.75rem,3dvh,1.5rem)] rounded-[var(--radius-lg)] border border-border bg-surface p-[clamp(1rem,3dvh,1.5rem)] shadow-[var(--shadow-card)]"
            >
              <label htmlFor={inputId} className="block text-sm font-medium text-fg">
                Mã nhân viên
              </label>
              <input
                id={inputId}
                name="employee_code"
                type="text"
                inputMode="numeric"
                autoComplete="username"
                autoFocus
                value={code}
                onChange={(e) => {
                  setCode(e.target.value);
                  setError(null);
                }}
                placeholder="VD: 1111"
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? errorId : undefined}
                className={cn(
                  "mt-1.5 h-11 w-full rounded-[var(--radius-md)] border bg-surface px-3 text-base text-fg placeholder:text-fg-muted",
                  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600",
                  error ? "border-danger" : "border-border focus:border-brand-600",
                )}
              />
              {error && (
                <p id={errorId} role="alert" className="mt-1.5 text-xs font-medium text-danger">
                  {error}
                </p>
              )}
              <Button type="submit" variant="primary" loading={pending} className="mt-5 h-11 w-full">
                {pending ? "Đang đăng nhập…" : "Đăng nhập"}
              </Button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(m.matches);
    const onChange = (e: MediaQueryListEvent) => setReduced(e.matches);
    m.addEventListener("change", onChange);
    return () => m.removeEventListener("change", onChange);
  }, []);
  return reduced;
}
