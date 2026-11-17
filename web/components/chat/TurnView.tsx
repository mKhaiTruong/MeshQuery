"use client";
import { DOMAINS, type Turn } from "@/lib/contract";
import type { TurnActions } from "@/hooks/useChat";
import { AgentStepper } from "./AgentStepper";
import { CancelledNote, PlanReview, PlanStaleNotice, PlanSummary } from "./PlanReview";
import { AnswerCard } from "./AnswerCard";
import { ErrorCard } from "./ErrorCard";

/** Màn 02 / 02b / 03 / 04 = cách hiển thị một Turn theo status (docs/frontend/state-machine.md). */
export function TurnView({ turn, actions, busy, stale }: { turn: Turn; actions: TurnActions; busy: boolean; stale: boolean }) {
  const approved = turn.decision?.action === "approve" && turn.plan;
  return (
    <article aria-labelledby={`q-${turn.turn_id}`} className="space-y-4">
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-[var(--radius-lg)] rounded-br-sm bg-primary px-4 py-3 text-sm text-white">
          <p id={`q-${turn.turn_id}`}>{turn.question}</p>
          <p className="mt-1 text-right text-[11px] text-white/60">{turn.domains.map((d) => DOMAINS[d].label).join(" · ")}</p>
        </div>
      </div>

      <AgentStepper turn={turn} />

      {turn.status === "awaiting_approval" && turn.plan && <PlanReview turn={turn} actions={actions} busy={busy} />}
      {approved && turn.status !== "awaiting_approval" && <PlanSummary turn={turn} />}
      {turn.status === "done" && turn.answer && <AnswerCard answer={turn.answer} question={turn.question} />}
      {turn.status === "error" && turn.error && <ErrorCard error={turn.error} onSuggestion={actions.ask} onRetry={actions.retry} />}
      {turn.status === "cancelled" && (stale ? <PlanStaleNotice onRetry={actions.retry} /> : <CancelledNote />)}
    </article>
  );
}
