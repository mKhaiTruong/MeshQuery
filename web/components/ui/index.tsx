"use client";
import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { ChevronRight, Loader2, AlertTriangle, Info, ShieldX } from "lucide-react";
import { cn } from "@/lib/cn";
import type { DomainId } from "@/lib/contract";
import { DOMAIN_CLASS, TONE_CLASS, domainLabel, type Tone } from "@/lib/copy";

type Variant = "primary" | "brand" | "secondary" | "ghost" | "danger";
const VARIANT: Record<Variant, string> = {
  primary: "bg-primary text-primary-fg hover:bg-primary/90",
  // Nút chính nổi bật (màu nhấn cam); vòng focus cam nhạt ghi đè outline-brand-600 mặc định.
  brand: "bg-brand-accent text-white hover:bg-brand-accent-hover focus-visible:outline-brand-accent/40",
  secondary: "bg-surface text-fg border border-border hover:bg-canvas",
  ghost: "text-fg-subtle hover:bg-divider",
  danger: "bg-surface text-danger border border-danger/30 hover:bg-danger-soft",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading,
  className,
  disabled,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button
      type="button"
      aria-busy={loading || undefined}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] font-medium whitespace-nowrap transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600",
        "disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-xs" : "h-10 px-4 text-sm",
        VARIANT[variant],
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Tooltip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" }) {
  if (!content) return <>{children}</>;
  return (
    <span className="group/tt relative inline-flex">
      {children}
      <span
        role="tooltip"
        className={cn(
          "pointer-events-none absolute left-1/2 z-50 w-max max-w-72 -translate-x-1/2 rounded-md bg-inverse px-2.5 py-1.5 text-xs leading-snug font-normal whitespace-normal text-inverse-fg opacity-0 shadow-lg transition-opacity",
          "group-hover/tt:opacity-100 group-focus-within/tt:opacity-100",
          side === "top" ? "bottom-full mb-2" : "top-full mt-2",
        )}
      >
        {content}
      </span>
    </span>
  );
}

export function Badge({ children, tone, className }: { children: ReactNode; tone?: Tone; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        tone && TONE_CLASS[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Chip({
  children,
  onClick,
  disabled,
  loading,
}: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  loading?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || loading}
      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-sm text-fg transition-colors hover:border-brand-400 hover:bg-brand-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
    >
      {loading && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

/** Chip domain: mọi domain cùng kiểu trung tính (nền report-chip, chữ report-title), chỉ chấm mang màu domain. */
export function DomainChip({ domain }: { domain: DomainId }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-md bg-report-chip px-2 py-0.5 text-xs font-medium text-report-title dark:text-[#DCE6F2]">
      <span className={cn("size-1.5 rounded-full", DOMAIN_CLASS[domain]?.dot)} aria-hidden />
      {domainLabel(domain)}
    </span>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-[var(--radius-lg)] border border-border bg-surface p-5 shadow-[var(--shadow-card)]", className)}>{children}</div>;
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between gap-2">
      <h3 className="text-xs font-semibold tracking-wide text-fg-subtle uppercase">{children}</h3>
      {right}
    </div>
  );
}

const BANNER: Record<"danger" | "warning" | "info", { box: string; icon: typeof Info }> = {
  danger: { box: "bg-danger-soft border-danger text-fg", icon: ShieldX },
  warning: { box: "bg-warning-soft border-warning text-fg", icon: AlertTriangle },
  info: { box: "bg-info-soft border-info text-fg", icon: Info },
};

export function Banner({
  tone,
  title,
  children,
  action,
  icon,
}: {
  tone: "danger" | "warning" | "info";
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  const Icon = BANNER[tone].icon;
  return (
    <div role={tone === "info" ? "status" : "alert"} className={cn("flex gap-3 rounded-[var(--radius-md)] border-l-[3px] px-4 py-3", BANNER[tone].box)}>
      <span className={cn("mt-0.5 shrink-0", tone === "danger" ? "text-danger" : tone === "warning" ? "text-warning" : "text-info")}>
        {icon ?? <Icon className="size-4" aria-hidden />}
      </span>
      <div className="min-w-0 flex-1 space-y-1.5 text-sm">
        {title && <div className="font-semibold">{title}</div>}
        {children}
      </div>
      {action && <div className="shrink-0 self-center">{action}</div>}
    </div>
  );
}

export function Collapsible({
  title,
  defaultOpen = false,
  children,
  right,
  onOpen,
}: {
  title: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
  right?: ReactNode;
  onOpen?(): void;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => {
            if (!open) onOpen?.();
            setOpen((v) => !v);
          }}
          className="inline-flex items-center gap-1 rounded-sm text-sm font-medium text-fg-subtle hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
        >
          <ChevronRight className={cn("size-4 transition-transform", open && "rotate-90")} aria-hidden />
          {title}
        </button>
        {right}
      </div>
      {open && <div className="mt-2 animate-fade-in">{children}</div>}
    </div>
  );
}

export function Textarea({
  value,
  onChange,
  max,
  rows = 4,
  placeholder,
  invalid,
  autoFocus,
  id,
  disabled,
  hideCounter,
  fill,
}: {
  value: string;
  onChange(v: string): void;
  max?: number;
  rows?: number;
  placeholder?: string;
  invalid?: boolean;
  autoFocus?: boolean;
  id?: string;
  disabled?: boolean;
  /** Ẩn số ký tự ở góc ô (khi nơi gọi đã hiện ở chỗ khác); vẫn giới hạn theo `max`. */
  hideCounter?: boolean;
  /** Ô cao hết phần còn lại của khung cha (flex dọc) thay vì theo `rows`. */
  fill?: boolean;
}) {
  return (
    <div className={cn("relative", fill && "flex min-h-16 flex-1 flex-col")}>
      <textarea
        id={id}
        value={value}
        rows={rows}
        autoFocus={autoFocus}
        disabled={disabled}
        maxLength={max}
        placeholder={placeholder}
        aria-invalid={invalid || undefined}
        onChange={(e) => onChange(e.target.value)}
        className={cn(
          // Vòng focus 2px thay cho việc chỉ đổi màu viền (khó thấy khi dùng bàn phím).
          "w-full resize-y rounded-[var(--radius-md)] border bg-surface px-3 py-2.5 text-sm leading-6 text-fg outline-none placeholder:text-fg-muted focus:ring-2 disabled:opacity-60",
          invalid ? "border-danger focus:ring-danger/30" : "border-border focus:border-brand-600 focus:ring-brand-600/30",
          !!max && !hideCounter && "pb-6",
          fill && "scrollbar-subtle min-h-0 flex-1 resize-none!",
        )}
      />
      {max && !hideCounter && (
        <span className="pointer-events-none absolute right-3 bottom-2 text-xs text-fg-muted tabular-nums">
          {value.length} / {max}
        </span>
      )}
    </div>
  );
}

export function Dialog({
  open,
  title,
  children,
  onClose,
}: {
  open: boolean;
  title: ReactNode;
  children: ReactNode;
  onClose(): void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  // Nhớ phần tử đã mở dialog NGAY lúc render (trước khi `autoFocus` của con chiếm focus) để trả focus khi đóng.
  const openerRef = useRef<HTMLElement | null>(null);
  if (open && openerRef.current === null && typeof document !== "undefined") {
    openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }

  useEffect(() => {
    if (!open) return;
    const box = ref.current;
    // Đưa focus vào dialog (giữ nguyên nếu con đã autoFocus).
    if (box && !box.contains(document.activeElement)) (focusableIn(box)[0] ?? box).focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab" || !box) return;
      // Giữ Tab / Shift+Tab chạy vòng bên trong dialog.
      const items = focusableIn(box);
      if (items.length === 0) {
        e.preventDefault();
        box.focus();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !box.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !box.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      const opener = openerRef.current;
      openerRef.current = null;
      if (opener?.isConnected) opener.focus();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div className="animate-overlay-in fixed inset-0 z-[90] flex items-center justify-center bg-black/25 p-4 backdrop-blur-[5px] dark:bg-black/40" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="w-full max-w-lg animate-fade-in rounded-[var(--radius-lg)] bg-surface p-5 shadow-xl outline-none"
      >
        <h2 id={titleId} className="mb-3 text-base font-semibold text-fg">{title}</h2>
        {children}
      </div>
    </div>
  );
}

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Phần tử nhận focus được bằng Tab bên trong `root`, theo thứ tự DOM. */
function focusableIn(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0);
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-divider", className)} />;
}

export function EmptyState({ icon, title, children }: { icon?: ReactNode; title: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-16 text-center">
      {icon && <div className="text-fg-muted">{icon}</div>}
      <div className="text-sm font-medium text-fg">{title}</div>
      {children && <div className="max-w-md text-sm text-fg-muted">{children}</div>}
    </div>
  );
}
