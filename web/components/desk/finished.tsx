"use client";
/** Đã xong: đúng các card Manager đang thấy (ấn nhỏ nằm trên thẻ ticket), hoặc lý do bị trả về. */
import { useEffect } from "react";
import type { TicketView } from "@/lib/contract";
import { withoutIds } from "@/lib/format";
import { Shelf } from "@/components/orbit/shelf";
import { scene } from "./scene";
import s from "./desk.module.css";

export function Finished({ view, deal, onNext }: { view: TicketView; deal: boolean; onNext?: () => void }) {
  const report = view.published_report;
  const sent = !!report;
  useEffect(() => {
    if (sent) scene.light(1); // đã gửi: mạch vàng đầy
    return () => scene.clear();
  }, [sent]);
  return (
    <>
      <div className={s.stage}>
        {report ? (
          <div className={s.report} data-deal={deal || undefined}>
            <Shelf report={withoutIds(report)} />
          </div>
        ) : (
          <p className={s.reason}>{view.ticket.feedback ?? "No reason was given."}</p>
        )}
      </div>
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
