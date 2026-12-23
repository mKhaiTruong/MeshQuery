"use client";
/**
 * UI Analyst v2 (bản thô, route /analyst): cách chơi của /board, áo của /manager (Khuê 2026-12-23).
 * Trái = cột hẹp của /manager: đồng hồ nhỏ, các hàng chờ, Invert Color. Phải = bàn duyệt: ticket treo ở mép trên, rút 1 thẻ
 * xuống thì kế hoạch (Gate 1) hoặc bản nháp báo cáo (Gate 2) trải ra bàn. Duyệt Gate 1 xong ticket ở lại trên bàn, sang Gate 2.
 * Chưa có animation (kéo thả, thẻ bay, đóng dấu): làm sau khi Khuê duyệt bố cục.
 */
import { useState } from "react";
import { usePlan, useTicket, useTickets } from "@/hooks/tickets";
import { answersOf } from "@/lib/ask-back";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { withoutIds } from "@/lib/format";
import { sortSidebar } from "@/lib/ticket-selectors";
import { OrbitClock } from "@/components/orbit/clock";
import { drumFace } from "@/components/orbit/dongson";
import { NavButton, When } from "@/components/orbit/panels";
import { Shelf } from "@/components/orbit/shelf";
import { useClockFit, useInvert } from "@/components/orbit/shell";
import o from "@/components/orbit/orbit.module.css";
import { PlanTable } from "./plan";
import { ReportTable } from "./report";
import s from "./desk.module.css";

/** Hàng chờ. "Stuck" (chạy lỗi) chỉ hiện khi có ticket. */
const LANES = ["gate1", "gate2", "stuck", "done"] as const;
type Lane = (typeof LANES)[number];
const LANE_LABEL: Record<Lane, string> = { gate1: "Gate 1", gate2: "Gate 2", stuck: "Stuck", done: "Done" };
const EMPTY: Record<Lane, string> = {
  gate1: "No plans to check.",
  gate2: "No reports to check.",
  stuck: "Nothing is stuck.",
  done: "Nothing finished yet.",
};
/** Ticket còn chờ Manager trả lời hoặc ngoài phạm vi không thuộc việc của Analyst → không có hàng. */
const LANE_OF: Partial<Record<TicketStatus, Lane>> = {
  awaiting_plan_approval: "gate1",
  awaiting_report_review: "gate2",
  failed: "stuck",
  published: "done",
  rejected: "done",
};

export function AnalystDesk() {
  const [inverted, toggleInvert] = useInvert();
  const clockRef = useClockFit();
  const { data, isLoading } = useTickets();
  const [lane, setLane] = useState<Lane>("gate1");
  const [picked, setPicked] = useState<string | null>(null);

  const all = data ?? [];
  const inLane = (l: Lane) => all.filter((v) => LANE_OF[v.ticket.status] === l);
  const hanging = lane === "done" ? inLane(lane).sort((a, b) => b.ticket.updated_at.localeCompare(a.ticket.updated_at)) : sortSidebar(inLane(lane));
  const open = (l: Lane) => {
    setLane(l);
    setPicked(null);
  };
  /** Quyết định xong: hàng chờ đi theo ticket, ticket ở lại trên bàn. */
  const follow = (v: TicketView) => setLane(LANE_OF[v.ticket.status] ?? "done");
  const next = [...sortSidebar(inLane("gate1")), ...sortSidebar(inLane("gate2"))].find((v) => v.ticket.ticket_id !== picked);

  return (
    <main className={o.root} data-inverted={inverted} data-open>
      <section className={`${o.frame} ${o.clockFrame}`} aria-label="Queues">
        <div ref={clockRef} className={`${o.clockWrap} ${s.clock}`}>
          <OrbitClock compact />
        </div>
        <nav className={o.navList} aria-label="Queues">
          {LANES.filter((l) => l !== "stuck" || lane === l || inLane(l).length > 0).map((l) => (
            <NavButton key={l} active={lane === l} onClick={() => open(l)} label={`${LANE_LABEL[l]} · ${inLane(l).length}`} />
          ))}
        </nav>
        <button type="button" className={o.invert} aria-pressed={inverted} onClick={toggleInvert}>
          Invert Color
        </button>
      </section>
      <section className={`${o.frame} ${o.chatFrame}`} aria-label="Review table">
        <div className={s.desk}>
          <ol className={s.rail} aria-label={LANE_LABEL[lane]}>
            {hanging.map((v) => (
              <li key={v.ticket.ticket_id} className={s.peg} data-picked={v.ticket.ticket_id === picked}>
                <button type="button" className={s.hang} onClick={() => setPicked(v.ticket.ticket_id)}>
                  <span className={s.hangQ}>{v.ticket.question}</span>
                  <When iso={v.ticket.created_at} />
                </button>
              </li>
            ))}
          </ol>
          {picked ? (
            <OnTable key={picked} id={picked} onDecided={follow} onNext={next && (() => (setLane(LANE_OF[next.ticket.status]!), setPicked(next.ticket.ticket_id)))} />
          ) : (
            <div className={s.idle}>
              <span className={s.slot} aria-hidden />
              <p>{isLoading ? "…" : hanging.length ? "Pull a ticket down to start." : EMPTY[lane]}</p>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

/** 1 ticket trên bàn: câu hỏi, rồi phần việc theo trạng thái. */
function OnTable({ id, onDecided, onNext }: { id: string; onDecided: (v: TicketView) => void; onNext?: () => void }) {
  const { data: v } = useTicket(id);
  const status = v?.ticket.status;
  const planning = status === "awaiting_plan_approval" || status === "failed";
  const planQ = usePlan(id, planning);
  if (!v) return <div className={s.idle}>…</div>;
  const said = answersOf(v).join(" · ");
  const version = planQ.data?.revision ?? 1;
  return (
    <div className={s.table}>
      <header className={s.head}>
        <p className={s.from}>
          {v.ticket.created_by} · <When iso={v.ticket.created_at} />
          {planning && version > 1 && ` · version ${version}`}
        </p>
        <h2 className={s.question}>{v.ticket.question}</h2>
        {said && <p className={s.said}>↳ {said}</p>}
      </header>
      {planning ? (
        planQ.data ? (
          <PlanTable key={planQ.data.revision} view={v} plan={planQ.data} onDecided={onDecided} />
        ) : (
          <p className={s.note}>{planQ.isError ? (planQ.error instanceof Error && planQ.error.message) || "The plan didn’t load." : "…"}</p>
        )
      ) : status === "awaiting_report_review" ? (
        v.draft_report ? (
          <ReportTable key={`${v.draft_report.report_id}-${v.draft_report.revision ?? 1}`} view={v} draft={v.draft_report} onDecided={onDecided} />
        ) : (
          <p className={s.note}>You don’t have access to every source in this report.</p>
        )
      ) : (
        <Finished v={v} onNext={onNext} />
      )}
    </div>
  );
}

const DRUM_PX = 150;
const DRUM = { "--drum": drumFace(DRUM_PX) } as React.CSSProperties;

/** Đã xong: đúng trang Manager đang thấy + dấu trống đồng; bị trả về thì hiện lý do. */
function Finished({ v, onNext }: { v: TicketView; onNext?: () => void }) {
  const report = v.published_report;
  return (
    <>
      {report ? (
        <>
          <span className={s.stamp} style={DRUM} aria-hidden />
          <div className={s.report}>
            <Shelf report={withoutIds(report)} />
          </div>
        </>
      ) : (
        <p className={s.reason}>{v.ticket.feedback ?? "No reason was given."}</p>
      )}
      <footer className={s.bar}>
        <p className={s.status}>{report ? `Sent to the Manager by ${report.approved_by}.` : "Sent back to the Manager."}</p>
        {onNext && (
          <button type="button" className={s.act} onClick={onNext}>
            Next ticket
          </button>
        )}
      </footer>
    </>
  );
}
