"use client";
/** Mặt trước 1 thẻ kế hoạch và cặp nút ✓ / ✗ của nó; dùng chung trên bàn (plan.tsx) và lúc soi thẻ (inspect.tsx). */
import { Check, X } from "lucide-react";
import type { PlanCard } from "@/lib/plan-cards";
import c from "./cards.module.css";

export type Verdict = "ok" | "no";

export function CardFace({ card, verdict }: { card: PlanCard; verdict?: Verdict }) {
  return (
    <span className={c.face}>
      <span className={c.title}>{card.label}</span>
      <span className={c.value} data-long={card.value.length > 40 || undefined}>
        {card.value}
      </span>
      <span className={c.hint}>{card.hint}</span>
      {verdict === "ok" && <span className={c.seal} aria-hidden />}
    </span>
  );
}

export function Judge({ label, verdict, disabled, onJudge }: { label: string; verdict?: Verdict; disabled?: boolean; onJudge: (v: Verdict) => void }) {
  return (
    <div className={c.judge}>
      <button type="button" aria-label={`${label} is right`} aria-pressed={verdict === "ok"} disabled={disabled} onClick={() => onJudge("ok")}>
        <Check size={17} strokeWidth={2.4} />
      </button>
      <button type="button" data-no aria-label={`${label} is wrong`} aria-pressed={verdict === "no"} disabled={disabled} onClick={() => onJudge("no")}>
        <X size={17} strokeWidth={2.4} />
      </button>
    </div>
  );
}
