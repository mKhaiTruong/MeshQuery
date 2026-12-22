"use client";
/**
 * Trang 1 ticket Ready (mở từ dòng Ready ở History, sau màn lụa): thẻ số + lời tóm tắt + mọi biểu đồ + nguồn
 * (report.tsx, mode "full"). result-div (kho "perfect ticket" ở kênh Result của menu-div) làm riêng sau (Khuê 2026-12-22).
 */
import { useTickets } from "@/hooks/tickets";
import { ReportView } from "./report";
import { RollText, When, rise } from "./panels";
import p from "./panels.module.css";
import s from "./ticket.module.css";

/** 1 ticket Ready, mở sau màn lụa từ History. */
export function TicketFocus({ id, onBack }: { id: string; onBack: () => void }) {
  const { data } = useTickets();
  const v = data?.find((x) => x.ticket.ticket_id === id);
  const report = v?.published_report;
  return (
    <div className={p.panel}>
      <button type="button" className={`${p.back} ${p.roll} ${p.rise}`} style={rise(0)} onClick={onBack}>
        <RollText text="← History" />
      </button>
      {v && (
        <>
          <h2 className={`${p.focusTitle} ${p.rise}`} style={rise(1)}>
            {v.ticket.question}
          </h2>
          {report && (
            <p className={`${s.stamp} ${p.rise}`} style={rise(2)}>
              <When iso={report.published_at} /> · approved by {report.approved_by}
            </p>
          )}
          <div className={`${s.body} ${p.rise}`} style={rise(3)}>
            {report ? <ReportView report={report} mode="full" /> : <p className={p.empty}>This report is not ready yet.</p>}
          </div>
        </>
      )}
    </div>
  );
}
