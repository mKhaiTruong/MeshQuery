"use client";
/**
 * UI Manager v2 (prototype, route /manager): đồng hồ quỹ đạo TRÁI 40% + chat tối giản PHẢI 60%.
 * Manager thường lớn tuổi → nhìn là hiểu: 1 giờ to, 1 ô hỏi. Nội dung chat: chat.tsx.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { waveSwap } from "./wave";
import { SilkStack } from "./silk";
import { History, NavButton } from "./panels";
import { TicketFocus } from "./ticket";
import { Chat } from "./chat";
import { MenuDiv, type Channel } from "./menu";
import { OrbitClock } from "./clock";
import s from "./orbit.module.css";

const INVERT_KEY = "mq.manager.inverted";

export function ManagerOrbit() {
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
    if (c !== "chat") return; // kênh Result: result-div làm riêng sau (Khuê 2026-12-22), không mở vào chat-div
    setView("chat");
    setOpen(true);
  }, []);
  const openTicket = useCallback((id: string) => setView(`ticket:${id}`), []);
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
            <NavButton key={v} active={navOf(view) === v} onClick={() => setView(v)} label={LABEL[v]} />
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
                <Chat />
              ) : v === "history" ? (
                <History onOpen={openTicket} />
              ) : (
                <TicketFocus id={v.slice("ticket:".length)} onBack={() => setView("history")} />
              )
            } />
        </div>
        {/* menu-div luôn nằm trên, OPEN thì mờ đi (click là mở ngay, lớp TV tan trong lúc mở). */}
        <MenuDiv hidden={open} onPick={openChannel} />
      </section>
    </main>
  );
}

// ticket:<id> = trang 1 ticket, mở sau màn lụa từ History; nav vẫn sáng ở History.
type View = "chat" | "history" | `ticket:${string}`;
const navOf = (v: View) => (v.startsWith("ticket:") ? "history" : v);
const OPEN_CLOCK_PX = 0.96 * 220; // 96% của cột OPEN (orbit.module.css: flex-basis 220px)
const VIEWS = ["chat", "history"] as const;
const LABEL = { chat: "Chat", history: "History" } as const;
