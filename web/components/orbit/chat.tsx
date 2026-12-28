"use client";
/**
 * Chat tối giản của Manager: 1 ô hỏi ở đáy, các lượt hỏi của phiên này ở trên.
 * - Lượt mới đẩy lượt cũ trôi lên, cuộn lên vẫn xem lại được (Khuê 2026-12-23: "chat cũ biến mất, looks weird"). Tải lại
 *   trang thì bắt đầu trống: xem lại lâu dài là việc của History.
 * - App hỏi lại → trả lời ngay dưới câu hỏi (answer.tsx); ô hỏi lớn ở đáy luôn là câu mới.
 * - App hỏi lại / từ chối / gửi hỏng → ô hỏi đang trống hiện mờ câu app hiểu, Tab để đưa vào ô rồi sửa. Gửi đi là câu mới; câu đang chờ
 *   trả lời thì bỏ (nối câu đã sửa vào câu cũ ra kế hoạch sai: poc/2026-12-28-tab-sentence).
 * - Mọi lần đổi trạng thái (đang đọc → Gate 1 → Gate 2 → báo cáo) đều chuyển êm: lời cũ tan, lời mới hiện dần (Morph).
 */
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { ArrowUp, Waypoints } from "lucide-react";
import { currentTicket, useTicket } from "@/hooks/tickets";
import { useCreateTicket, useDeleteTicket } from "@/hooks/mutations";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { QUESTION_MAX, type TicketView } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { askBack, CAN_ANSWER, english, sentenceBack } from "@/lib/ask-back";
import { Answer } from "./answer";
import { stoppedWhy } from "./panels";
import { ReportView } from "./report";
import s from "./orbit.module.css";

const PUSH_MS = 620; // lượt mới / lời dài hơn đẩy phần trên trôi lên
const PUSH_EASE = "cubic-bezier(0.22, 1, 0.36, 1)";
const NEAR_BOTTOM = 80; // px: đang đọc lại lượt cũ (xa đáy hơn mức này) thì không kéo xuống
const MORPH_OUT_MS = 260; // = morphOut trong orbit.module.css

type Turn = { key: number; question: string; view?: TicketView; error?: unknown; rewritten?: boolean };
const idOf = (t: Turn | undefined) => t?.view?.ticket.ticket_id ?? "";

export function Chat() {
  const create = useCreateTicket({ toast: false }); // câu trả lời đã nằm trong khung chat
  const drop = useDeleteTicket();
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [editing, setEditing] = useState<number | null>(null); // lượt có câu đang được viết lại (sau Tab)
  const last = turns.at(-1);
  const { data: live } = useTicket(idOf(last));
  const back = last?.error ? last.question : sentenceBack(live ?? last?.view); // gửi hỏng: đưa lại nguyên câu, khỏi gõ lại
  const input = useRef<HTMLTextAreaElement>(null);
  const { box, thread, toBottom } = usePushUp();

  // Ô hỏi tự cao theo nội dung (tối đa ~6 dòng, còn lại cuộn).
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text, back]);

  const write = (next: string) => {
    setText(next);
    if (!next) setEditing(null); // xoá sạch = thôi không sửa câu đó nữa
  };
  const takeBack = () => {
    const el = input.current;
    if (!el || !back || !last) return;
    setText(back);
    setEditing(last.key);
    el.focus();
    requestAnimationFrame(() => el.setSelectionRange(back.length, back.length));
  };

  const send = (e?: FormEvent) => {
    e?.preventDefault();
    const question = text.trim();
    if (!question || create.isPending) return;
    const key = turns.length;
    const patch = (k: number, got: Partial<Turn>) => setTurns((all) => all.map((t) => (t.key === k ? { ...t, ...got } : t)));
    const settle = (got: Partial<Turn>) => patch(key, got);
    // Chỉ bỏ câu còn chờ trả lời; câu bị từ chối đã xong, ở lại History.
    const old = editing !== null && last?.key === editing && (live ?? last.view)?.ticket.status === "needs_clarification" ? last : undefined;
    toBottom();
    setTurns((all) => [...all.map((t) => (t.key === old?.key ? { ...t, rewritten: true } : t)), { key, question }]);
    write("");
    // mutateAsync: promise luôn về (callback của mutate() có lúc không chạy).
    create
      .mutateAsync({ question })
      .then((view) => {
        settle({ view });
        if (old && view.ticket.ticket_id !== currentTicket(idOf(old))) drop.mutate(currentTicket(idOf(old)));
      })
      .catch((error: unknown) => {
        settle({ error });
        if (old) patch(old.key, { rewritten: false }); // câu mới chưa tới nơi: câu cũ trả lời tiếp được
      });
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey && !text && back) {
      e.preventDefault();
      takeBack();
    }
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e);
  };

  return (
    <div className={s.chat}>
      <div ref={box} className={s.exchange}>
        <div ref={thread} className={s.thread} aria-live="polite">
          {turns.map((t) => (
            <div key={t.key} className={s.turn}>
              <p className={`${s.bubble} ${s.mine}`}>{t.question}</p>
              <Reply turn={t} />
            </div>
          ))}
        </div>
      </div>
      <form className={s.ask} onSubmit={send}>
        <textarea
          ref={input}
          className={s.input}
          data-back={(!text && !!back) || undefined}
          rows={1}
          value={text}
          maxLength={QUESTION_MAX}
          placeholder={back ?? "Ask about spend, revenue, ROAS…"}
          aria-label="Question"
          onChange={(e) => write(e.target.value)}
          onKeyDown={onKey}
        />
        {!text && back && (
          <button type="button" className={s.tab} tabIndex={-1} aria-label={`Edit “${back}”`} onClick={takeBack}>
            Tab
          </button>
        )}
        <button type="submit" className={s.send} disabled={!text.trim() || create.isPending} aria-label="Send">
          <ArrowUp size={22} strokeWidth={2.4} />
        </button>
      </form>
    </div>
  );
}

/** Nội dung bám đáy; cao lên bao nhiêu thì cả khối trượt lên bấy nhiêu thay vì nhảy (ResizeObserver báo trước khi vẽ
 *  → đặt lệch xuống rồi thả về 0). Đang cuộn lên đọc lượt cũ thì đứng yên. */
function usePushUp() {
  const reduced = useReducedMotion();
  const calm = useRef(reduced);
  calm.current = reduced;
  const box = useRef<HTMLDivElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  useLayoutEffect(() => {
    const [b, t] = [box.current, thread.current];
    if (!b || !t) return;
    let height = t.offsetHeight;
    let push: Animation | undefined;
    // offsetHeight không tính transform → không bị chính animation làm lệch.
    const fromBottom = () => t.offsetHeight + parseFloat(getComputedStyle(b).paddingBottom) - b.clientHeight - b.scrollTop;
    const onScroll = () => (stick.current = fromBottom() < NEAR_BOTTOM);
    const seen = new ResizeObserver(() => {
      const grown = t.offsetHeight - height;
      height = t.offsetHeight;
      if (!stick.current) return;
      const offset = new DOMMatrixReadOnly(getComputedStyle(t).transform).m42 + grown; // đang trượt dở thì nối tiếp
      push?.cancel();
      b.scrollTop = b.scrollHeight;
      if (!calm.current && offset) push = t.animate({ transform: [`translateY(${offset}px)`, "none"] }, { duration: PUSH_MS, easing: PUSH_EASE });
    });
    seen.observe(t);
    seen.observe(b);
    b.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      seen.disconnect();
      push?.cancel();
      b.removeEventListener("scroll", onScroll);
    };
  }, []);

  return { box, thread, toBottom: () => void (stick.current = true) };
}

/** Lời của app cho 1 lượt: dấu logo đứng yên, phần lời đổi theo trạng thái. Tự cập nhật khi Analyst duyệt (useTicket poll
 *  tới khi ticket xong): Gate 1 / Gate 2 / báo cáo về thẳng chỗ đã hỏi (Khuê 2026-12-22). Bản đầy đủ mở từ History. */
function Reply({ turn }: { turn: Turn }) {
  const { data } = useTicket(turn.rewritten ? "" : idOf(turn)); // viết lại rồi thì ticket cũ không còn để hỏi
  const { k, status, body } = lineOf(turn, data ?? turn.view);
  return (
    <div className={s.reply} data-status={status}>
      <span className={s.mark} aria-hidden>
        <Waypoints size={15} strokeWidth={2.4} />
      </span>
      <Morph k={k}>{body}</Morph>
    </div>
  );
}

/** Lời đang hiện: `k` đổi = lời khác hẳn → Morph chuyển cảnh. */
function lineOf({ error, rewritten }: Turn, v: TicketView | undefined): { k: string; status: string; body: ReactNode } {
  if (rewritten) return { k: "rewritten", status: "rewritten", body: <Words text="Rewritten below." /> };
  if (error) return { k: "error", status: error instanceof ApiRequestError && error.isBusy ? "busy" : "error", body: <Words text={errorText(error)} /> };
  if (!v) return { k: "reading", status: "reading", body: <span className={s.shimmer}>Reading your question…</span> };
  const { status } = v.ticket;
  if (status === "published" && v.published_report) return { k: status, status, body: <ReportView report={v.published_report} context={v.report_context} /> };
  const text = replyText(v);
  if (status === "unsupported")
    return {
      k: `${status}:${text}`,
      status,
      body: (
        <>
          <Words text={text} />
          <p className={s.can}>{CAN_ANSWER}</p>
        </>
      ),
    };
  if (status !== "needs_clarification") return { k: `${status}:${text}`, status, body: <Words text={text} /> };
  return {
    k: `${status}:${text}`,
    status,
    body: (
      <>
        <Words text={text} />
        <Answer view={v} />
      </>
    ),
  };
}

/** Đổi nội dung êm: lời cũ tan tại chỗ trong lúc lời mới hiện ra (lời cũ giữ nguyên key nên không bị dựng lại). */
function Morph({ k, children }: { k: string; children: ReactNode }) {
  const [now, setNow] = useState<{ k: string; old: { k: string; node: ReactNode } | null }>({ k, old: null });
  const last = useRef<ReactNode>(children);
  if (k !== now.k) setNow({ k, old: { k: now.k, node: last.current } });
  useEffect(() => {
    last.current = children;
  });
  useEffect(() => {
    if (!now.old) return;
    const timer = window.setTimeout(() => setNow((x) => ({ ...x, old: null })), MORPH_OUT_MS);
    return () => window.clearTimeout(timer);
  }, [now.old]);
  return (
    <div className={s.morph}>
      {now.old && (
        <div key={now.old.k} className={s.morphOut} aria-hidden inert>
          {now.old.node}
        </div>
      )}
      <div key={now.k} className={s.morphIn}>
        {children}
      </div>
    </div>
  );
}

/** Lời hiện dần từng từ. Trình đọc màn hình vẫn đọc liền câu (chỉ là các span chữ). */
function Words({ text }: { text: string }) {
  return (
    <p>
      {text.split(/(\s+)/).map((w, i) =>
        w.trim() ? (
          <span key={i} className={s.word} style={{ "--i": Math.min(i / 2, 16) } as CSSProperties}>
            {w}
          </span>
        ) : (
          w
        ),
      )}
    </p>
  );
}

function replyText(view: TicketView) {
  const t = view.ticket;
  switch (t.status) {
    case "needs_clarification":
      return askBack(view.error).ask ?? "One more detail is needed for this one.";
    case "unsupported":
      return stoppedWhy(view);
    case "failed":
      return stoppedWhy(view);
    case "awaiting_plan_approval":
      return "Gate 1 · The Analyst is checking the plan.";
    case "awaiting_report_review":
      return "Gate 2 · The Analyst is checking the report.";
    case "rejected":
      return `Sent back by the Analyst${t.feedback ? `: ${t.feedback}` : "."}`;
    case "published":
      return view.published_report?.summary_text ?? "The report is ready.";
    default:
      return "Got it. The Analyst will check it and send you the report.";
  }
}

function errorText(err: unknown) {
  return (err instanceof ApiRequestError && english(err.message)) || "Your question didn’t go through. Try again.";
}
