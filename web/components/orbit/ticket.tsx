"use client";
/**
 * Trang 1 ticket, mở từ History sau màn lụa. Chưa Ready → vì sao chưa đi tiếp + chỗ trả lời (`Pending`).
 * t9 = trang 1 ticket Ready (mở từ dòng Ready ở History, sau màn lụa): CHỈ header (câu hỏi) + kệ đĩa (shelf.tsx);
 * mọi số liệu / lời / metadata nằm trong đĩa (Khuê 2026-12-22). result-div (kho "perfect ticket" ở kênh Result của menu-div) làm riêng sau (Khuê 2026-12-22).
 */
import { useMemo } from "react";
import { currentTicket, useTickets } from "@/hooks/tickets";
import { MAX_CLARIFICATIONS } from "@/components/manager/ticketStyles";
import { answersOf, askBack, CAN_ANSWER } from "@/lib/ask-back";
import type { TicketView } from "@/lib/contract";
import { withoutIds } from "@/lib/format";
import { Answer } from "./answer";
import { Shelf } from "./shelf";
import { RollText, STOPPED, rise, stoppedWhy } from "./panels";
import p from "./panels.module.css";
import s from "./ticket.module.css";

/** 1 ticket ở bất kỳ trạng thái nào, mở sau màn lụa từ History. */
export function TicketFocus({ id, onBack }: { id: string; onBack: () => void }) {
  const { data } = useTickets();
  const v = data?.find((x) => x.ticket.ticket_id === currentTicket(id));
  const raw = v?.published_report;
  const report = useMemo(() => raw && withoutIds(raw), [raw]);
  return (
    <div className={`${p.panel} ${s.page}`}>
      <button type="button" className={`${p.back} ${p.roll} ${p.rise}`} style={rise(0)} onClick={onBack}>
        <RollText text="← History" />
      </button>
      {v && (
        <>
          <h2 className={`${p.focusTitle} ${p.rise}`} style={rise(1)}>
            {v.ticket.question}
          </h2>
          {report ? (
            <div className={`${s.body} ${p.rise}`} style={rise(2)}>
              <Shelf report={report} context={v.report_context} />
            </div>
          ) : (
            <Pending v={v} />
          )}
        </>
      )}
    </div>
  );
}

/** Ticket chưa có báo cáo: 1 dòng nói vì sao, câu app hỏi chữ to, chỗ trả lời. Trả lời xong ở lại trang: app hỏi tiếp hoặc
 *  báo ticket đã sang Analyst. */
function Pending({ v }: { v: TicketView }) {
  const { status } = v.ticket;
  const asking = status === "needs_clarification";
  const stopped = STOPPED[status];
  const said = answersOf(v);
  const lead = asking
    ? (v.clarifications?.length ?? 0) >= MAX_CLARIFICATIONS
      ? "This never reached the Analyst. It was still missing:"
      : v.error?.proposal
        ? "Not with the Analyst yet. Is this what you meant?"
        : "Not with the Analyst yet. One thing is missing:"
    : (stopped?.what ?? "Nothing to do for now.");
  const main = asking
    ? (askBack(v.error).ask ?? "One more detail is needed for this one.")
    : stopped
      ? stoppedWhy(v)
      : status === "awaiting_report_review"
        ? "The Analyst is checking the report."
        : "The Analyst is checking the plan.";
  return (
    <div className={`${s.pending} ${p.rise}`} style={rise(2)} aria-live="polite">
      <p className={s.lead}>{lead}</p>
      <p className={s.main}>{main}</p>
      {status === "unsupported" && <p className={s.can}>{CAN_ANSWER}</p>}
      {asking && <Answer view={v} />}
      {said.length > 0 && (
        <div className={s.said}>
          <p>You said</p>
          <ul>
            {said.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
