"use client";
/**
 * result-div (Khuê 2026-12-22): kho các "perfect ticket" = báo cáo đã Ready.
 * - ResultList: mọi ticket Ready, mới nhất trước; mỗi dòng = câu hỏi + câu đầu của lời tóm tắt + ngày. Bấm → hạ màn.
 * - TicketFocus: 1 ticket, đủ cả thẻ số + lời tóm tắt + mọi biểu đồ + nguồn (report.tsx, mode "full").
 * History vẫn là nhật ký mọi câu (đang chạy, bị dừng, Ready); Result chỉ giữ thứ đã xong để đọc lại.
 */
import type { KeyboardEvent } from "react";
import { useTickets } from "@/hooks/tickets";
import { splitSentences } from "@/hooks/useReportReader";
import { formatSummaryMoney } from "@/lib/format";
import type { TicketView } from "@/lib/contract";
import { ReportView } from "./report";
import { RollText, When, rise } from "./panels";
import p from "./panels.module.css";
import s from "./result.module.css";

const byNewest = (a: TicketView, b: TicketView) =>
  Date.parse(b.published_report?.published_at ?? b.ticket.updated_at) - Date.parse(a.published_report?.published_at ?? a.ticket.updated_at);

export function ResultList({ onOpen }: { onOpen: (id: string) => void }) {
  const { data, isLoading } = useTickets();
  const rows = (data ?? []).filter((v) => v.ticket.status === "published" && v.published_report).sort(byNewest);
  return (
    <div className={p.panel}>
      <h2 className={`${p.title} ${p.rise}`} style={rise(0)}>
        Result <span className={p.count}>{isLoading ? "…" : rows.length}</span>
      </h2>
      {!isLoading && rows.length === 0 && (
        <p className={`${p.empty} ${p.rise}`} style={rise(1)}>
          No finished reports yet.
        </p>
      )}
      <ol className={p.list}>
        {rows.map((v, i) => {
          const id = v.ticket.ticket_id;
          const open = () => onOpen(id);
          return (
            <li key={id} className={`${p.item} ${p.rise}`} style={rise(i + 1)}>
              <div
                className={s.row}
                role="button"
                tabIndex={0}
                onClick={open}
                onKeyDown={(e: KeyboardEvent) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open())}
              >
                <p className={p.question}>{v.ticket.question}</p>
                <p className={s.headline}>{formatSummaryMoney(splitSentences(v.published_report!.summary_text)[0] ?? "")}</p>
                <div className={p.meta}>
                  <When iso={v.published_report!.published_at} />
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** 1 ticket Ready, mở sau màn lụa (từ Result, History hoặc "Result →" trong chat). `back`: nơi quay về. */
export function TicketFocus({ id, back, onBack }: { id: string; back: string; onBack: () => void }) {
  const { data } = useTickets();
  const v = data?.find((x) => x.ticket.ticket_id === id);
  const report = v?.published_report;
  return (
    <div className={p.panel}>
      <button type="button" className={`${p.back} ${p.roll} ${p.rise}`} style={rise(0)} onClick={onBack}>
        <RollText text={`← ${back}`} />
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
