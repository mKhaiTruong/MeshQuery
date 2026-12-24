"use client";
/** Mặt trước 1 thẻ kế hoạch và cặp nút ✓ / ✗ của nó; dùng chung trên bàn (plan.tsx), lúc soi thẻ (inspect.tsx) và nhận định AI (insights.tsx). */
import { Check, X } from "lucide-react";
import type { PlanCard } from "@/lib/plan-cards";
import c from "./cards.module.css";

export type Verdict = "ok" | "no";

/** Lớp phủ thẻ ✗: cháy từ dưới lên (tối) / nước dâng (sáng). */
export const Tide = () => (
  <span className={c.tide} aria-hidden>
    <i />
    <i />
  </span>
);

export function CardFace({ card, verdict }: { card: PlanCard; verdict?: Verdict }) {
  return (
    <span className={c.face}>
      <span className={c.title}>{card.label}</span>
      <span className={c.sigil} data-of={card.key} aria-hidden />
      <span className={c.value} data-long={card.value.length > 40 || undefined} data-mid={(card.value.length > 26 && card.value.length <= 40) || undefined}>
        {card.value}
      </span>
      <span className={c.hint}>{card.hint}</span>
      {verdict === "ok" && <span className={c.seal} aria-hidden />}
      {verdict === "no" && <Tide />}
    </span>
  );
}

/** Chạy xong: các lá đang úp ở `rects` bị rút khỏi bàn (Gate 2 đã thay chỗ chúng nên phải vẽ lại, chỉ để diễn). */
export function Swept({ rects }: { rects: DOMRect[] }) {
  return rects.map((r, i) => <span key={i} className={`${c.back} ${c.drumBack} ${c.swept}`} style={{ left: r.left, top: r.top, width: r.width, height: r.height, "--i": i } as React.CSSProperties} aria-hidden />);
}

/** `onlyNo`: không ✓ được (nhận định trái số liệu, hoặc chưa có số để đối chiếu). */
export function Judge({ label, verdict, disabled, onlyNo, onJudge }: { label: string; verdict?: Verdict; disabled?: boolean; onlyNo?: boolean; onJudge: (v: Verdict) => void }) {
  return (
    <div className={c.judge}>
      <button type="button" aria-label={`${label} is right`} aria-pressed={verdict === "ok"} disabled={disabled || onlyNo} onClick={() => onJudge("ok")}>
        <Check size={17} strokeWidth={2.4} />
      </button>
      <button type="button" data-no aria-label={`${label} is wrong`} aria-pressed={verdict === "no"} disabled={disabled} onClick={() => onJudge("no")}>
        <X size={17} strokeWidth={2.4} />
      </button>
    </div>
  );
}
