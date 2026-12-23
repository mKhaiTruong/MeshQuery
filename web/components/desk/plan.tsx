"use client";
/**
 * Gate 1 trên bàn: thẻ trắng = app hiểu câu hỏi thế nào (chỉ số, kỳ, kênh, điều kiện), thẻ mực = dữ liệu sẽ đọc.
 * Bấm thẻ trắng = "chỗ này sai" → thanh đáy mở ô góp ý kèm câu mẫu của đúng thẻ đó. Bấm thẻ mực = xem SQL.
 * Truy vấn do AI chỉnh (variant) phải mở ra xem và tick mới duyệt được (backend đòi `confirmed_variants`).
 */
import { useState } from "react";
import { usePlanDecision } from "@/hooks/mutations";
import type { PreparedQuery, QueryPlan, TicketView } from "@/lib/contract";
import { english } from "@/lib/ask-back";
import { parseDiff, prettySql } from "@/lib/evidence";
import { planCards, sayPeriod, sourceCards, type SourceCard } from "@/lib/plan-cards";
import { canApprovePlan, variantQueries } from "@/lib/ticket-selectors";
import { DecisionBar, useDecide, type Asking } from "./decide";
import { Sheet } from "./sheet";
import s from "./desk.module.css";

export function PlanTable({ view, plan, onDecided }: { view: TicketView; plan: QueryPlan; onDecided: (v: TicketView) => void }) {
  const send = usePlanDecision(view.ticket.ticket_id);
  const decide = useDecide(view.ticket.ticket_id, onDecided);
  const [asking, setAsking] = useState<Asking>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const [reading, setReading] = useState<SourceCard | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());

  const cards = planCards(plan);
  const sources = sourceCards(plan);
  const variants = variantQueries(plan);
  const failed = view.ticket.status === "failed";
  const unread = variants.filter((q) => !checked.has(q.query_id)).length;
  const suspect = asking === "revise" ? cards.find((c) => c.key === wrong) : undefined;
  const problem = failed || plan.status === "too_broad" ? (english(view.error?.message) ?? (failed ? "The data didn’t come through." : "This plan reads too much data.")) : null;

  const doubt = (key: string) => {
    const off = suspect?.key === key;
    setWrong(off ? null : key);
    setAsking(off ? null : "revise");
  };

  return (
    <>
      {problem && <p className={s.problem}>{problem}</p>}
      <div className={s.cards}>
        {cards.map((c) => (
          <button key={c.key} type="button" className={s.card} data-wrong={suspect?.key === c.key} aria-pressed={suspect?.key === c.key} onClick={() => doubt(c.key)}>
            <span className={s.label}>{c.label}</span>
            <span className={s.value}>{c.value}</span>
            <span className={s.hint}>{c.hint}</span>
            <span className={s.foot}>Not right?</span>
          </button>
        ))}
        {sources.map((c) => {
          const ai = c.queries.filter((q) => q.kind === "variant" && !checked.has(q.query_id)).length;
          return (
            <button key={c.domain} type="button" className={`${s.card} ${s.source}`} onClick={() => setReading(c)}>
              <span className={s.label}>{c.label}</span>
              <span className={s.value}>{c.value}</span>
              <span className={s.hint}>{c.hint}</span>
              <span className={s.foot} data-on={ai > 0}>
                {ai ? "Written by AI, check it" : "Read the SQL"}
              </span>
            </button>
          );
        })}
      </div>
      <DecisionBar
        asking={asking}
        setAsking={(a) => {
          setAsking(a);
          setWrong(null);
        }}
        approve={failed ? undefined : "Approve & run"}
        running="Running…"
        status={unread ? `${unread} ${unread > 1 ? "queries" : "query"} written by AI still to check.` : failed ? "Ask for changes to try again." : undefined}
        chips={suspect ? suspect.fixes : cards.flatMap((c) => c.fixes)}
        canApprove={canApprovePlan(view, plan, checked)}
        decide={decide}
        onApprove={() =>
          decide.run("approve", () => send.mutateAsync({ action: "approve", revision: plan.revision, ...(variants.length ? { confirmed_variants: [...checked] } : {}) }))
        }
        onSay={(action, feedback) => decide.run(action, () => send.mutateAsync({ action, revision: plan.revision, feedback }))}
      />
      {reading && (
        <Sheet title={`${reading.label} · ${reading.value}`} onClose={() => setReading(null)}>
          {reading.queries.map((q) => (
            <Query
              key={q.query_id}
              q={q}
              checked={checked.has(q.query_id)}
              onCheck={(on) =>
                setChecked((old) => {
                  const now = new Set(old);
                  if (on) now.add(q.query_id);
                  else now.delete(q.query_id);
                  return now;
                })
              }
            />
          ))}
        </Sheet>
      )}
    </>
  );
}

function Query({ q, checked, onCheck }: { q: PreparedQuery; checked: boolean; onCheck: (on: boolean) => void }) {
  const variant = q.kind === "variant";
  return (
    <section className={s.query}>
      <h3>
        {sayPeriod(q.period)} {q.est_cost.rows_scanned > 0 && <small>reads about {q.est_cost.rows_scanned.toLocaleString("en-US")} rows</small>}
      </h3>
      {variant && q.variant_reason && <p className={s.why}>{q.variant_reason}</p>}
      <pre className={s.sql}>
        {variant && q.diff_from_template
          ? parseDiff(q.diff_from_template).map((l, i) => (
              <span key={i} data-line={l.type}>
                {l.text}
                {"\n"}
              </span>
            ))
          : prettySql(q.sql)}
      </pre>
      {variant && (
        <label className={s.tick}>
          <input type="checkbox" checked={checked} onChange={(e) => onCheck(e.target.checked)} /> I read this query and it is right.
        </label>
      )}
    </section>
  );
}
