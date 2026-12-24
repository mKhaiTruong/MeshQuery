"use client";
/**
 * Gate 1 trên bàn (cách chơi của /board): mỗi thẻ = 1 điều app hiểu về câu hỏi. Bấm thẻ → phóng ra giữa màn, tự lật sang đúng đoạn SQL
 * làm nên thẻ đó. Dưới thẻ có ✓ / ✗: ✓ đóng dấu đỏ, ✗ thẻ hoá đen. ✓ hết mới chạy được; có ✗ thì "Ask for changes" nổi lên
 * kèm câu mẫu của đúng thẻ sai. "Check SQL ^" = toàn bộ SQL; truy vấn AI viết phải tick ở đó mới duyệt được (backend đòi
 * `confirmed_variants`). Lúc chạy, các thẻ úp xuống chờ dữ liệu; có dữ liệu thì bị rút đi (`Swept`), nhường chỗ card báo cáo.
 */
import { useEffect, useRef, useState } from "react";
import { usePlanDecision } from "@/hooks/mutations";
import type { QueryPlan, TicketView } from "@/lib/contract";
import { english } from "@/lib/ask-back";
import { parseDiff, prettySql } from "@/lib/evidence";
import { cardSql } from "@/lib/card-sql";
import { planCards, sqlGroups, type PlanCard, type SqlGroup } from "@/lib/plan-cards";
import { canApprovePlan, variantQueries } from "@/lib/ticket-selectors";
import { DecisionBar, type Asking, type Decide } from "./decide";
import { InspectCard } from "./inspect";
import { knob } from "./knobs";
import { scene } from "./scene";
import { Sheet, SqlText } from "./sheet";
import { CardFace, Judge, type Verdict } from "./slot";
import s from "./desk.module.css";
import c from "./cards.module.css";

/** Việc Analyst đã làm trên 1 bản kế hoạch: chấm thẻ nào, đã đọc truy vấn AI nào. */
export interface Marks {
  verdicts: Partial<Record<PlanCard["key"], Verdict>>;
  read: string[];
}

export function PlanTable({
  view,
  plan,
  marks,
  onMark,
  onRun,
  decide,
}: {
  view: TicketView;
  plan: QueryPlan;
  marks: Marks;
  onMark: (m: Marks) => void;
  /** Bấm chạy: báo chỗ các thẻ đang nằm. */
  onRun: (cards: DOMRect[]) => void;
  decide: Decide;
}) {
  const send = usePlanDecision(view.ticket.ticket_id);
  const [asking, setAsking] = useState<Asking>(null);
  const [inspect, setInspect] = useState<{ key: PlanCard["key"]; from: DOMRect } | null>(null);
  const [reading, setReading] = useState(false);
  const slots = useRef<HTMLDivElement>(null);
  useTableFelt(slots, planCards(plan).map((x) => marks.verdicts[x.key]));

  const cards = planCards(plan);
  const { verdicts, read } = marks;
  const variants = variantQueries(plan);
  const unread = variants.filter((q) => !read.includes(q.query_id)).length;
  const good = cards.filter((x) => verdicts[x.key] === "ok").length;
  const wrong = cards.filter((x) => verdicts[x.key] === "no");
  const failed = view.ticket.status === "failed";
  const running = decide.busy === "approve";
  const ready = good === cards.length && canApprovePlan(view, plan, new Set(read));
  const problem = failed || plan.status === "too_broad" ? (english(view.error?.message) ?? (failed ? "The data didn’t come through." : "This plan reads too much data.")) : null;

  const judge = (key: PlanCard["key"], v: Verdict) => onMark({ ...marks, verdicts: { ...verdicts, [key]: verdicts[key] === v ? undefined : v } });
  const tick = (id: string, on: boolean) => onMark({ ...marks, read: on ? [...read, id] : read.filter((x) => x !== id) });
  const looked = inspect && cards.find((x) => x.key === inspect.key);
  const status = failed
    ? "Ask for changes to try again."
    : [`${good + wrong.length}/${cards.length} cards checked`, wrong.length && `${wrong.length} wrong`, unread && `${unread} ${unread > 1 ? "queries" : "query"} written by AI to read`].filter(Boolean).join(" · ");

  return (
    <>
      <div className={s.stage}>
        {problem && <p className={s.problem}>{problem}</p>}
        <div ref={slots} className={c.slots} style={{ "--n": cards.length } as React.CSSProperties}>
          {cards.map((x, i) => (
            <div key={x.key} className={c.slotWrap} style={{ "--i": i } as React.CSSProperties}>
              <button
                type="button"
                className={c.slot}
                data-verdict={verdicts[x.key]}
                data-flipped={running || undefined}
                disabled={running}
                aria-label={`${x.label}: ${x.value}. Look closer`}
                onClick={(e) => setInspect({ key: x.key, from: e.currentTarget.getBoundingClientRect() })}
              >
                <CardFace card={x} verdict={verdicts[x.key]} />
                <span className={`${c.back} ${c.drumBack}`} aria-hidden />
              </button>
              <Judge label={x.label} verdict={verdicts[x.key]} disabled={running} onJudge={(v) => judge(x.key, v)} />
            </div>
          ))}
        </div>
        <button type="button" className={s.pull} data-alert={unread > 0 || undefined} onClick={() => setReading(true)}>
          Check SQL ^{unread > 0 && <small>written by AI, read it first</small>}
        </button>
      </div>
      <DecisionBar
        asking={asking}
        setAsking={setAsking}
        mode={wrong.length ? "back" : ready ? "go" : undefined}
        approve={failed ? undefined : "Approve & run"}
        running="Running…"
        status={status}
        chips={(wrong.length ? wrong : cards).flatMap((x) => x.fixes)}
        canApprove={ready}
        decide={decide}
        onApprove={() => {
          onRun([...slots.current!.querySelectorAll(`.${c.slot}`)].map((x) => x.getBoundingClientRect()));
          decide.run("approve", () => send.mutateAsync({ action: "approve", revision: plan.revision, ...(variants.length ? { confirmed_variants: read } : {}) }));
        }}
        onSay={(action, feedback) => decide.run(action, () => send.mutateAsync({ action, revision: plan.revision, feedback }))}
      />
      {looked && inspect && (
        <InspectCard card={looked} sql={cardSql(plan, looked.key)} from={inspect.from} verdict={verdicts[looked.key]} onJudge={(v) => judge(looked.key, v)} onClose={() => setInspect(null)} />
      )}
      {reading && (
        <Sheet title="SQL" onClose={() => setReading(false)}>
          {sqlGroups(plan).map((g) => (
            <Query key={g.id} g={g} read={read.includes(g.id)} onRead={(on) => tick(g.id, on)} />
          ))}
        </Sheet>
      )}
    </>
  );
}

/** Mặt bàn đáp lại từng lần chấm: ✓ → 1 vòng than / sóng từ thẻ đó, ✗ → gỗ quanh thẻ cháy sém, bỏ ✗ hoặc cất ticket thì
 *  lành lại. Vòng ấn giữa bàn bắt lửa theo số thẻ đã ✓. */
function useTableFelt(slots: React.RefObject<HTMLDivElement | null>, verdicts: (Verdict | undefined)[]) {
  const seen = useRef<(Verdict | undefined)[] | null>(null);
  const now = verdicts.join();
  useEffect(() => {
    const box = slots.current!;
    const old = seen.current;
    // Chấm từ lần trước (quay lại ticket): chờ các lá chia xuống xong rồi bàn mới cháy.
    const wait = old ? 0 : knob(box, "--deal-wait") + knob(box, "--deal-ms") + verdicts.length * knob(box, "--deal-gap");
    const t = setTimeout(() => {
      seen.current = verdicts;
      const r = box.getBoundingClientRect();
      verdicts.forEach((v, i) => {
        // Theo bố cục, không theo getBoundingClientRect của thẻ: thẻ đang nhấc / lắc / lật thì khung đo bị lệch.
        const wrap = box.children[i] as HTMLElement;
        const card = wrap.firstElementChild as HTMLElement;
        const x = r.left + wrap.offsetLeft - box.offsetLeft + wrap.offsetWidth / 2;
        const y = r.top + wrap.offsetTop - box.offsetTop + card.offsetHeight / 2;
        scene.scorch(String(i), v === "no", x, y);
        if (old && v && v !== old[i]) scene.pulse(x, y, v === "ok" ? 0.9 : 0.5);
      });
      scene.light(verdicts.filter((v) => v === "ok").length / verdicts.length);
    }, wait);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `now` = nội dung của verdicts
  }, [now]);
  useEffect(() => () => scene.clear(), []);
}

function Query({ g, read, onRead }: { g: SqlGroup; read: boolean; onRead: (on: boolean) => void }) {
  const q = g.queries[0];
  const scanned = g.queries.reduce((sum, x) => sum + x.est_cost.rows_scanned, 0);
  return (
    <section className={s.query}>
      <h3>
        {g.title} {scanned > 0 && <small>reads about {scanned.toLocaleString("en-US")} rows</small>}
      </h3>
      {g.variant && q.variant_reason && <p className={s.why}>{q.variant_reason}</p>}
      <pre className={s.sql}>
        {g.variant && q.diff_from_template ? (
          parseDiff(q.diff_from_template).map((l, i) => (
            <span key={i} data-line={l.type}>
              {l.text}
              {"\n"}
            </span>
          ))
        ) : (
          <SqlText sql={q.sql.includes("\n") ? q.sql : prettySql(q.sql)} />
        )}
      </pre>
      {g.variant && (
        <label className={s.tick}>
          <input type="checkbox" checked={read} onChange={(e) => onRead(e.target.checked)} /> I read this query and it is right.
        </label>
      )}
    </section>
  );
}
