"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import Link from "next/link";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTickets } from "@/hooks/tickets";
import { useClarify, useCreateTicket } from "@/hooks/mutations";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { QUESTION_MAX, type TicketStatus, type TicketView } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import s from "./den.module.css";

/**
 * UI Manager "Bàn hỏi" (prototype): một ván bài dưới một ngọn đèn.
 * Bàn 4×2 — hàng trên: 4 lá úp của nhà cái (hình nhân trùm đen); hàng dưới: 4 ô của Manager.
 * Hỏi → lá câu hỏi nằm ở ô dưới. OK → lật "ĐÃ NHẬN" rồi ném vào kho bài (= hàng đợi Analyst);
 * không hỗ trợ → lật ✕, vẫn vào kho. Chưa rõ → nhà cái lên tiếng, lật hàng trên thành lựa chọn, Manager bấm.
 * Bấm kho → xem mọi lá đã hỏi. Dữ liệu thật qua `api` (mock mặc định); không đụng /ask, /tickets.
 */

const SLOTS = 4;
const FLIP_MS = 650;
const HOLD_MS = 1100;
const THROW_MS = 700;

type Phase = "flip" | "throw";

export function ManagerDen() {
  const { user, ready, switchUser } = useDemoUser();
  // Prototype: vào thẳng vai Manager demo (đăng nhập thật thuộc bước "login chung theme").
  useEffect(() => {
    if (ready && user?.role !== "manager") switchUser("mgr_01");
  }, [ready, user, switchUser]);

  const reduced = useReducedMotion();
  const { data: tickets } = useTickets();
  const create = useCreateTicket();
  const [pending, setPending] = useState<string | null>(null);
  const [phases, setPhases] = useState<Record<string, Phase>>({});
  const [focusId, setFocusId] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const [deckOpen, setDeckOpen] = useState(false);
  const [voiceOverride, setVoiceOverride] = useState<string | null>(null);
  const deckRef = useRef<HTMLButtonElement>(null);
  // Mọi lá úp lúc vào bàn; chỉ lật khi Manager ra tay (hỏi / trả lời / bấm lá của mình). Kết quả thì đã được dàn sẵn.
  const [revealed, setRevealed] = useState<Record<string, true>>({});
  const reveal = (id: string) => {
    setRevealed((r) => ({ ...r, [id]: true }));
    setFocusId(id);
  };

  const all = useMemo(
    () => [...(tickets ?? [])].sort((a, b) => Date.parse(a.ticket.created_at) - Date.parse(b.ticket.created_at)),
    [tickets],
  );
  // Ô dưới: lá đang chờ làm rõ + lá đang lật / bay vào kho. Còn lại nằm trong kho.
  const onTable = all.filter((v) => v.ticket.status === "needs_clarification" || phases[v.ticket.ticket_id]);
  const slots = onTable.slice(-SLOTS + (pending ? 1 : 0));
  const deck = all.filter((v) => !onTable.includes(v)).reverse();
  const clarifying = slots.filter((v) => v.ticket.status === "needs_clarification" && !phases[v.ticket.ticket_id]);
  const focused = clarifying.find((v) => v.ticket.ticket_id === focusId && revealed[focusId]) ?? null;
  const clarify = useClarify(focused?.ticket.ticket_id ?? "");
  const busy = !!pending || clarify.isPending;

  /** Lá vừa có kết quả (không còn hỏi lại): lật → giữ → ném vào kho. */
  const resolve = (view: TicketView) => {
    if (view.ticket.status === "needs_clarification") {
      reveal(view.ticket.ticket_id);
      return;
    }
    const id = view.ticket.ticket_id;
    if (view.ticket.status === "unsupported") setVoiceOverride(view.error?.message ?? "Điều đó nằm ngoài những gì ta nắm giữ.");
    else setVoiceOverride("Ta nhận lá này. Nó sẽ nằm trong kho, chờ Analyst.");
    if (reduced) return;
    setPhases((p) => ({ ...p, [id]: "flip" }));
    window.setTimeout(() => setPhases((p) => ({ ...p, [id]: "throw" })), FLIP_MS + HOLD_MS);
    window.setTimeout(() => {
      setPhases(({ [id]: _, ...rest }) => rest);
      setVoiceOverride(null);
    }, FLIP_MS + HOLD_MS + THROW_MS);
  };

  const ask = (question: string) => {
    setPending(question);
    setVoiceOverride(null);
    // mutateAsync: promise luôn về, không như callback của mutate() (TanStack có lúc bỏ qua → lá vào kho mà không lật).
    create
      .mutateAsync({ question })
      .then(resolve)
      .catch(() => undefined) // lỗi hiện qua create.error
      .finally(() => setPending(null));
  };
  const answer = (body: { choice?: string; confirm?: boolean }) => {
    setWriting(false);
    clarify
      .mutateAsync(body)
      .then(resolve)
      .catch(() => undefined); // lỗi hiện qua clarify.error
  };

  const voice = pending
    ? "…"
    : (voiceOverride ?? (focused ? (focused.error?.message ?? "Ta cần biết thêm.") : "Đặt câu hỏi lên bàn."));
  const error = create.error ?? clarify.error;

  return (
    <div className={s.root}>
      <Scene />
      <div className={s.frame}>
        <header className={s.top}>
          <span className={s.brand}>MESHQUERY</span>
          <span className={s.who}>
            {user?.label ?? "…"} · <Link href="/ask">giao diện cũ</Link>
          </span>
        </header>

        <div className={s.dealerZone}>
          <Dealer awake={busy} />
          <Voice text={voice} warn={!!error} />
          {error && <p className={s.voiceError}>{errorText(error)}</p>}
        </div>

        <div className={s.board}>
          <div className={s.grid}>
            <DealerRow focused={busy ? null : focused} onChoose={(choice) => answer({ choice })} onConfirm={() => answer({ confirm: true })} onWrite={() => setWriting(true)} />
            {Array.from({ length: SLOTS }, (_, i) => {
              const view = slots[i];
              if (view)
                return (
                  <TicketCard
                    key={view.ticket.ticket_id}
                    view={view}
                    phase={phases[view.ticket.ticket_id]}
                    focused={view === focused}
                    revealed={!!revealed[view.ticket.ticket_id]}
                    deckRef={deckRef}
                    onFocus={() => reveal(view.ticket.ticket_id)}
                  />
                );
              if (pending && i === slots.length)
                return (
                  <div key="pending" className={`${s.slot} ${s.mine}`}>
                    <div className={`${s.card} ${s.back} ${s.reading}`} aria-label={pending} />
                  </div>
                );
              return <div key={`empty-${i}`} className={`${s.slot} ${s.mine}`} />;
            })}
          </div>
          <DeckPile ref={deckRef} count={deck.length} onOpen={() => setDeckOpen(true)} />
        </div>

        <Slip
          target={writing ? focused : null}
          disabled={busy}
          onAsk={ask}
          onAnswer={(choice) => answer({ choice })}
          onLeave={() => setWriting(false)}
        />
      </div>
      {deckOpen && <DeckView cards={deck} onClose={() => setDeckOpen(false)} />}
    </div>
  );
}

/* ───────────── Cảnh: bóng tối, đèn treo, nón sáng, bụi ───────────── */

const DUST = Array.from({ length: 14 }, (_, i) => ({
  left: 38 + ((i * 37) % 24),
  top: 18 + ((i * 53) % 55),
  delay: (i * 1.7) % 9,
  size: 1 + (i % 3),
}));

function Scene() {
  return (
    <div className={s.scene} aria-hidden>
      <div className={s.table} />
      <div className={s.grain} />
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

/** Hình nhân trùm đen bên kia bàn; mắt đỏ, sáng rực khi đang đọc câu hỏi. */
function Dealer({ awake }: { awake: boolean }) {
  return (
    <svg className={s.dealer} data-awake={awake} viewBox="0 0 300 220" aria-hidden>
      <defs>
        <radialGradient id="den-rim" cx="50%" cy="100%" r="80%">
          <stop offset="0%" stopColor="rgb(160 20 14 / 0.55)" />
          <stop offset="60%" stopColor="rgb(40 4 3 / 0.2)" />
          <stop offset="100%" stopColor="transparent" />
        </radialGradient>
        <filter id="den-glow" x="-200%" y="-400%" width="500%" height="900%">
          <feGaussianBlur stdDeviation="3" result="b" />
          <feMerge>
            <feMergeNode in="b" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>
      <path
        className={s.cloak}
        d="M150 6 C 96 6 72 56 70 104 C 68 146 58 170 26 196 L 0 220 L 300 220 L 274 196 C 242 170 232 146 230 104 C 228 56 204 6 150 6 Z"
      />
      <path d="M150 6 C 96 6 72 56 70 104 C 68 146 58 170 26 196 L 0 220 L 300 220 L 274 196 C 242 170 232 146 230 104 C 228 56 204 6 150 6 Z" fill="url(#den-rim)" />
      <ellipse cx="150" cy="104" rx="40" ry="50" fill="#000" />
      <g className={s.eyes} filter="url(#den-glow)">
        <ellipse cx="133" cy="102" rx="8" ry="2.6" />
        <ellipse cx="167" cy="102" rx="8" ry="2.6" />
      </g>
    </svg>
  );
}

/** Lời nhà cái: gõ từng chữ mỗi khi đổi câu (tắt khi giảm chuyển động). */
function Voice({ text, warn }: { text: string; warn?: boolean }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(text.length);
  useEffect(() => {
    if (reduced) {
      setShown(text.length);
      return;
    }
    setShown(0);
    const id = window.setInterval(() => setShown((n) => (n >= text.length ? (window.clearInterval(id), n) : n + 1)), 26);
    return () => window.clearInterval(id);
  }, [text, reduced]);
  return (
    <p className={warn ? `${s.voice} ${s.voiceWarn}` : s.voice} aria-live="polite">
      {text.slice(0, shown)}
      {shown < text.length && <span className={s.caret} />}
    </p>
  );
}

/* ───────────── Hàng trên: 4 lá của nhà cái ───────────── */

function DealerRow({
  focused,
  onChoose,
  onConfirm,
  onWrite,
}: {
  focused: TicketView | null;
  onChoose: (choice: string) => void;
  onConfirm: () => void;
  onWrite: () => void;
}) {
  const proposal = focused?.error?.proposal;
  const chips = focused && !proposal ? (focused.error?.suggestions ?? []).slice(0, SLOTS - 1) : [];
  const faces: (ReactNode | null)[] = Array.from({ length: SLOTS }, () => null);
  if (proposal) {
    faces[0] = (
      <div className={`${s.face} ${s.proposalFace}`}>
        <span className={s.cardTitle}>Ý BẠN LÀ</span>
        <span className={s.cardBody}>{proposal.interpretation}</span>
        <button type="button" className={s.seal} onClick={onConfirm}>
          Đúng
        </button>
      </div>
    );
    faces[1] = <WriteFace onWrite={onWrite} label="chat thêm" />;
  } else if (focused) {
    chips.forEach((chip, i) => {
      faces[i] = (
        <button type="button" className={`${s.face} ${s.chipFace}`} onClick={() => onChoose(chip)}>
          <span className={s.cardIndex}>{toRoman(i + 1)}</span>
          <span className={s.cardBody}>{chip}</span>
          <span className={s.sigil} />
        </button>
      );
    });
    faces[chips.length] = <WriteFace onWrite={onWrite} label="tự viết" />;
  }
  return (
    <>
      {faces.map((face, i) => (
        <div key={i} className={`${s.slot} ${s.theirs}`}>
          <div className={s.flip} data-flipped={face !== null} style={{ "--i": i } as CSSProperties}>
            <div className={`${s.card} ${s.back}`} />
            <div className={s.front}>{face}</div>
          </div>
        </div>
      ))}
    </>
  );
}

function WriteFace({ onWrite, label }: { onWrite: () => void; label: string }) {
  return (
    <button type="button" className={`${s.face} ${s.writeFace}`} onClick={onWrite}>
      <span className={s.quill}>✎</span>
      <span className={s.cardFoot}>{label}</span>
    </button>
  );
}

/* ───────────── Hàng dưới: lá câu hỏi của Manager ───────────── */

function TicketCard({
  view,
  phase,
  focused,
  revealed,
  deckRef,
  onFocus,
}: {
  view: TicketView;
  phase?: Phase;
  focused: boolean;
  revealed: boolean;
  deckRef: RefObject<HTMLButtonElement | null>;
  onFocus: () => void;
}) {
  const self = useRef<HTMLDivElement>(null);
  const [toss, setToss] = useState<CSSProperties>({});
  useEffect(() => {
    if (phase !== "throw" || !self.current || !deckRef.current) return;
    const a = self.current.getBoundingClientRect();
    const b = deckRef.current.getBoundingClientRect();
    setToss({ "--dx": `${b.left - a.left}px`, "--dy": `${b.top - a.top}px` } as CSSProperties);
  }, [phase, deckRef]);
  const unsupported = view.ticket.status === "unsupported";
  const asking = view.ticket.status === "needs_clarification" && !phase;
  return (
    <div ref={self} className={`${s.slot} ${s.mine}`}>
      <div className={s.flip} data-flipped={!!phase || (asking && revealed)} data-throw={phase === "throw"} style={toss}>
        <button type="button" className={`${s.card} ${s.back}`} onClick={onFocus} disabled={!asking} aria-label="Lật lá này" />
        <div className={s.front}>
          {asking ? (
            <div className={`${s.face} ${s.paperFace}`} data-focused={focused}>
              <span className={s.cardBody}>{excerpt(view.ticket.question, 110)}</span>
              <span className={s.askMark}>?</span>
            </div>
          ) : unsupported ? (
            <div className={`${s.face} ${s.burnedFace}`}>
              <span className={s.cross}>✕</span>
              <span className={s.cardFoot}>không thể</span>
            </div>
          ) : (
            <div className={`${s.face} ${s.acceptedFace}`}>
              <span className={s.cardBody}>{excerpt(view.ticket.question, 80)}</span>
              <span className={s.stamp}>ĐÃ NHẬN</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/* ───────────── Kho bài ───────────── */

function DeckPile({ ref, count, onOpen }: { ref: RefObject<HTMLButtonElement | null>; count: number; onOpen: () => void }) {
  const [bump, setBump] = useState(false);
  const prev = useRef(count);
  useEffect(() => {
    if (count > prev.current) {
      setBump(true);
      const id = window.setTimeout(() => setBump(false), 600);
      prev.current = count;
      return () => window.clearTimeout(id);
    }
    prev.current = count;
  }, [count]);
  return (
    <button ref={ref} type="button" className={s.deck} data-bump={bump} onClick={onOpen} aria-label={`Kho bài: ${count} lá`}>
      <span className={`${s.card} ${s.back} ${s.deckCard}`} style={{ "--k": 2 } as CSSProperties} />
      <span className={`${s.card} ${s.back} ${s.deckCard}`} style={{ "--k": 1 } as CSSProperties} />
      <span className={`${s.card} ${s.back} ${s.deckCard}`} style={{ "--k": 0 } as CSSProperties} />
      <span className={s.deckLabel}>KHO · {count}</span>
    </button>
  );
}

const STATUS_MARK: Partial<Record<TicketStatus, string>> = {
  awaiting_plan_approval: "cổng 1 · kế hoạch",
  awaiting_report_review: "cổng 2 · báo cáo",
  published: "đã lật · xem báo cáo",
  rejected: "bị trả về",
  failed: "nguồn lỗi",
  unsupported: "không thể",
};

function DeckView({ cards, onClose }: { cards: TicketView[]; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className={s.overlay} onClick={onClose} role="dialog" aria-label="Kho bài của bạn">
      <div className={s.spread} onClick={(e) => e.stopPropagation()}>
        <p className={s.spreadTitle}>KHO BÀI · {cards.length} lá</p>
        <div className={s.spreadGrid}>
          {cards.map((view, i) => {
            const status = view.ticket.status;
            const body = (
              <>
                {status === "unsupported" ? <span className={s.crossSmall}>✕</span> : null}
                <span className={s.cardBody}>{excerpt(view.ticket.question, 90)}</span>
                <span className={s.cardFoot}>{STATUS_MARK[status] ?? status}</span>
              </>
            );
            const cls = `${s.card} ${s.spreadCard}`;
            const style = { "--i": Math.min(i, 12) } as CSSProperties;
            return status === "published" ? (
              <Link key={view.ticket.ticket_id} href={`/tickets/${view.ticket.ticket_id}`} className={cls} data-status={status} style={style}>
                {body}
              </Link>
            ) : (
              <div key={view.ticket.ticket_id} className={cls} data-status={status} style={style}>
                {body}
              </div>
            );
          })}
          {cards.length === 0 && <p className={s.voice}>Kho còn trống.</p>}
        </div>
      </div>
    </div>
  );
}

/* ───────────── Mảnh giấy để viết ───────────── */

function Slip({
  target,
  disabled,
  onAsk,
  onAnswer,
  onLeave,
}: {
  target: TicketView | null;
  disabled: boolean;
  onAsk: (question: string) => void;
  onAnswer: (choice: string) => void;
  onLeave: () => void;
}) {
  const [text, setText] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (target) input.current?.focus();
  }, [target]);
  const submit = () => {
    const value = text.trim();
    if (!value || disabled) return;
    if (target) onAnswer(value);
    else onAsk(value);
    setText("");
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
          đang trả lời nhà cái về: “{excerpt(target.ticket.question, 60)}” ·{" "}
          <button type="button" onClick={onLeave}>
            thôi
          </button>
        </p>
      )}
      <div className={s.slip}>
        <textarea
          ref={input}
          id="question"
          rows={1}
          value={text}
          maxLength={QUESTION_MAX}
          placeholder={target ? "Viết câu trả lời…" : "Viết câu hỏi lên mảnh giấy…"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <button type="submit" className={s.send} disabled={disabled || !text.trim()} aria-label="Gửi">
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
  return ["I", "II", "III", "IV"][n - 1] ?? String(n);
}

function errorText(err: unknown) {
  if (err instanceof ApiRequestError) return err.message;
  return "Có gì đó trong bóng tối vừa cắt ngang. Thử lại.";
}
