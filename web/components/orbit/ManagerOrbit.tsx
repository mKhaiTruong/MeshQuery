"use client";
/**
 * UI Manager v2 (prototype, route /manager): đồng hồ quỹ đạo TRÁI 40% + chat tối giản PHẢI 60%.
 * Manager thường lớn tuổi → nhìn là hiểu: 1 giờ to, 1 ô hỏi. Nội dung chat: chat.tsx.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ShopScreen, useShop } from "@/components/shop/ShopScreen";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { USE_MOCK } from "@/lib/api";
import { AUTO_LOGIN } from "@/lib/auth-token";
import type { Shop } from "@/lib/shop";
import { useClockFit, useInvert } from "./shell";
import { SilkStack } from "./silk";
import { History, NavButton } from "./panels";
import { TicketFocus } from "./ticket";
import { Chat } from "./chat";
import { MenuDiv, type Channel } from "./menu";
import { OrbitClock } from "./clock";
import s from "./orbit.module.css";

export function ManagerOrbit() {
  const reduced = useReducedMotion();
  const [inverted, toggleInvert] = useInvert();
  const { switchUser } = useDemoUser();
  // Data có sẵn (Manager của công ty) → như cũ. Chủ shop tự mang data: chưa có file thì chỗ của Chat là chỗ thả file.
  const { own, shop, setShop } = useShop();
  const queries = useQueryClient();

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
  const changeShop = (now: Shop | null) => {
    setShop(now);
    setView(now ? "shop" : "chat");
    if (!now) queries.clear(); // xoá data = xoá luôn các câu đã hỏi trên data đó
  };

  // Chat đã dựng sẵn nên không dùng autoFocus: mở ra mới đưa con trỏ vào ô hỏi.
  const chatRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (open && view === "chat") chatRef.current?.querySelector("textarea")?.focus({ preventScroll: true });
  }, [open, view]);

  const clockRef = useClockFit();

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
          {(own && shop ? OWN_VIEWS : VIEWS).map((v) => (
            <NavButton key={v} active={navOf(view) === v} onClick={() => setView(v)} label={LABEL[v]} />
          ))}
          {!USE_MOCK && !AUTO_LOGIN && <NavButton active={false} onClick={() => switchUser(null)} label="Log out" />}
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
              v === "shop" || (v === "chat" && own && !shop) ? (
                <ShopScreen shop={shop} onShop={changeShop} />
              ) : v === "chat" ? (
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
type View = "chat" | "history" | "shop" | `ticket:${string}`;
const navOf = (v: View) => (v.startsWith("ticket:") ? "history" : v);
const VIEWS = ["chat", "history"] as const;
const OWN_VIEWS = [...VIEWS, "shop"] as const;
const LABEL = { chat: "Chat", history: "History", shop: "Shop" } as const;
