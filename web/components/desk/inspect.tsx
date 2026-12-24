"use client";
/** Soi 1 thẻ (/board): cả bàn tối đi, thẻ phóng từ chỗ của nó ra giữa màn. Vừa bay vừa lật sang mặt SQL (bấm
 *  thẻ là để đọc SQL, khỏi bấm 2 lần), bấm nữa thì lật lại; ✓ / ✗ ngay tại đây rồi thẻ tự bay về (Khuê 2026-12-24),
 *  bỏ dấu đã chấm thì ở lại; bấm ra ngoài hoặc Esc thì thẻ cũng bay về chỗ cũ. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { CardSql } from "@/lib/card-sql";
import type { PlanCard } from "@/lib/plan-cards";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { knob } from "./knobs";
import { CLOSE_MS, SqlText, Veil } from "./sheet";
import { CardFace, Judge, Tide, type Verdict } from "./slot";
import c from "./cards.module.css";

export function InspectCard({
  card,
  sql,
  from,
  verdict,
  onJudge,
  onClose,
}: {
  card: PlanCard;
  sql: CardSql;
  from: DOMRect;
  verdict?: Verdict;
  onJudge: (v: Verdict) => void;
  onClose: () => void;
}) {
  const reduced = useReducedMotion();
  const [flip, setFlip] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setFlip(true), 140);
    return () => clearTimeout(t);
  }, []);
  const box = useRef<HTMLDivElement>(null);
  const leave = useRef(0);
  useEffect(() => () => clearTimeout(leave.current), []);
  const judge = (v: Verdict, close: () => void) => {
    clearTimeout(leave.current);
    onJudge(v);
    if (v !== verdict) leave.current = window.setTimeout(close, reduced ? 0 : knob(box.current!, "--judged-ms"));
  };
  const small = () => {
    const to = box.current!.getBoundingClientRect();
    return `translate(${from.left + from.width / 2 - (to.left + to.width / 2)}px, ${from.top + from.height / 2 - (to.top + to.height / 2)}px) scale(${from.width / to.width})`;
  };
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || reduced) return;
    el.animate([{ transform: `${small()} rotate(-8deg)` }, { transform: "scale(1.05) rotate(1.5deg)", offset: 0.75 }, { transform: "none" }], {
      duration: knob(el, "--look-ms"),
      easing: "cubic-bezier(.05,.75,.2,1)",
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ chạy lúc mở
  }, []);

  return (
    <Veil label={`${card.label}: ${card.value}`} onClose={onClose} onClosing={() => box.current?.animate([{ transform: "none" }, { transform: small(), opacity: 0.4 }], { duration: CLOSE_MS, easing: "ease-in", fill: "forwards" })}>
      {(close) => (
        <div className={c.inspect}>
          <div ref={box}>
            <button type="button" className={c.slot} data-flipped={flip || undefined} data-verdict={verdict} aria-label={flip ? "Turn the card back" : "Turn the card over to see its SQL"} onClick={() => setFlip((f) => !f)}>
              <CardFace card={card} verdict={verdict} />
              <span className={c.back} aria-hidden={!flip}>
                <span className={c.title}>
                  {sql.say.length > 2 ? card.label : `${card.label} · ${card.value}`}
                </span>
                <span className={c.say} data-many={sql.say.length > 2 || undefined}>
                  {sql.say.map((x) => (
                    <span key={x}>{x}</span>
                  ))}
                </span>
                {sql.code.length > 0 && (
                  <code>
                    {sql.code.map(({ source, rows }) => (
                      <span key={source}>
                        <small>{source}</small>
                        {rows.map((r, i) => (
                          <span key={i}>
                            <SqlText sql={r} values={sql.values} />
                          </span>
                        ))}
                      </span>
                    ))}
                  </code>
                )}
                {verdict === "no" && <Tide />}
              </span>
            </button>
          </div>
          <Judge label={card.label} verdict={verdict} onJudge={(v) => judge(v, close)} />
          <p className={c.tip}>Click the card to turn it over</p>
        </div>
      )}
    </Veil>
  );
}
