"use client";
import { useState } from "react";
import { CheckCircle2, ChevronRight, Circle, Loader2, MinusCircle, PauseCircle, Sparkles, XCircle } from "lucide-react";
import { STEPS, type Step, type StepStatus, type Turn } from "@/lib/contract";
import { cn } from "@/lib/cn";
import { formatDuration } from "@/lib/format";
import { turnDurationMs } from "@/lib/turn-selectors";

const ICON: Record<StepStatus, { Icon: typeof Circle; cls: string }> = {
  done: { Icon: CheckCircle2, cls: "text-success" },
  running: { Icon: Loader2, cls: "text-brand-600 animate-spin" },
  pending: { Icon: Circle, cls: "text-border" },
  failed: { Icon: XCircle, cls: "text-danger" },
  skipped: { Icon: MinusCircle, cls: "text-fg-muted/50" },
};

function StepRow({ step, index }: { step: Step; index: number }) {
  const meta = STEPS[index];
  const { Icon, cls } = ICON[step.status];
  return (
    <li className="flex items-start gap-3 py-1" aria-live={step.status === "running" ? "polite" : undefined}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", cls)} aria-hidden />
      <div className="min-w-0 flex-1 sm:flex sm:gap-4">
        <span
          className={cn(
            "w-52 shrink-0 text-sm",
            step.status === "pending" && "text-fg-muted",
            step.status === "skipped" && "text-fg-muted line-through",
            step.status === "running" && "font-medium text-fg",
            step.status === "done" && "text-fg",
            step.status === "failed" && "font-medium text-danger",
          )}
        >
          {index + 1} {meta.label}
        </span>
        {step.detail && <span className={cn("text-xs leading-5", step.status === "failed" ? "text-danger" : "text-fg-muted")}>{step.detail}</span>}
      </div>
    </li>
  );
}

export function AgentStepper({ turn }: { turn: Turn }) {
  const finished = turn.status === "done" || turn.status === "cancelled";
  const [open, setOpen] = useState(false);
  const duration = turnDurationMs(turn);
  const doneCount = turn.steps.filter((s) => s.status === "done").length;

  if (finished && !open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1.5 text-xs text-fg-muted hover:text-fg">
        <CheckCircle2 className="size-3.5 text-success" aria-hidden />
        {doneCount}/7 bước{duration ? ` · ${formatDuration(duration)}` : ""}
        <ChevronRight className="size-3.5" aria-hidden />
      </button>
    );
  }

  const waiting = turn.status === "awaiting_approval";
  return (
    <div className="rounded-[var(--radius-lg)] border border-border bg-surface px-5 py-4">
      <div className="mb-2 flex items-center justify-between">
        <p className="flex items-center gap-2 text-sm font-semibold text-fg">
          <Sparkles className="size-4 text-brand-600" aria-hidden />
          {turn.status === "processing" || turn.status === "running" ? "MeshQuery đang xử lý" : waiting ? "Đã lập xong kế hoạch" : "Tiến trình xử lý"}
        </p>
        {finished && (
          <button type="button" onClick={() => setOpen(false)} className="text-xs text-fg-muted hover:text-fg">
            Thu gọn
          </button>
        )}
      </div>
      <ol>
        {turn.steps.slice(0, 4).map((s, i) => (
          <StepRow key={s.id} step={s} index={i} />
        ))}
        <li
          className={cn(
            "my-1.5 flex items-center gap-2 border-y border-dashed py-1.5 text-xs font-medium",
            waiting ? "border-warning/40 text-warning" : "border-border text-fg-muted",
          )}
        >
          <PauseCircle className="size-4" aria-hidden /> Chờ bạn duyệt kế hoạch
        </li>
        {turn.steps.slice(4).map((s, i) => (
          <StepRow key={s.id} step={s} index={i + 4} />
        ))}
      </ol>
    </div>
  );
}
