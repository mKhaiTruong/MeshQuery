"use client";
import { useId, useState, type CSSProperties, type FormEvent } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Eye, EyeOff, Moon, Sun, Waypoints } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { homePath, userForEmployeeCode, userForLogin } from "@/lib/demo-users";
import { USE_MOCK } from "@/lib/api";
import { loginWithBackend, type LoginResult } from "@/lib/auth-token";
import { cn } from "@/lib/cn";
import { BrandAI } from "@/components/shell/BrandWordmark";
import { Button } from "@/components/ui";
import { useTheme, type Theme } from "@/lib/theme";
import type { DemoUser } from "@/lib/contract";

const LOGIN_ERRORS: Record<Exclude<LoginResult, { ok: true }>["reason"], string> = {
  invalid: "Mã nhân viên hoặc mật khẩu không đúng",
  locked: "Sai quá nhiều lần, thử lại sau vài phút",
  network: "Không kết nối được máy chủ, thử lại sau",
};

/** Thời gian "đang xử lý" tối thiểu để spinner kịp hiện (đăng nhập demo chạy đồng bộ). */
const SUBMIT_MS = 350;

/** Chế độ sáng/tối dùng chung cả app (lib/theme.ts): chọn ở đây thì sau khi đăng nhập app cũng theo. */
type Mode = Theme;

/**
 * Nền 2 vùng màu hai bên với ranh giới CONG: mỗi bên là 1 elip lớn có tâm ngoài mép màn, nên vùng màu phình vào giữa
 * ở giữa chiều cao và lùi ra ở đỉnh/đáy; dải giữa (màu nền) hẹp nhất ở giữa, rộng hơn ở trên và dưới.
 * Ranh giới thấy được ≈ 80% bán kính elip: trái ~26% (đỉnh) → ~35% (giữa) → ~28% (đáy, nhờ quầng đáy trái);
 * phải ~83% (đỉnh) → ~73% (giữa) → ~80% (đáy). Thứ tự lớp: quầng góc nhỏ ở trên, 2 elip lớn ở dưới.
 */
const LEFT_SHAPE = "ellipse 49% 82% at -4% 42%";
const RIGHT_SHAPE = "ellipse 39% 85% at 104% 50%";
const BG: Record<Mode, CSSProperties> = {
  dark: {
    backgroundColor: "#0C1F3E",
    backgroundImage: [
      "radial-gradient(ellipse 30% 42% at 0% 0%, #0050C8 0%, transparent 75%)",
      "radial-gradient(ellipse 36% 50% at 0% 100%, #0070EE 0%, transparent 75%)",
      "radial-gradient(ellipse 20% 35% at 100% 0%, #2A8CC8 0%, transparent 80%)",
      `radial-gradient(${LEFT_SHAPE}, #0066E0 0%, #0A5ACB 45%, #0D3A7A 75%, transparent 100%)`,
      `radial-gradient(${RIGHT_SHAPE}, #2A8CC8 0%, #1C6FAE 45%, #13457A 75%, transparent 100%)`,
    ].join(","),
  },
  // Nền login chế độ sáng: biến --app-bg-light (app/globals.css; vùng làm việc trong app dùng bản nhạt hơn --app-bg-app-light), cùng 2 elip LEFT/RIGHT_SHAPE.
  // Chỉ dùng longhand (như bản tối) để React đổi qua lại 2 chế độ không lẫn shorthand/longhand.
  light: { backgroundColor: "#FBFCFE", backgroundImage: "var(--app-bg-light)" },
};

/** Màu chữ / thẻ / ô nhập theo chế độ. */
const TONE: Record<
  Mode,
  { fg: string; muted: string; desc: string; label: string; stat: string; card: string; input: string; radius: string; icon: string; toggle: string }
> = {
  dark: {
    fg: "text-white",
    muted: "text-white/70",
    desc: "text-white/85",
    label: "font-semibold text-white",
    stat: "",
    card: "border border-white/10 bg-linear-to-b from-[#0B1A2C]/90 to-[#07111F]/90 shadow-[0_24px_64px_-24px_rgb(0_0_0/0.6)] backdrop-blur-md",
    input: "rounded-[var(--radius-md)] bg-[#05090F] text-white placeholder:text-white/40 border-white/10 focus:border-brand-accent/60",
    radius: "rounded-r-[var(--radius-md)]",
    icon: "text-white/60 hover:text-white",
    toggle: "border-white/10 bg-[#0B1A2C]/80 text-white/80 backdrop-blur hover:bg-[#0B1A2C] hover:text-white",
  },
  light: {
    fg: "text-[#0B1220]",
    muted: "text-[#6B7689]",
    desc: "text-[#3F4A5C]",
    label: "font-medium text-[#0B1220]",
    stat: "",
    card: "border border-[#EEF2F7] bg-white shadow-[0_20px_50px_-20px_rgb(15_30_60/0.18)]",
    input: "rounded-xl bg-white text-[#0B1220] placeholder:text-[#6B7689]/60 border-[#D4DCE6] focus:border-brand-accent/60",
    radius: "rounded-r-xl",
    icon: "text-[#6B7689] hover:text-[#0B1220]",
    toggle: "border-[#E4E9F0] bg-white text-[#3F4A5C] shadow-sm hover:text-[#0B1220]",
  },
};

/** Vòng focus cam nhạt dùng chung. */
const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-accent/40";

/** Ô nhập của form đăng nhập (mã nhân viên, mật khẩu): cùng một kiểu. */
const INPUT = cn("h-11 w-full border px-3 text-base transition-colors", FOCUS);

const STATS = [
  { value: "2 cổng", label: "duyệt kế hoạch & báo cáo" },
  { value: "2 domain", label: "Marketing × Sales" },
  { value: "100%", label: "báo cáo có người duyệt" },
];

/** Màn đăng nhập demo bằng mã nhân viên + mật khẩu (thay màn chọn user). Mã, mật khẩu → user demo ở lib/demo-users.ts. */
export function LoginScreen() {
  const { switchUser } = useDemoUser();
  const router = useRouter();
  const path = usePathname();
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const inputId = useId();
  const passwordId = useId();
  const errorId = useId();
  // Thiếu 1 trong 2 ô → không gửi được (nút tắt, Enter cũng không gửi).
  const incomplete = !code.trim() || !password;
  const [mode, setMode] = useTheme();
  const t = TONE[mode];

  const enter = (user: DemoUser) => {
    // Manager luôn vào màn mặc định dù đang ở link nào; Analyst: RoleGuard đưa về trang theo vai.
    // Đăng nhập ngay tại /manager (UI mới) thì ở lại đó.
    if (user.role === "manager" && path !== "/manager") router.replace(homePath(user));
    switchUser(user.id);
  };

  const fail = (reason: Exclude<LoginResult, { ok: true }>["reason"]) => {
    setPending(false);
    // Một thông báo chung, không nói sai ô nào.
    setError(LOGIN_ERRORS[reason]);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (pending || incomplete) return;
    setPending(true);
    if (!USE_MOCK) {
      // Backend thật (AUTH_MODE=jwt): mã nhân viên → user id, mật khẩu do backend kiểm, token lưu theo tab.
      const user = userForEmployeeCode(code);
      if (!user) return window.setTimeout(() => fail("invalid"), SUBMIT_MS);
      void loginWithBackend(user.id, password).then((r) => (r.ok ? enter(user) : fail(r.reason)));
      return;
    }
    window.setTimeout(() => {
      const user = userForLogin(code, password);
      return user ? enter(user) : fail("invalid");
    }, SUBMIT_MS);
  };

  return (
    // Đúng 1 màn hình, nội dung căn giữa dọc; màn thấp quá thì cuộn.
    <div style={BG[mode]} className={cn("relative flex min-h-dvh overflow-y-auto transition-colors duration-300", mode === "dark" && "[color-scheme:dark]")}>
      <button
        type="button"
        onClick={() => setMode(mode === "dark" ? "light" : "dark")}
        aria-label={mode === "dark" ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
        title={mode === "dark" ? "Giao diện sáng" : "Giao diện tối"}
        className={cn("absolute top-5 right-5 inline-flex size-10 items-center justify-center rounded-full border transition-colors", t.toggle, FOCUS)}
      >
        {mode === "dark" ? <Sun className="size-[18px]" aria-hidden /> : <Moon className="size-[18px]" aria-hidden />}
      </button>

      <div className="m-auto grid w-full max-w-[1200px] items-center gap-10 px-6 py-16 md:grid-cols-[1.3fr_1fr] md:gap-16 md:px-10">
        {/* Hero trái. Mobile: chỉ logo + tiêu đề. */}
        <section>
          {/* Logo giống sidebar (ô brand-logo xanh than + Waypoints, "MeshQuery" + chữ "AI" nghiêng). */}
          <div className="flex items-center gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-logo text-white ring-1 ring-white/10">
              <Waypoints className="size-5" strokeWidth={2.25} aria-hidden />
            </span>
            <div className="min-w-0">
              <span className={cn("flex items-center gap-[0.25em] text-xl leading-tight font-semibold tracking-tight whitespace-nowrap", t.fg)}>
                MeshQuery
                <BrandAI className={t.muted} />
              </span>
              <p className={cn("font-mono text-[11px] tracking-wide", t.muted)}>T-168 · Reconciliation Console</p>
            </div>
          </div>

          {/* Đúng 2 dòng: mỗi dòng không ngắt (md+), cỡ chữ co theo bề rộng màn. */}
          <p className={cn("mt-8 text-[34px] leading-[1.1] font-bold tracking-tight md:mt-12 md:text-[40px] md:leading-[1.05] lg:text-[52px]", t.fg)}>
            <span className="block md:whitespace-nowrap">Hỏi bằng lời.</span>
            <span className="block md:whitespace-nowrap">Số liệu có người duyệt.</span>
          </p>
          <p className={cn("mt-6 hidden max-w-xl text-[17px] leading-relaxed md:block", t.desc)}>
            Manager đặt câu hỏi, AI lập kế hoạch truy vấn đối soát Marketing × Sales. Analyst duyệt 2 cổng trước khi báo cáo được gửi.
          </p>
          <dl className="mt-10 hidden grid-cols-3 gap-6 md:grid">
            {STATS.map((s) => (
              <div key={s.value} className={t.stat}>
                <dt className="sr-only">{s.label}</dt>
                <dd className={cn("text-3xl font-bold tracking-tight tabular-nums", t.fg)}>{s.value}</dd>
                <dd className={cn("mt-1 text-sm leading-5", t.muted)}>{s.label}</dd>
              </div>
            ))}
          </dl>
        </section>

        {/* Thẻ form phải. */}
        <form noValidate onSubmit={submit} className={cn("animate-login-in w-full rounded-3xl p-7 sm:p-10 md:justify-self-end md:max-w-[440px]", t.card)}>
          <h1 className={cn("text-2xl font-semibold tracking-tight", t.fg)}>Đăng nhập</h1>
          <p className={cn("mt-1 text-sm", t.muted)}>Chào mừng đến với MeshQuery</p>

          <label htmlFor={inputId} className={cn("mt-8 block text-sm", t.label)}>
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
            className={cn(INPUT, "mt-1.5", t.input, error && "border-danger")}
          />

          <label htmlFor={passwordId} className={cn("mt-4 block text-sm", t.label)}>
            Mật khẩu
          </label>
          <div className="relative mt-1.5">
            <input
              id={passwordId}
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                setError(null);
              }}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? errorId : undefined}
              className={cn(INPUT, "pr-11", t.input, error && "border-danger")}
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
              aria-pressed={showPassword}
              aria-controls={passwordId}
              className={cn(
                "absolute inset-y-0 right-0 inline-flex w-11 items-center justify-center focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-accent/40",
                t.icon,
                t.radius,
              )}
            >
              {showPassword ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
            </button>
          </div>
          {error && (
            <p id={errorId} role="alert" className="mt-1.5 text-xs font-medium text-danger">
              {error}
            </p>
          )}
          {/* Cookie demo_user sống 7 ngày (lib/demo-users.ts). */}
          <p className={cn("mt-3 text-xs", t.muted)}>Phiên hết hạn sau 7 ngày</p>

          <Button type="submit" variant="brand" loading={pending} disabled={incomplete} className="mt-6 h-11 w-full">
            {pending ? "Đang đăng nhập…" : "Đăng nhập"}
          </Button>

          <p className={cn("mt-6 text-xs leading-5", t.muted)}>
            Dữ liệu demo (seed). Tài khoản: mã 1111 / 2222 / 3333, mật khẩu demo123.
          </p>
        </form>
      </div>
    </div>
  );
}
