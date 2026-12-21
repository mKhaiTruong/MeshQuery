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
          <OrbitClock />
        </div>
        <nav className={s.navList} aria-label="Sections" inert={!open}>
          {VIEWS.map((v) => (
            <NavButton key={v} active={view === v} onClick={() => setView(v)} label={v === "chat" ? "Chat" : PANEL_TITLE[v]} />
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
          <SilkStack view={view} home="chat" reduced={reduced} render={(v) => (v === "chat" ? <Chat /> : <Panel view={v} />)} />
        </div>
        {/* menu-div luôn nằm trên, OPEN thì mờ đi (click là mở ngay, lớp TV tan trong lúc mở). */}
        <MenuDiv hidden={open} onPick={openChannel} />
      </section>
    </main>
  );
}

type View = "chat" | PanelView;
const OPEN_CLOCK_PX = 0.96 * 220; // 96% của cột OPEN (orbit.module.css: flex-basis 220px)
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

/** Giữa: giờ HH : MM. Quanh: 00 → 59 hiện dần theo từng giây, mỗi số kéo 1 sợi dây về tâm; sang phút mới bắt đầu lại.
 * Hiệu năng (đo bằng trace 2026-12-21): 1 SVG chung → mỗi frame vẽ lại cả 60 dây + 60 số (~45 lần vẽ / giây, nặng ở
 * màn 2880×1800 @120Hz). Nên tách 3 lớp: TĨNH (dây + số đã xong, mỗi giây vẽ lại 1 lần), ĐỘNG (layer GPU riêng, chỉ
 * sợi dây + số của giây hiện tại), PHAI (sang phút mới: cả bộ phút cũ mờ đi bằng opacity, compositor làm). */
function OrbitClock() {
  // null lúc SSR / trước mount: giờ server ≠ giờ máy → chỉ vẽ sau khi mount, tránh lệch hydrate.
  const [now, setNow] = useState<Date | null>(null);
  const [rolled, setRolled] = useState(0); // số lần sang phút mới đã thấy (key cho lớp PHAI)
  useEffect(() => {
    let id = 0;
    let last = -1;
    const tick = () => {
      const d = new Date();
      if (last > d.getSeconds()) setRolled((r) => r + 1);
      last = d.getSeconds();
      setNow(d);
      id = window.setTimeout(tick, 1000 - d.getMilliseconds() + 8); // canh đúng mép giây
    };
    tick();
    return () => window.clearTimeout(id);
  }, []);

  const sec = now?.getSeconds() ?? -1;
  const hh = now ? pad(now.getHours()) : "";
  const mm = now ? pad(now.getMinutes()) : "";
  const VB = "-228 -228 456 456";
  const done = (all: boolean) =>
    ORBIT.map(({ d, label }, i) =>
      all || i < sec ? (
        <g key={i}>
          <path className={s.string} d={d} />
          <text className={s.sec} x={label.x.toFixed(1)} y={label.y.toFixed(1)}>
            {pad(i)}
          </text>
        </g>
      ) : null,
    );
  return (
    <div className={s.clockStack}>
      <svg className={s.clock} viewBox={VB} role="img" aria-label={now ? `It is ${hh}:${mm}` : "Clock"}>
        {done(false)}
        {now && (
          <text className={s.time} x="0" y="0">
            {hh}
            <tspan className={s.colon} dx="6">:</tspan>
            <tspan dx="6">{mm}</tspan>
          </text>
        )}
      </svg>
      {sec >= 0 && (
        <svg className={`${s.clock} ${s.clockLayer}`} viewBox={VB} aria-hidden>
          <g key={sec}>
            <path className={s.stringLive} d={ORBIT[sec].d} pathLength={1} />
            <text className={s.secLive} x={ORBIT[sec].label.x.toFixed(1)} y={ORBIT[sec].label.y.toFixed(1)}>
              {pad(sec)}
            </text>
          </g>
        </svg>
      )}
      {rolled > 0 && sec === 0 && (
        <svg key={rolled} className={`${s.clock} ${s.clockLayer} ${s.clockFade}`} viewBox={VB} aria-hidden>
          {done(true)}
        </svg>
      )}
    </div>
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
