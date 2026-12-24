"use client";
/** Thẻ ticket trên bàn (bấm để lật: mặt sau = lịch sử) và tiến trình của nó. */
import { useLayoutEffect, useRef, useState } from "react";
import { answersOf } from "@/lib/ask-back";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { DOMAIN_NAME } from "@/lib/plan-cards";
import { ticketStory } from "@/lib/ticket-story";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { knob } from "./knobs";
import { scene } from "./scene";
import { Tide } from "./slot";
import c from "./cards.module.css";

export function When({ iso }: { iso: string }) {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <time dateTime={iso}>
      {p(d.getHours())}:{p(d.getMinutes())} · {p(d.getDate())}/{p(d.getMonth() + 1)}
    </time>
  );
}

const PLACE: Partial<Record<TicketStatus, string>> = {
  awaiting_plan_approval: "Gate 1",
  awaiting_report_review: "Gate 2",
  failed: "Stuck",
  published: "Sent",
  rejected: "Rejected",
};

export function TicketCard({ view, revision, from, dead, sealed }: { view: TicketView; revision?: number; from: DOMRect | null; dead: boolean; sealed: boolean }) {
  const reduced = useReducedMotion();
  const [flip, setFlip] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const start = useRef(from);

  // Phóng xuống bàn như chia bài: đo chỗ cũ → vẽ ở chỗ mới → chạy ngược từ chỗ cũ về, xoay nhanh, đập xuống hơi nảy.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || reduced) return;
    const to = el.getBoundingClientRect();
    const f = start.current ?? new DOMRect(to.left + 260, -to.height, to.width, to.height);
    el.animate(
      [
        { transform: `translate(${f.left - to.left}px, ${f.top - to.top}px) scale(${f.width / to.width}) rotate(${knob(el, "--fly-tilt")}deg)` },
        { transform: `translate(0, 0) scale(${knob(el, "--fly-over")}) rotate(2deg)`, offset: 0.72 },
        { transform: "translate(0, 0) scale(0.98) rotate(0deg)", offset: 0.86 },
        { transform: "none" },
      ],
      { duration: knob(el, "--fly-ms"), easing: "cubic-bezier(.05,.75,.2,1)" },
    );
    // Lúc thẻ đập xuống (với đường cong trên, mốc 0.86 tới sau ~1/5 thời gian): bàn rung theo.
    const t = setTimeout(() => scene.pulse(to.left + to.width / 2, to.top + to.height / 2, 1), knob(el, "--fly-ms") * 0.2);
    return () => clearTimeout(t);
  }, [reduced]);

  const { ticket } = view;
  const said = answersOf(view).join(" · ");
  const domains = view.plan?.domains ?? [];
  const facts: [string, React.ReactNode][] = [
    ["Asked by", ticket.created_by],
    ["At", <When key="at" iso={ticket.created_at} />],
    ...(domains.length ? ([["Reads", domains.map((d) => DOMAIN_NAME[d] ?? d).join(" × ")]] as [string, string][]) : []),
    ...(ticket.priority === "high" ? ([["Priority", "High"]] as [string, string][]) : []),
  ];
  return (
    <div ref={box} className={c.ticketBox}>
      <button type="button" className={c.ticket} data-flipped={flip || undefined} data-dead={dead || undefined} aria-label={flip ? "Turn the ticket back" : "Turn the ticket over to see its history"} onClick={() => setFlip((f) => !f)}>
        <span className={c.ticketFace} aria-hidden={flip}>
          <span className={c.title}>
            <span>{PLACE[ticket.status]}</span>
            {revision && revision > 1 && <span>v{revision}</span>}
          </span>
          <span className={c.question} data-long={ticket.question.length > 90 || undefined}>
            {ticket.question}
          </span>
          {said && <span className={c.said}>↳ {said}</span>}
          <span className={c.facts}>
            {facts.map(([k, v]) => (
              <span key={k} data-wide={k === "Reads" || undefined}>
                <small>{k}</small>
                {v}
              </span>
            ))}
          </span>
          {sealed && <span className={c.seal} data-big aria-hidden />}
          {dead && <Tide />}
        </span>
        <span className={`${c.ticketFace} ${c.ticketBack}`} aria-hidden={!flip}>
          <span className={c.title}>History</span>
          <span className={c.story}>
            {ticketStory(view, revision).map((x, i) => (
              <span key={i}>
                {x.at && (
                  <small>
                    <When iso={x.at} />
                  </small>
                )}
                <span>
                  <b>{x.who}</b> {x.what}
                </span>
              </span>
            ))}
          </span>
          {dead && <Tide />}
        </span>
      </button>
    </div>
  );
}

const STEPS = ["Asked", "Planned", "Gate 1", "Run", "Gate 2", "Sent"];
/** Bị trả về: backend không ghi ở cổng nào → chỉ kể đoạn chắc chắn. */
const REFUSED = ["Asked", "Planned", "Rejected"];

export function Progress({ status, sending, dead }: { status: TicketStatus; sending: boolean; dead: boolean }) {
  const steps = status === "rejected" ? REFUSED : STEPS;
  const gate = status === "awaiting_report_review" ? 4 : 2;
  const at = status === "published" ? steps.length : status === "rejected" ? 2 : status === "failed" ? 3 : gate + (sending ? 1 : 0);
  const stopped = status === "failed" || status === "rejected";
  return (
    <ol className={c.steps} data-dead={dead || undefined} aria-label="Progress">
      {steps.map((x, i) => (
        <li key={x} data-st={i < at ? "done" : i > at ? "todo" : stopped ? "fail" : "now"} aria-current={i === at ? "step" : undefined}>
          {x}
        </li>
      ))}
    </ol>
  );
}
