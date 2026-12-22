"use client";
/**
 * menu-div (khung phải khi chưa OPEN): mỗi mục là 1 "kênh TV" có ảnh banner tạm (public/manager/, xem CREDITS.md).
 * Nội dung kênh chỉ là ảnh, KHÔNG bấm vào trong được. Cuộn (hoặc ↑ ↓) để đổi kênh: ảnh trượt dọc chậm, wheel chữ
 * + thước vạch trượt cùng nhịp. Bấm vào menu-div = chọn kênh đang hiện: Chat → OPEN ngay (lớp TV tan trong lúc mở),
 * Result → giữ chỗ cho nội dung sau (Khuê 2026-12-22), bấm chưa làm gì.
 * Lớp TV cũ (hạt nhiễu + vạch quét + viền tối) chỉ có ở đây. Hạt nhiễu = 1 ô PNG vẽ 1 lần bằng canvas, chỉ dịch layer
 * (composited, không vẽ lại), nên gần như không tốn.
 * Ảnh tham khảo: design/refs/ (ảnh chụp 2026-12-21 20:21).
 */
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type WheelEvent } from "react";
import s from "./menu.module.css";

export type Channel = "chat" | "result";

const CHANNELS = [
  { id: "chat", no: "01", kicker: "Ask your data", name: "Chat", tag: "LIVE", image: "/manager/channel-chat.jpg" },
  { id: "result", no: "02", kicker: "Diagrams", name: "Result", tag: "SOON", image: "/manager/channel-result.jpg" },
] as const satisfies readonly { id: Channel; no: string; kicker: string; name: string; tag: string; image: string }[];

// Số chốt bằng design/labs/menu-lab.html (2026-12-22).
const ITEM_STEP = 80; // px giữa 2 mục trên wheel; thước vạch trượt đúng bằng chừng này mỗi lần đổi
const TICK_GAP = 10; // px giữa 2 vạch → mỗi mục cách nhau ITEM_STEP / TICK_GAP = 8 vạch
const TICKS = 41; // đủ dài để trượt qua mọi kênh mà 2 đầu thước không lộ
const WHEEL_STEP = 100; // cộng dồn deltaY tới ngưỡng này mới đổi 1 kênh (trackpad bắn rất nhiều sự kiện nhỏ)
const WHEEL_LOCK_MS = 500; // nghỉ sau mỗi lần đổi, khỏi trượt qua nhiều kênh 1 lúc
const SETTLE_MS = 500; // ngừng cuộn chừng này (touchpad còn bắn quán tính ~1s) → banner giữa phóng to lại kín khung

export function MenuDiv({ hidden, onPick }: { hidden: boolean; onPick: (c: Channel) => void }) {
  const [sel, setSel] = useState(0);
  // Đang lướt: vừa cuộn là cả dải banner thu nhỏ thành thẻ cùng cỡ; ngừng cuộn SETTLE_MS → thẻ giữa phóng to kín khung.
  const [browsing, setBrowsing] = useState(false);
  const settleTimer = useRef(0);
  const browse = () => {
    setBrowsing(true);
    window.clearTimeout(settleTimer.current);
    settleTimer.current = window.setTimeout(() => setBrowsing(false), SETTLE_MS);
  };
  useEffect(() => () => window.clearTimeout(settleTimer.current), []);
  const acc = useRef(0);
  const lockUntil = useRef(0);
  const grain = useGrainTile();
  const ch = CHANNELS[sel];

  const step = (d: number) => setSel((i) => Math.min(CHANNELS.length - 1, Math.max(0, i + d)));
  const onWheel = (e: WheelEvent) => {
    browse();
    const now = performance.now();
    if (now < lockUntil.current) return;
    acc.current += e.deltaY;
    if (Math.abs(acc.current) < WHEEL_STEP) return;
    step(Math.sign(acc.current));
    acc.current = 0;
    lockUntil.current = now + WHEEL_LOCK_MS;
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      browse();
      step(e.key === "ArrowDown" ? 1 : -1);
    }
  };
  const pick = () => {
    onPick(ch.id); // ManagerOrbit bỏ qua kênh Result (giữ chỗ)
  };

  const items = (field: "kicker" | "name") =>
    CHANNELS.map((c, i) => (
      <span key={c.id} className={s.item} data-on={i === sel} style={{ "--off": i - sel } as CSSProperties}>
        {c[field]}
      </span>
    ));

  return (
    <button
      type="button"
      className={s.menu}
      data-hidden={hidden}
      data-browsing={browsing}
      tabIndex={hidden ? -1 : undefined}
      aria-hidden={hidden}
      onClick={pick}
      onWheel={onWheel}
      onKeyDown={onKey}
      aria-label={`${ch.name}, ${ch.kicker}${ch.id === "chat" ? "" : " (coming soon)"}. Scroll or use the arrow keys to switch.`}
      aria-disabled={ch.id !== "chat"}
      style={{ "--sel": sel, "--item-step": `${ITEM_STEP}px`, "--tick-gap": `${TICK_GAP}px`, "--grain": grain } as CSSProperties}
    >
      {/* Ảnh các kênh xếp dọc thành 1 dải. 2 lớp, 2 nhịp: .zoom thu / phóng cả dải (nhanh), .reel trượt dải (chậm). */}
      <span className={s.zoom} aria-hidden>
        <span className={s.reel}>
          {CHANNELS.map((c, i) => (
            <span key={c.id} className={s.slide} data-on={i === sel} style={{ backgroundImage: `url(${c.image})` }} />
          ))}
        </span>
      </span>
      <span className={s.tv} aria-hidden>
        <span className={s.grain} />
      </span>

      <span className={s.no} aria-hidden>
        {ch.no}
      </span>
      <span className={s.tag} aria-hidden>
        {ch.tag}
      </span>
      <span className={s.wheel} aria-hidden>
        <span className={`${s.col} ${s.left}`}>{items("kicker")}</span>
        <span className={s.ruler}>
          <span className={s.rulerTrack}>
            {Array.from({ length: TICKS }, (_, i) => (
              <span key={i} className={s.tick} />
            ))}
          </span>
          <span className={s.needle} />
        </span>
        <span className={`${s.col} ${s.right}`}>{items("name")}</span>
      </span>
    </button>
  );
}

/** Ô nhiễu 160×160 vẽ 1 lần (xám ngẫu nhiên) → data URL cho CSS. */
function useGrainTile() {
  const [url, setUrl] = useState("none");
  useEffect(() => {
    const n = 160;
    const c = document.createElement("canvas");
    c.width = c.height = n;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    const img = ctx.createImageData(n, n);
    for (let i = 0; i < img.data.length; i += 4) {
      const v = Math.random() * 255;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    setUrl(`url(${c.toDataURL("image/png")})`);
  }, []);
  return url;
}
