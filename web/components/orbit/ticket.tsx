"use client";
/**
 * t9 = trang 1 ticket Ready (mở từ dòng Ready ở History, sau màn lụa): CHỈ header (câu hỏi) + kệ đĩa (shelf.tsx);
 * mọi số liệu / lời / metadata nằm trong đĩa (Khuê 2026-12-22). result-div (kho "perfect ticket" ở kênh Result của menu-div) làm riêng sau (Khuê 2026-12-22).
 */
import { useTickets } from "@/hooks/tickets";
import { Shelf } from "./shelf";
import { RollText, rise } from "./panels";
import p from "./panels.module.css";
import s from "./ticket.module.css";

/** 1 ticket Ready, mở sau màn lụa từ History. */
export function TicketFocus({ id, onBack }: { id: string; onBack: () => void }) {
  const { data } = useTickets();
  const v = data?.find((x) => x.ticket.ticket_id === id);
  const report = v?.published_report;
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
          <div className={`${s.body} ${p.rise}`} style={rise(2)}>
            {report ? <Shelf report={report} /> : <p className={p.empty}>This report is not ready yet.</p>}
          </div>
        </>
      )}
    </div>
  );
}
