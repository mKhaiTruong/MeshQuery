"use client";
/**
 * Nội dung chat-div ngoài Chat (gọn lại 2026-12-22, Khuê: chuẩn chỉ chỉ cần Chat + History):
 * - History: mọi câu đã hỏi, mỗi dòng nói rõ đang ở đâu (4 chấm Sent → Gate 1 → Gate 2 → Ready) hoặc vì sao dừng
 *   (Waiting for you / Unsupported). "Waiting for you" luôn nổi lên đầu.
 *   Manager đã trả lời gì khi app hỏi lại thì ghi ngay dưới câu hỏi. Ready có mặt trống đồng (dongson.ts).
 * - Bấm dòng nào cũng "hạ màn" (màn lụa, silk.tsx) sang trang ticket đó (ticket.tsx) để xem kỹ.
 * Mỗi mục có `--i` → hiện dần lần lượt sau khi màn lụa đi qua (panels.module.css `.rise`). Dữ liệu: `useTickets` (mock mặc định).
 */
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { useDeleteTicket } from "@/hooks/mutations";
import { useTickets } from "@/hooks/tickets";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { answersOf, askBack, english } from "@/lib/ask-back";
import { analystNote, sentence } from "@/lib/report-scope";
import { drumFace } from "./dongson";
import s from "./panels.module.css";

/** Nhãn trạng thái ngắn. */
const STATUS_TEXT: Record<TicketStatus, string> = {
  needs_clarification: "Waiting for you",
  unsupported: "Unsupported",
  awaiting_plan_approval: "Gate 1 · plan",
  awaiting_report_review: "Gate 2 · report",
  published: "Ready",
  rejected: "Unsupported",
  failed: "Unsupported",
};
/** 3 kiểu dừng dùng chung nhãn "Unsupported" (Khuê 2026-12-23); trang ticket mới nói là kiểu nào, vì sao. */
export const STOPPED: Partial<Record<TicketStatus, { what: string; why: string }>> = {
  unsupported: { what: "Out of scope.", why: "MeshQuery can’t answer this from the marketing and sales data it has." },
  rejected: { what: "Sent back by the Analyst.", why: "No reason was given." },
  failed: { what: "Something went wrong.", why: "The data didn’t come through. The Analyst can still fix this and run it again." },
};
export const stoppedWhy = ({ ticket: t, error }: TicketView) =>
  (t.status === "rejected" ? t.feedback : english(error?.message)) || STOPPED[t.status]?.why || "";
/** Bước trên đường Sent → Gate 1 → Gate 2 → Ready (chỉ ticket đang đi / đã tới đích; dừng giữa đường thì ghi lý do). */
const STEP: Partial<Record<TicketStatus, number>> = { awaiting_plan_approval: 1, awaiting_report_review: 2, published: 3 };
const STEPS = ["Sent", "Gate 1", "Gate 2", "Ready"];

const QUICK_MS = 2000; // bấm lần 2 trong chừng này = xoá nhanh (có "restore?"); chậm hơn: "\" = tắt, "remove?" = xoá luôn
const UNDO_MS = 5000; // xoá nhanh: "restore?" ở lại chừng này rồi mới xoá thật

const SPIN_UP_MS = 500; // bấm dòng Ready: mặt trống quay nhanh dần chừng này rồi mới hạ màn, quay tiếp tới khi màn che hết (= spinUp)

const byNewest = (a: TicketView, b: TicketView) => Date.parse(b.ticket.created_at) - Date.parse(a.ticket.created_at);
const waiting = (v: TicketView) => v.ticket.status === "needs_clarification";

export function History({ onOpen }: { onOpen: (id: string) => void }) {
  const { data, isLoading } = useTickets();
  // Xoá (Khuê 2026-12-22): dòng bị xoá co lại tại chỗ (hidden). Xoá nhanh → chờ UNDO_MS, "restore?" trồi từ đáy lên;
  // khôi phục = dòng nở lại, đẩy các dòng dưới xuống. Rời panel lúc còn chờ → xoá thật luôn.
  const del = useDeleteTicket();
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const [undoId, setUndoId] = useState<string | null>(null);
  const undoRef = useRef<{ id: string; timer: number } | null>(null);
  const setGone = (id: string, gone: boolean) =>
    setHidden((h) => {
      const n = new Set(h);
      if (gone) n.add(id);
      else n.delete(id);
      return n;
    });
  const commit = (id: string) => del.mutate(id, { onError: () => setGone(id, false) });
  const flushUndo = () => {
    const u = undoRef.current;
    if (!u) return;
    window.clearTimeout(u.timer);
    undoRef.current = null;
    commit(u.id);
  };
  const removeNow = (id: string) => {
    setGone(id, true);
    commit(id);
  };
  const removeQuick = (id: string) => {
    flushUndo(); // đang chờ 1 dòng khác → dòng đó xoá thật luôn, chỉ khôi phục được dòng mới nhất
    setGone(id, true);
    setUndoId(id);
    const timer = window.setTimeout(() => {
      undoRef.current = null;
      setUndoId(null);
      commit(id);
    }, UNDO_MS);
    undoRef.current = { id, timer };
  };
  const restore = () => {
    const u = undoRef.current;
    if (!u) return;
    window.clearTimeout(u.timer);
    undoRef.current = null;
    setUndoId(null);
    setGone(u.id, false);
  };
  const flushRef = useRef(flushUndo);
  flushRef.current = flushUndo;
  useEffect(() => () => flushRef.current(), []);

  // Câu đang chờ Manager trả lời lên đầu, còn lại mới nhất trước. Vừa trả lời xong thì dòng đứng yên tại chỗ tới khi rời
  // History (nhảy xuống ngay lúc bấm thì mất dấu).
  const onTop = useRef(new Set<string>());
  data?.filter(waiting).forEach((v) => onTop.current.add(v.ticket.ticket_id));
  const top = (v: TicketView) => Number(onTop.current.has(v.ticket.ticket_id));
  const rows = [...(data ?? [])].sort((a, b) => top(b) - top(a) || byNewest(a, b));
  return (
    <>
      <div className={s.panel}>
        <h2 className={`${s.title} ${s.rise}`} style={rise(0)}>
          History <span className={s.count}>{isLoading ? "…" : rows.length}</span>
        </h2>
        {!isLoading && rows.length === 0 && (
          <p className={`${s.empty} ${s.rise}`} style={rise(1)}>
            No questions yet.
          </p>
        )}
        <ol className={s.list}>
          {rows.map((v, i) => {
            const id = v.ticket.ticket_id;
            return (
              <li key={id} className={`${s.item} ${s.rise}`} style={rise(i + 1)} data-gone={hidden.has(id)} data-status={v.ticket.status}>
                <HistoryRow v={v} onOpen={() => onOpen(id)} onRemove={() => removeNow(id)} onQuick={() => removeQuick(id)} />
              </li>
            );
          })}
        </ol>
      </div>
      {/* Xoá nhanh: "restore?" trồi lên từ đáy history-div, vạch dưới chạy hết trong UNDO_MS. */}
      <div className={s.undo} data-show={undoId !== null} aria-live="polite">
        <button type="button" className={`${s.undoBtn} ${s.roll}`} tabIndex={undoId ? 0 : -1} onClick={restore}>
          <RollText text="restore?" />
        </button>
        {undoId && <span key={undoId} className={s.undoBar} />}
      </div>
    </>
  );
}

export const rise = (i: number) => ({ "--i": Math.min(i, 12) }) as CSSProperties; // tối đa 12 nhịp, danh sách dài không phải chờ lâu

export function When({ iso }: { iso: string }) {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <time className={s.when} dateTime={iso}>
      {p(d.getHours())}:{p(d.getMinutes())} · {p(d.getMonth() + 1)}/{p(d.getDate())}
    </time>
  );
}

/** Xoá ticket (Khuê chốt: không dùng dấu X, không popup): bấm "\" → "\" và mặt trống trượt sang trái, "remove?" trồi lên
 *  bên phải "\", tức là ngay dưới con trỏ. Vì vậy bấm lần 2 trong QUICK_MS, trúng nút nào cũng là xoá nhanh (có
 *  "restore?"): bấm đúp không bao giờ mất hẳn ticket. Sau QUICK_MS: "\" = tắt, "remove?" = xoá. Rời chuột không tắt. */
function RemoveTicket({ onRemove, onQuick }: { onRemove: () => void; onQuick: () => void }) {
  const [armedAt, setArmedAt] = useState<number | null>(null);
  const armed = armedAt !== null;
  const second = (late?: () => void) => {
    setArmedAt(null);
    if (performance.now() - armedAt! < QUICK_MS) onQuick();
    else late?.();
  };
  return (
    <span className={s.remove} data-armed={armed}>
      <button type="button" className={s.slash} aria-label="Remove this question" aria-expanded={armed} onClick={() => (armed ? second() : setArmedAt(performance.now()))}>
        {"\\"}
      </button>
      <span className={s.confirmBox}>
        <button
          type="button"
          className={`${s.confirm} ${s.roll}`}
          aria-label="Confirm remove"
          tabIndex={armed ? 0 : -1}
          onClick={() => armed && second(onRemove)}
        >
          <RollText text="remove?" />
        </button>
      </span>
    </span>
  );
}

function HistoryRow({ v, onOpen, onRemove, onQuick }: { v: TicketView; onOpen: () => void; onRemove: () => void; onQuick: () => void }) {
  const t = v.ticket;
  const ready = t.status === "published";
  const asking = waiting(v);
  const step = STEP[t.status];
  const question = asking ? askBack(v.error).ask : null;
  const said = answersOf(v).join(" · ");
  const changed = ready && sentence([analystNote(v.report_context)]);
  const reduced = useReducedMotion();
  const [spinning, setSpinning] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const open = () => {
    if (!ready || reduced) return onOpen();
    if (spinning) return;
    setSpinning(true);
    timer.current = window.setTimeout(onOpen, SPIN_UP_MS);
  };
  const onKeyDown = (e: KeyboardEvent) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open());
  return (
    <>
      {ready && <DrumFace spinning={spinning} />}
      <RemoveTicket onRemove={onRemove} onQuick={onQuick} />
      <div className={s.body}>
        <div className={s.head} role="button" tabIndex={0} onClick={open} onKeyDown={onKeyDown}>
          <p className={s.question}>{t.question}</p>
          {said && (
            <p className={s.said}>
              <span className="sr-only">You answered: </span>
              <span aria-hidden>↳ </span>
              {said}
            </p>
          )}
          {changed && <p className={`${s.said} ${s.changed}`}>{changed}</p>}
          <div className={s.meta}>
            <When iso={t.created_at} />
            {step !== undefined && <Track step={step} />}
            <span className={s.status} data-status={t.status}>
              {asking ? <Letters text={STATUS_TEXT[t.status]} className={s.hop} /> : STATUS_TEXT[t.status]}
            </span>
            {question && (
              <span className={s.reason}>
                <Letters text={question} className={s.key} />
              </span>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

/** Dấu riêng của ticket Ready: mặt trống đồng bên phải, bị 2 mép dòng cắt ngang. Đứng yên, chỉ quay khi mở ticket. */
const DRUM_PX = 200; // = --drum-px trong panels.module.css
const DRUM = { "--drum": drumFace(DRUM_PX) } as CSSProperties;
function DrumFace({ spinning }: { spinning: boolean }) {
  return (
    <span className={s.dongson} data-spinning={spinning} aria-hidden>
      <span className={s.drumFace} style={DRUM} />
    </span>
  );
}

/** Tách từng chữ để chạy animation lệch pha (`--i`); trình đọc màn hình vẫn nghe nguyên câu. */
function Letters({ text, className }: { text: string; className: string }) {
  return (
    <>
      <span className="sr-only">{text}</span>
      <span aria-hidden>
        {[...text.normalize("NFC")].map((c, i) => (
          <span key={i} className={className} style={{ "--i": i } as CSSProperties}>
            {c}
          </span>
        ))}
      </span>
    </>
  );
}

/** 4 chấm Sent → Gate 1 → Gate 2 → Ready: đã qua = đặc, đang ở = đặc + vòng sáng, chưa tới = rỗng. */
function Track({ step }: { step: number }) {
  return (
    <ol className={s.track} aria-label={`Now at: ${STEPS[step]}`}>
      {STEPS.map((label, i) => (
        <li key={label} title={label} data-step={i < step || step === 3 ? "done" : i === step ? "now" : "todo"} />
      ))}
    </ol>
  );
}

/** Chữ lăn xoắn khi hover vào phần tử cha có class `s.roll`: từng chữ là khối 2 mặt lăn lên quanh trục ngang,
 * lệch pha nhau nên cả chữ xoắn như dải băng. Dùng chung cho tab cột trái và "remove?". */
export function RollText({ text }: { text: string }) {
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
