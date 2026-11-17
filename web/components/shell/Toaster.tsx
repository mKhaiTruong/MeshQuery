"use client";
import { useToasts } from "@/lib/toast";
import { cn } from "@/lib/cn";

export function Toaster() {
  const items = useToasts();
  return (
    <div aria-live="polite" className="pointer-events-none fixed top-4 right-4 z-[100] flex w-80 flex-col gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          className={cn(
            "animate-fade-in rounded-[var(--radius-md)] border px-4 py-3 text-sm shadow-[var(--shadow-card)]",
            t.tone === "danger" && "border-danger/30 bg-danger-soft text-danger",
            t.tone === "success" && "border-success/30 bg-success-soft text-success",
            t.tone === "info" && "border-border bg-surface text-fg",
          )}
        >
          {t.message}
        </div>
      ))}
    </div>
  );
}
