"use client";
/**
 * UI Manager v2 (prototype, route /manager): đồng hồ quỹ đạo TRÁI 40% + chat tối giản PHẢI 60%.
 * Manager thường lớn tuổi → nhìn là hiểu: 1 giờ to, 1 ô hỏi. Không lịch sử chat; chỉ hiện lượt hỏi gần nhất.
 * Hỏi lại / chip / proposal, Gate 1 / Gate 2, thông báo khi xong: CHƯA thiết kế (chờ Khuê), tạm hiện câu trả lời dạng chữ.
 */
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Waypoints } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useTicket } from "@/hooks/tickets";
import { useCreateTicket } from "@/hooks/mutations";
import { QUESTION_MAX, type TicketView } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { waveSwap } from "./wave";
import { SilkStack } from "./silk";
import { History, NavButton, RollText } from "./panels";
import { ResultList, TicketFocus } from "./result";
import { ReportView } from "./report";
import p from "./panels.module.css";
import { MenuDiv, type Channel } from "./menu";
import { OrbitClock } from "./clock";
import s from "./orbit.module.css";

const INVERT_KEY = "mq.manager.inverted";

export function ManagerOrbit() {
  const { user, ready, switchUser } = useDemoUser();
  // Prototype: vào thẳng vai Manager demo (đăng nhập thật thuộc bước "login chung theme").
  useEffect(() => {
    if (ready && user?.role !== "manager") switchUser("mgr_01");
  }, [ready, user, switchUser]);

  // Invert Color: bảng màu tối cho cả 2 khung; nhớ trong localStorage (đọc sau mount → khỏi lệch hydrate).
  // Đổi màu = làn sóng từ góc trái dưới (chỗ nút) lên phải trên (wave.ts).
  const reduced = useReducedMotion();
  const [inverted, setInverted] = useState(false);
  useEffect(() => setInverted(localStorage.getItem(INVERT_KEY) === "1"), []);
  const toggleInvert = () => {
    const next = !inverted;
    localStorage.setItem(INVERT_KEY, next ? "1" : "0");
    waveSwap(() => setInverted(next), reduced);
  };

  // Trang đầu: bên phải là menu-div (kênh TV, menu.tsx). Bấm kênh Chat → OPEN: khung phải phóng to thành chat-div,
  // clock-div thu thành cột hẹp: đồng hồ nhỏ lên đầu cột, dưới là các nút mở thông tin.
  // Bấm nút → màn lụa lướt từ trên xuống chat-div rồi nội dung hiện dần (silk.tsx, panels.tsx).
  // Bấm đồng hồ nhỏ → về trang đầu (không còn nút OPEN / CLOSE).
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<View>("chat");
  // Trang 1 ticket nhớ nơi mở nó (History / Result) để nút ← quay về đúng chỗ và nav sáng đúng mục.
  const [focusFrom, setFocusFrom] = useState<"history" | "result">("result");
  const openChannel = useCallback((c: Channel) => {
    setView(c);
    setOpen(true);
  }, []);
  const openTicketFrom = useCallback((from: "history" | "result") => (id: string) => {
    setFocusFrom(from);
    setView(`ticket:${id}`);
  }, []);
  const close = () => setOpen(false);

  // Chat đã dựng sẵn nên không dùng autoFocus: mở ra mới đưa con trỏ vào ô hỏi.
  const chatRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (open && view === "chat") chatRef.current?.querySelector("textarea")?.focus({ preventScroll: true });
  }, [open, view]);

  // Đồng hồ thu nhỏ khi OPEN bằng transform (không đổi layout, xem .clockWrap): tỉ lệ = bề rộng cột OPEN / bề rộng thật.
  const clockRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = clockRef.current;
    if (!el) return;
    const fit = () => el.style.setProperty("--clock-open-scale", (OPEN_CLOCK_PX / el.offsetWidth).toFixed(4));
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  return (
    <main className={s.root} data-inverted={inverted} data-open={open}>
      <section className={`${s.frame} ${s.clockFrame}`} aria-label="Clock">
        <div
          ref={clockRef}
          className={s.clockWrap}
          role={open ? "button" : undefined}
          tabIndex={open ? 0 : undefined}
          aria-label={open ? "Back to start" : undefined}
          onClick={open ? close : undefined}
          onKeyDown={open ? (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), close()) : undefined}
        >
          <OrbitClock compact={open} />
        </div>
        <nav className={s.navList} aria-label="Sections" inert={!open}>
          {VIEWS.map((v) => (
            <NavButton key={v} active={(view.startsWith("ticket:") ? focusFrom : view) === v} onClick={() => setView(v)} label={LABEL[v]} />
          ))}
        </nav>
        <button type="button" className={s.invert} aria-pressed={inverted} onClick={toggleInvert}>
          Invert Color
        </button>
      </section>
      <section ref={chatRef} className={`${s.frame} ${s.chatFrame}`} aria-label="Menu">
        {/* Chat dựng sẵn ngay từ đầu (nằm dưới menu, inert khi đóng): click chỉ còn đổi CSS, không phải dựng React lúc chuyển
            (trace: lần mở đầu tiên có frame 67ms vì dựng chat). display: contents → wrapper không ảnh hưởng bố cục. */}
        <div style={{ display: "contents" }} inert={!open}>
          <SilkStack view={view} home="chat" reduced={reduced} render={(v) =>
              v === "chat" ? (
                <Chat onOpen={openTicketFrom("result")} />
              ) : v === "history" ? (
                <History onOpen={openTicketFrom("history")} />
              ) : v === "result" ? (
                <ResultList onOpen={openTicketFrom("result")} />
              ) : (
                <TicketFocus id={v.slice("ticket:".length)} back={LABEL[focusFrom]} onBack={() => setView(focusFrom)} />
              )
            } />
        </div>
        {/* menu-div luôn nằm trên, OPEN thì mờ đi (click là mở ngay, lớp TV tan trong lúc mở). */}
        <MenuDiv hidden={open} onPick={openChannel} />
      </section>
    </main>
  );
}

// ticket:<id> = 1 ticket Ready mở sau màn lụa (từ Result, History hoặc "Result →" trong chat); nav sáng ở nơi mở nó.
type View = "chat" | "history" | "result" | `ticket:${string}`;
const OPEN_CLOCK_PX = 0.96 * 220; // 96% của cột OPEN (orbit.module.css: flex-basis 220px)
const VIEWS = ["chat", "history", "result"] as const;
const LABEL = { chat: "Chat", history: "History", result: "Result" } as const;

/* ───────────── Chat tối giản ───────────── */

type Turn = { question: string; view?: TicketView; error?: unknown };

function Chat({ onOpen }: { onOpen: (id: string) => void }) {
  const create = useCreateTicket({ toast: false }); // câu trả lời đã nằm trong khung chat
  const [text, setText] = useState("");
  const [turn, setTurn] = useState<Turn | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  // Ô hỏi tự cao theo nội dung (tối đa ~6 dòng, còn lại cuộn).
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  const send = (e?: FormEvent) => {
    e?.preventDefault();
    const question = text.trim();
    if (!question || create.isPending) return;
    setTurn({ question });
    setText("");
    // mutateAsync: promise luôn về (callback của mutate() có lúc không chạy).
    create
      .mutateAsync({ question })
      .then((view) => setTurn({ question, view }))
      .catch((error: unknown) => setTurn({ question, error }));
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e);
  };

  return (
    <div className={s.chat}>
      <div className={s.exchange} aria-live="polite">
        {turn && (
          <>
            <p className={`${s.bubble} ${s.mine}`}>{turn.question}</p>
            {create.isPending && !turn.view && !turn.error ? (
              <p className={s.reply}>
                <Mark />
                <span className={s.shimmer}>Đang đọc câu hỏi…</span>
              </p>
            ) : turn.view ? (
              <LiveReply key={turn.view.ticket.ticket_id} initial={turn.view} onOpen={onOpen} />
            ) : (
              <p className={s.reply} data-error>
                <Mark />
                <span>{errorText(turn.error)}</span>
              </p>
            )}
          </>
        )}
      </div>
      <form className={s.ask} onSubmit={send}>
        <textarea
          ref={box}
          className={s.input}
          rows={1}
          value={text}
          maxLength={QUESTION_MAX}
          placeholder="Ask about spend, revenue, ROAS…"
          aria-label="Question"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKey}
        />
        <button type="submit" className={s.send} disabled={!text.trim() || create.isPending} aria-label="Send">
          <ArrowUp size={22} strokeWidth={2.4} />
        </button>
      </form>
    </div>
  );
}

/** Dấu của app (cùng icon logo ở sidebar) đứng trước lời trả lời. */
function Mark() {
  return (
    <span className={s.mark} aria-hidden>
      <Waypoints size={15} strokeWidth={2.4} />
    </span>
  );
}

/** Lời trả lời của lượt cuối, tự cập nhật khi Analyst duyệt (useTicket poll tới khi ticket xong): kết quả Gate 1 /
 *  Gate 2 / báo cáo về thẳng chat-div, chỗ đã hỏi (Khuê 2026-12-22: chuẩn nghiệp vụ, khỏi đi tìm ở tab khác).
 *  Báo cáo xong → lời tóm tắt + biểu đồ ngay trong chat (report.tsx); "Result →" mở ticket đó ở result-div. */
function LiveReply({ initial, onOpen }: { initial: TicketView; onOpen: (id: string) => void }) {
  const id = initial.ticket.ticket_id;
  const { data } = useTicket(id);
  const v = data ?? initial;
  const report = v.ticket.status === "published" ? v.published_report : null;
  if (report)
    return (
      <div className={s.reply} data-status="published">
        <Mark />
        <div className={s.readyBody}>
          <ReportView report={report} mode="chat" />
          <button type="button" className={`${s.toResult} ${p.roll}`} onClick={() => onOpen(id)}>
            <RollText text="Result →" />
          </button>
        </div>
      </div>
    );
  return (
    <p className={s.reply} data-status={v.ticket.status}>
      <Mark />
      <span>{replyText(v)}</span>
    </p>
  );
}

function replyText(view: TicketView) {
  const t = view.ticket;
  switch (t.status) {
    case "needs_clarification":
      return view.error?.message ?? "Mình cần thêm thông tin cho câu này.";
    case "unsupported":
      return view.error?.message ?? "Câu này nằm ngoài dữ liệu hiện có.";
    case "failed":
      return view.error?.message ?? "Không lấy được dữ liệu, thử lại sau.";
    case "awaiting_plan_approval":
      return "Gate 1 · Analyst đang duyệt kế hoạch truy vấn.";
    case "awaiting_report_review":
      return "Gate 2 · Analyst đang duyệt báo cáo.";
    case "rejected":
      return `Analyst trả câu này về${t.feedback ? `: ${t.feedback}` : "."}`;
    case "published":
      return view.published_report?.summary_text ?? "Báo cáo đã xong.";
    default:
      return "Đã nhận. Analyst sẽ kiểm tra rồi gửi báo cáo cho bạn.";
  }
}

function errorText(err: unknown) {
  if (err instanceof ApiRequestError) return err.message;
  return "Không gửi được câu hỏi. Thử lại.";
}
