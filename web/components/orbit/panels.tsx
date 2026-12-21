"use client";
/**
 * Nội dung các lớp mở từ cột trái khi OPEN: History (mọi câu đã hỏi), Gates (ticket đang ở cổng nào), Reports (báo cáo đã có).
 * Mỗi mục có `--i` → hiện dần lần lượt sau khi màn lụa đi qua (panels.module.css `.rise`). Dữ liệu: `useTickets` (mock mặc định).
 */
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { useDeleteTicket } from "@/hooks/mutations";
import { useTickets } from "@/hooks/tickets";
import type { TicketStatus, TicketView } from "@/lib/contract";
import s from "./panels.module.css";

export type PanelView = "history" | "gates" | "reports";

export const PANEL_TITLE: Record<PanelView, string> = { history: "History", gates: "Gates", reports: "Reports" };

const STATUS_TEXT: Record<TicketStatus, string> = {
  needs_clarification: "Waiting for your answer",
  unsupported: "Out of scope",
  awaiting_plan_approval: "Gate 1 · Analyst reviews the plan",
  awaiting_report_review: "Gate 2 · Analyst reviews the report",
  published: "Report ready",
  rejected: "Sent back",
  failed: "Data source error",
};

export function Panel({ view }: { view: PanelView }) {
  const { data, isLoading } = useTickets();
  const all = [...(data ?? [])].sort((a, b) => Date.parse(b.ticket.created_at) - Date.parse(a.ticket.created_at));
  const rows =
    view === "history"
      ? all
      : view === "gates"
        ? all.filter((v) => GATE_STEP[v.ticket.status] !== undefined)
        : all.filter((v) => v.ticket.status === "published");
  return (
    <div className={s.panel}>
      <h2 className={`${s.title} ${s.rise}`} style={rise(0)}>
        {PANEL_TITLE[view]} <span className={s.count}>{isLoading ? "…" : rows.length}</span>
      </h2>
      {!isLoading && rows.length === 0 && (
        <p className={`${s.empty} ${s.rise}`} style={rise(1)}>
          {EMPTY[view]}
        </p>
      )}
      <ol className={s.list}>
        {rows.map((v, i) => (
          <li key={v.ticket.ticket_id} className={`${s.item} ${s.rise}`} style={rise(i + 1)}>
            {view === "history" && <HistoryRow v={v} />}
            {view === "gates" && <GateRow v={v} />}
            {view === "reports" && <ReportRow v={v} />}
          </li>
        ))}
      </ol>
    </div>
  );
}

const EMPTY: Record<PanelView, string> = {
  history: "No questions yet.",
  gates: "Nothing has reached an analyst yet.",
  reports: "No reports yet.",
};

const rise = (i: number) => ({ "--i": Math.min(i, 12) }) as CSSProperties; // tối đa 12 nhịp, danh sách dài không phải chờ lâu

function When({ iso }: { iso: string }) {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <time className={s.when} dateTime={iso}>
      {p(d.getHours())}:{p(d.getMinutes())} · {p(d.getMonth() + 1)}/{p(d.getDate())}
    </time>
  );
}

const DISARM_MS = 4000; // bấm dấu gạch chéo ngược rồi bỏ đó → tự thu "remove?" lại

/** Xoá ticket: bấm dấu gạch chéo ngược → "remove?" trồi từ dưới lên → bấm "remove?" mới xoá (Khuê chốt: không dùng dấu X, không popup). */
function RemoveTicket({ v }: { v: TicketView }) {
  const del = useDeleteTicket();
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const id = window.setTimeout(() => setArmed(false), DISARM_MS);
    return () => window.clearTimeout(id);
  }, [armed]);
  return (
    <span className={s.remove} data-armed={armed} onMouseLeave={() => setArmed(false)}>
      <button type="button" className={s.slash} aria-label="Remove this question" aria-expanded={armed} onClick={() => setArmed(true)}>
        {"\\"}
      </button>
      <span className={s.confirmBox}>
        <button
          type="button"
          className={`${s.confirm} ${s.roll}`}
          aria-label="Confirm remove"
          tabIndex={armed ? 0 : -1}
          disabled={del.isPending}
          onClick={() => del.mutate(v.ticket.ticket_id)}
        >
          <RollText text="remove?" />
        </button>
      </span>
    </span>
  );
}

function HistoryRow({ v }: { v: TicketView }) {
  return (
    <>
      <RemoveTicket v={v} />
      <p className={s.question}>{v.ticket.question}</p>
      <p className={s.meta}>
        <When iso={v.ticket.created_at} />
        <span data-status={v.ticket.status}>{STATUS_TEXT[v.ticket.status]}</span>
      </p>
    </>
  );
}

/** Bước hiện tại trên đường Gửi → Gate 1 → Gate 2 → Báo cáo (chỉ ticket đã tới tay Analyst). */
const GATE_STEP: Partial<Record<TicketStatus, number>> = {
  awaiting_plan_approval: 1,
  awaiting_report_review: 2,
  published: 3,
  rejected: -1,
};
const STEPS = ["Sent", "Gate 1 · plan", "Gate 2 · report", "Report"];

function GateRow({ v }: { v: TicketView }) {
  const step = GATE_STEP[v.ticket.status] ?? 0;
  return (
    <>
      <p className={s.question}>{v.ticket.question}</p>
      {step < 0 ? (
        <p className={s.meta}>
          <When iso={v.ticket.updated_at} />
          <span data-status="rejected">Sent back{v.ticket.feedback ? `: ${v.ticket.feedback}` : ""}</span>
        </p>
      ) : (
        <ol className={s.track} aria-label={`Now at: ${STEPS[step]}`}>
          {STEPS.map((label, i) => (
            <li key={label} data-step={i < step || step === 3 ? "done" : i === step ? "now" : "todo"}>
              {label}
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

function ReportRow({ v }: { v: TicketView }) {
  const r = v.published_report;
  return (
    <>
      <p className={s.question}>{v.ticket.question}</p>
      {r?.summary_text && <p className={s.summary}>{r.summary_text}</p>}
      <p className={s.meta}>
        <When iso={r?.published_at ?? v.ticket.updated_at} />
        {r?.approved_by && <span>Approved by {r.approved_by}</span>}
      </p>
    </>
  );
}

/** Chữ lăn xoắn khi hover vào phần tử cha có class `s.roll`: từng chữ là khối 2 mặt lăn lên quanh trục ngang,
 * lệch pha nhau nên cả chữ xoắn như dải băng. Dùng chung cho tab cột trái và "remove?". */
function RollText({ text }: { text: string }) {
  return [...text].map((c, i) => {
    const ch = c === " " ? "\u00a0" : c;
    return (
      <span key={i} className={s.char} data-c={ch} style={{ "--i": i } as CSSProperties} aria-hidden>
        {ch}
      </span>
    );
  });
}

/** Tab trong cột trái: chữ nhỏ, gọn, hover lăn xoắn. */
export function NavButton({ active, onClick, label }: { active: boolean; onClick: () => void; label: string }) {
  return (
    <button type="button" className={`${s.nav} ${s.roll}`} aria-current={active ? "page" : undefined} aria-label={label} onClick={onClick}>
      <RollText text={label} />
    </button>
  );
}
