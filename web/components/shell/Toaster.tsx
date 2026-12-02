"use client";
import { X } from "lucide-react";
import { dismissToast, useToasts } from "@/lib/toast";
import { cn } from "@/lib/cn";

export function Toaster() {
  const items = useToasts();
  return (
    <div aria-live="polite" className="pointer-events-none fixed top-4 right-4 z-[100] flex w-80 flex-col gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          className={cn(
            "flex animate-fade-in items-start gap-2 rounded-[var(--radius-md)] border px-4 py-3 text-sm shadow-[var(--shadow-card)]",
            t.tone === "danger" && "pointer-events-auto border-danger/30 bg-danger-soft text-danger",
            t.tone === "success" && "border-success/30 bg-success-soft text-success",
            t.tone === "info" && "border-border bg-surface text-fg",
          )}
        >
          <span className="min-w-0 flex-1">{t.message}</span>
          {/* Toast lỗi không tự tắt → cần nút đóng. Không tự lấy focus (toast-accessibility). */}
          {t.tone === "danger" && (
            <button
              type="button"
              aria-label="Đóng thông báo lỗi"
              onClick={() => dismissToast(t.id)}
              className="-mt-0.5 -mr-1.5 inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-md hover:bg-danger/10"
            >
              <X className="size-4" aria-hidden />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
