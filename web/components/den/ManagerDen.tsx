"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { useClarify, useCreateTicket } from "@/hooks/mutations";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { QUESTION_MAX, type TicketView } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import s from "./den.module.css";

/**
 * UI Manager "Bàn hỏi" (prototype): ngồi một mình ở bàn, một ngọn đèn treo, nhà cái (app) khuất trong bóng tối.
 * Câu hỏi = mảnh giấy · hỏi lại = nhà cái chia bài (chip) · "Ý bạn là…" = 1 lá ngửa + dấu sáp [Đúng] ·
 * chờ Analyst = lá úp · báo cáo = lá đỏ lật được. Lịch sử cũ chìm dần vào bóng tối phía trên.
 * Dữ liệu thật qua `api` (mock khi NEXT_PUBLIC_USE_MOCK != 0); không đụng /ask, /tickets.
 */
export function ManagerDen() {
  const { user, ready, switchUser } = useDemoUser();
  // Prototype: vào thẳng vai Manager demo (đăng nhập thật thuộc bước "login chung theme").
  useEffect(() => {
    if (ready && user?.role !== "manager") switchUser("mgr_01");
  }, [ready, user, switchUser]);

  const { data: tickets } = useTickets();
  const create = useCreateTicket();
  const [pending, setPending] = useState<string | null>(null);
  const [replyTo, setReplyTo] = useState<string | null>(null);

  const history = useMemo(
    () => [...(tickets ?? [])].sort((a, b) => Date.parse(a.ticket.created_at) - Date.parse(b.ticket.created_at)),
    [tickets],
  );
  const last = history.at(-1);
  // Câu cuối đang chờ làm rõ → ô nhập trả lời nhà cái (bấm "hỏi câu khác" để bỏ).
  const answering = replyTo ?? (last?.ticket.status === "needs_clarification" ? last.ticket.ticket_id : null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const target = answering && answering !== dismissed ? history.find((v) => v.ticket.ticket_id === answering) ?? null : null;

  const scroller = useRef<HTMLDivElement>(null);
  const seen = useRef(false);
  useEffect(() => {
    const el = scroller.current;
    if (!el || !history.length) return;
    // Lần đầu: nhảy thẳng xuống cuối; sau đó: trượt êm khi có lượt mới.
    el.scrollTo({ top: el.scrollHeight, behavior: seen.current ? "smooth" : "auto" });
    seen.current = true;
  }, [history.length, pending, last?.ticket.status, last?.clarifications?.length]);

  const ask = (question: string) => {
    setPending(question);
    create.mutate({ question }, { onSettled: () => setPending(null) });
  };

  return (
    <div className={s.root}>
      <Scene awake={!!pending || create.isPending} />
      <div className={s.frame}>
        <header className={s.top}>
          <span className={s.brand}>MESHQUERY</span>
          <span className={s.who}>
            {user?.label ?? "…"} · <Link href="/ask">giao diện cũ</Link>
          </span>
        </header>

        <div ref={scroller} className={s.scroll}>
          <div className={s.column}>
            <p className={s.opening}>Ngồi đi. Hỏi điều anh muốn biết về những con số.</p>
            {history.map((view) => (
              <Exchange
                key={view.ticket.ticket_id}
                view={view}
                live={view === last && !pending}
                onChatMore={() => {
                  setDismissed(null);
                  setReplyTo(view.ticket.ticket_id);
                }}
              />
            ))}
            {pending && (
              <div className={s.exchange}>
                <Note text={pending} />
                <Shuffle />
              </div>
            )}
            {create.error && !pending && <p className={s.voiceError}>{errorText(create.error)}</p>}
          </div>
        </div>

        <Slip
          key={target?.ticket.ticket_id ?? "new"}
          target={target}
          disabled={!!pending}
          onAsk={ask}
          onLeave={() => {
            setDismissed(target?.ticket.ticket_id ?? null);
            setReplyTo(null);
          }}
        />
      </div>
    </div>
  );
}

/* ───────────── Cảnh: bóng tối, đèn treo, nón sáng, bụi, đôi mắt ───────────── */

const DUST = Array.from({ length: 14 }, (_, i) => ({
  left: 38 + ((i * 37) % 24),
  top: 18 + ((i * 53) % 55),
  delay: (i * 1.7) % 9,
  size: 1 + (i % 3),
}));

function Scene({ awake }: { awake: boolean }) {
  return (
    <div className={s.scene} aria-hidden>
      <div className={s.table} />
      <div className={s.grain} />
      <div className={s.eyes} data-awake={awake}>
        <i />
        <i />
      </div>
      <div className={s.cone} />
      <div className={s.lamp}>
        <span className={s.cord} />
        <span className={s.shade} />
        <span className={s.bulb} />
      </div>
      {DUST.map((d, i) => (
        <span
          key={i}
          className={s.dust}
          style={{ left: `${d.left}%`, top: `${d.top}%`, width: d.size, height: d.size, animationDelay: `${d.delay}s` } as CSSProperties}
        />
      ))}
      <div className={s.vignette} />
    </div>
  );
}

/* ───────────── Một lượt: mảnh giấy của Manager + lời / lá bài của nhà cái ───────────── */

function Exchange({ view, live, onChatMore }: { view: TicketView; live: boolean; onChatMore: () => void }) {
  const { ticket, published_report: report } = view;
  const clarify = useClarify(ticket.ticket_id);
  const answers = view.clarifications ?? [];
  return (
    <div className={s.exchange} data-live={live}>
      <Note text={ticket.question} />
      {answers.map((a, i) => (
        <Note key={i} text={a} small />
      ))}
      {clarify.isPending ? (
        <Shuffle />
      ) : (
        <Dealer view={view} live={live} onChoose={(choice) => clarify.mutate({ choice })} onConfirm={() => clarify.mutate({ confirm: true })} onChatMore={onChatMore} />
      )}
      {clarify.error && <p className={s.voiceError}>{errorText(clarify.error)}</p>}
      {ticket.status === "published" && report && (
        <Link href={`/tickets/${ticket.ticket_id}`} className={`${s.card} ${s.report}`} style={{ "--i": 0 } as CSSProperties}>
          <span className={s.cardTitle}>BÁO CÁO</span>
          <span className={s.cardBody}>{excerpt(report.summary_text)}</span>
          <span className={s.cardFoot}>duyệt bởi {report.approved_by} · lật bài →</span>
        </Link>
      )}
    </div>
  );
}

function Dealer({
  view,
  live,
  onChoose,
  onConfirm,
  onChatMore,
}: {
  view: TicketView;
  live: boolean;
  onChoose: (choice: string) => void;
  onConfirm: () => void;
  onChatMore: () => void;
}) {
  const { ticket, error } = view;
  switch (ticket.status) {
    case "needs_clarification": {
      const proposal = error?.proposal;
      return (
        <>
          <Voice text={error?.message ?? "Ta cần biết thêm."} live={live} />
          {proposal ? (
            <div className={`${s.card} ${s.proposal}`} style={{ "--i": 0 } as CSSProperties}>
              <span className={s.cardTitle}>Ý BẠN LÀ</span>
              <span className={s.cardBody}>{proposal.interpretation}</span>
              <span className={s.proposalActions}>
                <button type="button" className={s.seal} onClick={onConfirm}>
                  Đúng
                </button>
                <button type="button" className={s.ghost} onClick={onChatMore}>
                  chat thêm
                </button>
              </span>
            </div>
          ) : (
            <div className={s.hand}>
              {(error?.suggestions ?? []).map((chip, i) => (
                <button key={chip} type="button" className={`${s.card} ${s.chip}`} style={{ "--i": i } as CSSProperties} onClick={() => onChoose(chip)}>
                  <span className={s.cardIndex}>{toRoman(i + 1)}</span>
                  <span className={s.cardBody}>{chip}</span>
                  <span className={s.sigil} />
                </button>
              ))}
            </div>
          )}
        </>
      );
    }
    case "unsupported":
      return (
        <>
          <Voice text={error?.message ?? "Điều đó nằm ngoài những gì ta nắm giữ."} live={live} />
          <div className={`${s.card} ${s.burned}`} style={{ "--i": 0 } as CSSProperties}>
            <span className={s.cross}>✕</span>
            <span className={s.cardFoot}>không thể</span>
          </div>
        </>
      );
    case "awaiting_plan_approval":
    case "awaiting_report_review":
      return (
        <>
          <Voice
            text={ticket.status === "awaiting_plan_approval" ? "Câu hỏi đã nằm trên bàn Analyst. Kế hoạch đang được xem." : "Số đã có. Analyst đang soát từng dòng."}
            live={live}
          />
          <div className={s.faceDown}>
            <span className={`${s.card} ${s.back}`} style={{ "--i": 0 } as CSSProperties} />
            <span className={s.backCaption}>{ticket.status === "awaiting_plan_approval" ? "cổng 1 · kế hoạch" : "cổng 2 · báo cáo"}</span>
          </div>
        </>
      );
    case "published":
      return <Voice text="Bài đã lật." live={live} />;
    case "rejected":
      return (
        <>
          <Voice text="Analyst trả lá bài lại." live={live} />
          <div className={`${s.card} ${s.torn}`} style={{ "--i": 0 } as CSSProperties}>
            <span className={s.cardTitle}>TRẢ VỀ</span>
            <span className={s.cardBody}>{ticket.feedback ?? "Không kèm lời nào."}</span>
          </div>
        </>
      );
    case "failed":
      return <Voice text={error?.message ?? "Nguồn dữ liệu không trả lời."} live={live} warn />;
    default:
      return null;
  }
}

/* ───────────── Mảnh ghép nhỏ ───────────── */

function Note({ text, small }: { text: string; small?: boolean }) {
  return <p className={small ? `${s.note} ${s.noteSmall}` : s.note}>{text}</p>;
}

/** Lời nhà cái; lượt đang sống thì gõ từng chữ (tắt khi giảm chuyển động). */
function Voice({ text, live, warn }: { text: string; live: boolean; warn?: boolean }) {
  const reduced = useReducedMotion();
  const animate = live && !reduced;
  const [shown, setShown] = useState(animate ? 0 : text.length);
  useEffect(() => {
    if (!animate) {
      setShown(text.length);
      return;
    }
    setShown(0);
    const id = window.setInterval(() => setShown((n) => (n >= text.length ? (window.clearInterval(id), n) : n + 1)), 28);
    return () => window.clearInterval(id);
  }, [text, animate]);
  return (
    <p className={warn ? `${s.voice} ${s.voiceWarn}` : s.voice}>
      {text.slice(0, shown)}
      {shown < text.length && <span className={s.caret} />}
    </p>
  );
}

/** Nhà cái đang xào bài (chờ Planner). */
function Shuffle() {
  return (
    <div className={s.shuffle} role="status" aria-label="Đang xử lý">
      <i />
      <i />
      <i />
    </div>
  );
}

/** Mảnh giấy dưới đèn: hỏi câu mới, hoặc trả lời nhà cái khi câu cuối đang chờ làm rõ. */
function Slip({
  target,
  disabled,
  onAsk,
  onLeave,
}: {
  target: TicketView | null;
  disabled: boolean;
  onAsk: (question: string) => void;
  onLeave: () => void;
}) {
  const [text, setText] = useState("");
  const clarify = useClarify(target?.ticket.ticket_id ?? "");
  const busy = disabled || clarify.isPending;
  const submit = () => {
    const value = text.trim();
    if (!value || busy) return;
    if (target) clarify.mutate({ choice: value }, { onSuccess: () => setText("") });
    else {
      onAsk(value);
      setText("");
    }
  };
  return (
    <form
      className={s.slipWrap}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {target && (
        <p className={s.replying}>
          đang trả lời: “{excerpt(target.ticket.question, 60)}” ·{" "}
          <button type="button" onClick={onLeave}>
            hỏi câu khác
          </button>
        </p>
      )}
      <div className={s.slip}>
        <textarea
          id="question"
          rows={1}
          value={text}
          maxLength={QUESTION_MAX}
          placeholder={target ? "Trả lời nhà cái…" : "Viết câu hỏi lên mảnh giấy…"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <button type="submit" className={s.send} disabled={busy || !text.trim()} aria-label="Gửi">
          ↑
        </button>
      </div>
    </form>
  );
}

function excerpt(text: string, max = 180) {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

function toRoman(n: number) {
  return ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"][n - 1] ?? String(n);
}

function errorText(err: unknown) {
  if (err instanceof ApiRequestError) return err.message;
  return "Có gì đó trong bóng tối vừa cắt ngang. Thử lại.";
}
