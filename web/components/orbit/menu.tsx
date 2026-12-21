"use client";
/**
 * menu-div (thay chat-div khi chưa OPEN): mỗi mục là 1 "kênh TV". Nội dung kênh chỉ là ảnh tĩnh, KHÔNG bấm vào trong được.
 * Cuộn (hoặc ↑ ↓) để đổi kênh qua wheel picker ở giữa; bấm vào menu-div = chọn kênh đang hiện.
 * Chat → OPEN (chat-div thật). Result → chưa làm gì (để sau).
 * Ảnh tham khảo: design/refs/ (ảnh chụp 2026-12-21 20:21): ảnh nền + lớp hạt nhiễu kiểu đài TV cũ, wheel 3 cột.
 */
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type WheelEvent } from "react";
import s from "./menu.module.css";

export type Channel = "chat" | "result";

const CHANNELS = [
  { id: "chat", no: "01", kicker: "Hỏi dữ liệu", name: "Chat", tag: "LIVE" },
  { id: "result", no: "02", kicker: "Biểu đồ", name: "Result", tag: "SOON" },
] as const satisfies readonly { id: Channel; no: string; kicker: string; name: string; tag: string }[];

const TICKS = 9; // thước vạch giữa 2 cột; vạch giữa dài = mục đang chọn
const WHEEL_STEP = 40; // cộng dồn deltaY tới ngưỡng này mới đổi 1 kênh (trackpad bắn rất nhiều sự kiện nhỏ)
const WHEEL_LOCK_MS = 450; // nghỉ sau mỗi lần đổi, khỏi trượt qua nhiều kênh 1 lúc
const CLEAR_MS = 420; // bấm chọn: lớp TV tan + hình nét lại, xong mới OPEN (khớp .menu[data-clearing] trong CSS)

export function MenuDiv({ onPick, reduced }: { onPick: (c: Channel) => void; reduced: boolean }) {
  const [sel, setSel] = useState(0);
  const [clearing, setClearing] = useState(false);
  const [flips, setFlips] = useState(0); // số lần đổi kênh: key cho nhịp nhiễu, chạy lại mỗi lần đổi
  const acc = useRef(0);
  const lockUntil = useRef(0);
  const ch = CHANNELS[sel];

  const step = (d: number) => {
    const next = Math.min(CHANNELS.length - 1, Math.max(0, sel + d));
    if (next === sel || clearing) return;
    setSel(next);
    setFlips((f) => f + 1);
  };
  const onWheel = (e: WheelEvent) => {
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
      step(e.key === "ArrowDown" ? 1 : -1);
    }
  };
  const pick = () => {
    if (ch.id !== "chat" || clearing) return; // Result: để sau
    if (reduced) onPick("chat");
    else setClearing(true);
  };
  useEffect(() => {
    if (!clearing) return;
    const id = window.setTimeout(() => onPick("chat"), CLEAR_MS);
    return () => window.clearTimeout(id);
  }, [clearing, onPick]);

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
      data-channel={ch.id}
      data-clearing={clearing}
      onClick={pick}
      onWheel={onWheel}
      onKeyDown={onKey}
      aria-label={`${ch.name}, ${ch.kicker}${ch.id === "chat" ? "" : " (sắp có)"}. Cuộn hoặc dùng phím mũi tên để đổi mục.`}
      aria-disabled={ch.id !== "chat"}
    >
      <span className={s.screen} aria-hidden>
        {CHANNELS.map((c, i) => (
          <span key={i === sel ? `${c.id}:${flips}` : c.id} className={s.channel} data-on={i === sel}>
            {c.id === "chat" ? <ChatStill /> : <ResultStill />}
          </span>
        ))}
      </span>
      <span className={s.tv} aria-hidden>
        <span className={s.grain} />
      </span>
      {/* Đổi kênh: key mới → dựng lại → chạy lại 1 nhịp nhiễu (lần đầu vào trang không nháy). */}
      {flips > 0 && <span key={flips} className={s.flash} aria-hidden />}

      <span className={s.no} aria-hidden>
        {ch.no}
      </span>
      <span className={s.tag} aria-hidden>
        {ch.tag}
      </span>
      <span className={s.wheel} aria-hidden>
        <span className={`${s.col} ${s.left}`}>{items("kicker")}</span>
        <span className={s.ruler}>
          {Array.from({ length: TICKS }, (_, i) => (
            <span key={i} className={s.tick} data-mid={i === (TICKS - 1) / 2} />
          ))}
        </span>
        <span className={`${s.col} ${s.right}`}>{items("name")}</span>
      </span>
    </button>
  );
}

/** Ảnh tĩnh kênh Chat: 1 lượt hỏi đáp mẫu + ô hỏi (trang trí, không tương tác). */
function ChatStill() {
  return (
    <span className={s.chatStill}>
      <span className={`${s.bubble} ${s.mine}`}>Chi phí quảng cáo Facebook tháng 11 là bao nhiêu?</span>
      <span className={s.bubble}>Đã nhận. Analyst sẽ kiểm tra rồi gửi báo cáo cho bạn.</span>
      <span className={s.askBar} />
    </span>
  );
}

/** Ảnh tĩnh kênh Result: biểu đồ cột + đường (trang trí). */
function ResultStill() {
  const bars = [38, 62, 47, 80, 66, 92, 74, 58];
  const line = bars.map((v, i) => `${i ? "L" : "M"}${60 + i * 70} ${300 - v * 2.4 - 20}`).join(" ");
  return (
    <svg className={s.resultStill} viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice">
      {[80, 140, 200, 260].map((y) => (
        <line key={y} x1="30" x2="610" y1={y} y2={y} className={s.grid} />
      ))}
      {bars.map((v, i) => (
        <rect key={i} x={40 + i * 70} y={300 - v * 2.4} width="40" height={v * 2.4} rx="6" className={s.bar} />
      ))}
      <path d={line} className={s.line} />
    </svg>
  );
}
