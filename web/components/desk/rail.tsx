"use client";
/**
 * Ticket treo ở mép trên như rèm (/board): chỉ lộ đáy thẻ, hover thì thẻ trượt xuống và 2 bên dạt ra. Bấm = rút xuống bàn,
 * hoặc kéo thả vào bàn. Thẻ đang kéo đi theo con trỏ bằng ref (không render lại cả bàn mỗi lần chuột nhích).
 */
import { useLayoutEffect, useRef, useState, type PointerEvent, type RefObject } from "react";
import type { TicketView } from "@/lib/contract";
import type { Aim } from "./AnalystDesk";
import { When } from "./ticket-card";
import s from "./desk.module.css";

const CARD_W = 214; // = .hang trong desk.module.css
const CARD_H = 250;
const GAP = 16;
const SIDE = 36; // lề của .rail
const MAX_HANG = 30; // đông hơn thì mỗi thẻ chỉ còn hở < 37px, không bấm trúng được
const DRAG_PX = 6; // nhích ít hơn = bấm

type Drag = { id: string; x0: number; y0: number; x: number; y: number; offX: number; offY: number; tilt: number; moved: boolean };

export function Rail({
  views,
  picked,
  label,
  table,
  onAim,
  onPick,
}: {
  views: TicketView[];
  picked?: string;
  label: string;
  table: RefObject<HTMLDivElement | null>;
  onAim: (a: Aim) => void;
  onPick: (id: string, from: DOMRect) => void;
}) {
  const shown = views.slice(0, MAX_HANG);
  const rail = useRef<HTMLDivElement>(null);
  const [overlap, setOverlap] = useState(0);
  const drag = useRef<Drag | null>(null);
  const ghost = useRef<HTMLDivElement>(null);
  const [held, setHeld] = useState<string | null>(null);
  const aimed = useRef<Aim>(null);
  const swallowClick = useRef(false);

  // Hàng đông hơn bề ngang → các thẻ chồng lên nhau vừa đủ để nằm gọn trong 1 hàng.
  const n = shown.length;
  useLayoutEffect(() => {
    const el = rail.current;
    if (!el) return;
    const fit = () => setOverlap(n > 1 ? Math.max(0, Math.ceil(GAP - (el.clientWidth - 2 * SIDE - n * CARD_W) / (n - 1))) : 0);
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [n]);

  const place = () => {
    const d = drag.current;
    if (d && ghost.current) ghost.current.style.transform = `translate(${d.x - d.offX}px, ${d.y - d.offY}px) rotate(${d.tilt}deg)`;
  };
  useLayoutEffect(place, [held]);

  const aim = (a: Aim) => {
    if (aimed.current === a) return;
    aimed.current = a;
    onAim(a);
  };
  const drop = () => {
    drag.current = null;
    setHeld(null);
    aim(null);
  };

  const onDown = (e: PointerEvent<HTMLButtonElement>, id: string) => {
    if (e.button !== 0) return;
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { id, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, offX: e.clientX - r.left, offY: e.clientY - r.top, tilt: 0, moved: false };
  };
  const onMove = (e: PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    // Thẻ nghiêng theo tay: kéo nhanh sang bên nào thì đuôi thẻ văng ngược lại.
    d.tilt = Math.max(-14, Math.min(14, d.tilt * 0.8 + (e.clientX - d.x) * 0.35));
    d.x = e.clientX;
    d.y = e.clientY;
    if (!d.moved && Math.hypot(d.x - d.x0, d.y - d.y0) > DRAG_PX) {
      d.moved = true;
      setHeld(d.id);
    }
    if (!d.moved) return;
    place();
    const t = table.current?.getBoundingClientRect();
    aim(t && d.x >= t.left && d.x <= t.right && d.y >= t.top && d.y <= t.bottom ? "armed" : "drag");
  };
  const onUp = () => {
    const d = drag.current;
    if (d?.moved) {
      swallowClick.current = true;
      setTimeout(() => (swallowClick.current = false)); // có trình duyệt không bắn click sau khi kéo
      if (aimed.current === "armed") onPick(d.id, new DOMRect(d.x - d.offX, d.y - d.offY, CARD_W, CARD_H));
    }
    drop();
  };

  const carried = held && shown.find((v) => v.ticket.ticket_id === held);
  return (
    <div ref={rail} className={s.rail} style={{ "--ov": `${overlap}px` } as React.CSSProperties} role="list" aria-label={label}>
      {shown.map((v, i) => {
        const id = v.ticket.ticket_id;
        return (
          <div key={id} role="listitem" className={s.peg} data-picked={id === picked || id === held || undefined} style={{ "--tilt": `${((i % 3) - 1) * 1.1}deg`, "--i": i } as React.CSSProperties}>
            <button
              type="button"
              className={s.hang}
              onPointerDown={(e) => onDown(e, id)}
              onPointerMove={onMove}
              onPointerUp={onUp}
              onPointerCancel={drop}
              onClick={(e) => {
                if (!swallowClick.current) onPick(id, e.currentTarget.getBoundingClientRect());
              }}
            >
              <Hanging v={v} />
            </button>
          </div>
        );
      })}
      {views.length > n && <p className={s.older}>+{views.length - n} older</p>}
      {carried && (
        <div ref={ghost} className={`${s.hang} ${s.ghost}`} aria-hidden>
          <Hanging v={carried} />
        </div>
      )}
    </div>
  );
}

/** Mặt thẻ treo: câu hỏi nằm ở ĐÁY (phần lộ ra lúc treo), ai hỏi và lúc nào ở trên nó (lộ khi hover). */
function Hanging({ v }: { v: TicketView }) {
  const { created_by, created_at, priority, question } = v.ticket;
  return (
    <>
      <span className={s.hangTop}>
        <span>{created_by}</span>
        {priority === "high" && <b>High</b>}
        <When iso={created_at} />
      </span>
      <span className={s.hangQ}>{question}</span>
    </>
  );
}
