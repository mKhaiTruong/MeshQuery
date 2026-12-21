"use client";
/**
 * UI Manager v2 (prototype, route /manager): đồng hồ quỹ đạo TRÁI 40% + chat tối giản PHẢI 60%.
 * Manager thường lớn tuổi → nhìn là hiểu: 1 giờ to, 1 ô hỏi. Không lịch sử chat; chỉ hiện lượt hỏi gần nhất.
 * Hỏi lại / chip / proposal, Gate 1 / Gate 2, thông báo khi xong: CHƯA thiết kế (chờ Khuê), tạm hiện câu trả lời dạng chữ.
 */
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Waypoints } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useCreateTicket } from "@/hooks/mutations";
import { QUESTION_MAX, type TicketView } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { waveSwap } from "./wave";
import { SilkStack } from "./silk";
import { NavButton, Panel, PANEL_TITLE, type PanelView } from "./panels";
import { MenuDiv, type Channel } from "./menu";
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
  const openChannel = useCallback((c: Channel) => {
    if (c !== "chat") return;
    setView("chat");
    setOpen(true);
  }, []);
  const close = () => setOpen(false);

  return (
    <main className={s.root} data-inverted={inverted} data-open={open}>
      <section className={`${s.frame} ${s.clockFrame}`} aria-label="Đồng hồ">
        <div
          className={s.clockWrap}
          role={open ? "button" : undefined}
          tabIndex={open ? 0 : undefined}
          aria-label={open ? "Về trang đầu" : undefined}
          onClick={open ? close : undefined}
          onKeyDown={open ? (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), close()) : undefined}
        >
          <OrbitClock />
        </div>
        <nav className={s.navList} aria-label="Xem thông tin" inert={!open}>
          {VIEWS.map((v) => (
            <NavButton key={v} active={view === v} onClick={() => setView(v)} label={v === "chat" ? "Chat" : PANEL_TITLE[v]} />
          ))}
        </nav>
        <button type="button" className={s.invert} aria-pressed={inverted} onClick={toggleInvert}>
          Invert Color
        </button>
      </section>
      <section className={`${s.frame} ${s.chatFrame}`} aria-label="Hỏi dữ liệu">
        {open ? (
          <SilkStack view={view} home="chat" reduced={reduced} render={(v) => (v === "chat" ? <Chat /> : <Panel view={v} />)} />
        ) : (
          <MenuDiv onPick={openChannel} reduced={reduced} />
        )}
      </section>
    </main>
  );
}

type View = "chat" | PanelView;
const VIEWS: View[] = ["chat", "history", "gates", "reports"];

/* ───────────── Đồng hồ quỹ đạo ───────────── */

const SECONDS = Array.from({ length: 60 }, (_, i) => i);
const R = 205; // bán kính quỹ đạo số giây (viewBox 456×456, tâm 0,0)
const HUB = { x: 0, y: 10 }; // nơi mọi sợi dây hội tụ: ngay dưới dấu ":" của giờ
const pad = (n: number) => String(n).padStart(2, "0");

/** Giây i: 00 ở hướng ~1 giờ, chạy NGƯỢC chiều kim đồng hồ (05 ở đỉnh, 20 bên trái). Toạ độ SVG (y hướng xuống). */
const ORBIT = SECONDS.map((i) => {
  const a = ((60 + 6 * i) * Math.PI) / 180;
  const at = (r: number) => ({ x: r * Math.cos(a), y: -r * Math.sin(a) });
  const label = at(R);
  const from = at(R - 16);
  // Dây cong: điểm điều khiển lệch vuông góc khỏi đường thẳng, độ cong khác nhau từng giây (cố định, không ngẫu nhiên).
  const dx = HUB.x - from.x;
  const dy = HUB.y - from.y;
  const bend = Math.sin(i * 2.39) * 0.17;
  const cx = from.x + dx / 2 - dy * bend;
  const cy = from.y + dy / 2 + dx * bend;
  const f = (n: number) => n.toFixed(1);
  return { label, d: `M${f(from.x)} ${f(from.y)} Q${f(cx)} ${f(cy)} ${f(HUB.x)} ${f(HUB.y)}` };
});

/** Giữa: giờ HH : MM. Quanh: 00 → 59 hiện dần theo từng giây, mỗi số kéo 1 sợi dây về tâm; sang phút mới bắt đầu lại. */
function OrbitClock() {
  // null lúc SSR / trước mount: giờ server ≠ giờ máy → chỉ vẽ sau khi mount, tránh lệch hydrate.
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    let id = 0;
    const tick = () => {
      const d = new Date();
      setNow(d);
      id = window.setTimeout(tick, 1000 - d.getMilliseconds() + 8); // canh đúng mép giây
    };
    tick();
    return () => window.clearTimeout(id);
  }, []);

  const sec = now?.getSeconds() ?? -1;
  const hh = now ? pad(now.getHours()) : "";
  const mm = now ? pad(now.getMinutes()) : "";
  return (
    <svg className={s.clock} viewBox="-228 -228 456 456" role="img" aria-label={now ? `Bây giờ là ${hh}:${mm}` : "Đồng hồ"}>
      {ORBIT.map(({ d }, i) => (
        <path key={i} className={s.string} d={d} pathLength={1} data-on={i <= sec} />
      ))}
      {ORBIT.map(({ label }, i) => (
        <text key={i} className={s.sec} x={label.x.toFixed(1)} y={label.y.toFixed(1)} data-on={i <= sec} data-now={i === sec}>
          {pad(i)}
        </text>
      ))}
      {now && (
        <text className={s.time} x="0" y="0">
          {hh}
          <tspan className={s.colon} dx="6">:</tspan>
          <tspan dx="6">{mm}</tspan>
        </text>
      )}
    </svg>
  );
}

/* ───────────── Chat tối giản ───────────── */

type Turn = { question: string; view?: TicketView; error?: unknown };

function Chat() {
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
            ) : (
              <p className={s.reply} data-error={!!turn.error}>
                <Mark />
                <span>{turn.error ? errorText(turn.error) : replyText(turn.view)}</span>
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
          placeholder="Hỏi về chi phí, doanh thu, ROAS…"
          aria-label="Câu hỏi"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKey}
          autoFocus
        />
        <button type="submit" className={s.send} disabled={!text.trim() || create.isPending} aria-label="Gửi">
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

/** Tạm thời: 1 câu chữ theo trạng thái ticket. Cách hiện hỏi lại / Gate / thông báo: chờ Khuê. */
function replyText(view?: TicketView) {
  if (!view) return "";
  switch (view.ticket.status) {
    case "needs_clarification":
      return view.error?.message ?? "Mình cần thêm thông tin cho câu này.";
    case "unsupported":
      return view.error?.message ?? "Câu này nằm ngoài dữ liệu hiện có.";
    case "failed":
      return view.error?.message ?? "Không lấy được dữ liệu, thử lại sau.";
    default:
      return "Đã nhận. Analyst sẽ kiểm tra rồi gửi báo cáo cho bạn.";
  }
}

function errorText(err: unknown) {
  if (err instanceof ApiRequestError) return err.message;
  return "Không gửi được câu hỏi. Thử lại.";
}
