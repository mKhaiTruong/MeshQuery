"use client";
/**
 * Chồng lớp nội dung của chat-div, đổi lớp bằng "màn lụa": lớp mới lộ ra từ TRÊN xuống theo mép sóng (wave.ts),
 * một dải lụa mỏng mờ bám ngay sau mép; nội dung bên trong lớp mới tự hiện dần (CSS, panels.module.css `.rise`).
 * Lớp `home` (chat) luôn được giữ (không mất chữ đang gõ); các lớp khác dựng mới mỗi lần mở.
 */
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { waveFrames } from "./wave";
import s from "./panels.module.css";

const SILK_MS = 950;

type Shown<V> = { cur: V; curGen: number; prev: V | null; prevGen: number };

export function SilkStack<V extends string>({
  view,
  home,
  render,
  reduced,
}: {
  view: V;
  home: V;
  render: (v: V) => ReactNode;
  reduced: boolean;
}) {
  const [shown, setShown] = useState<Shown<V>>({ cur: view, curGen: 0, prev: null, prevGen: 0 });
  // Đổi view → lớp đang hiện thành lớp "rời đi" (nằm dưới), lớp mới phủ lên (cập nhật ngay trong render).
  if (view !== shown.cur) setShown({ cur: view, curGen: shown.curGen + 1, prev: shown.cur, prevGen: shown.curGen });

  const box = useRef<HTMLDivElement>(null);
  const homeRef = useRef<HTMLDivElement>(null);
  const curRef = useRef<HTMLDivElement>(null);
  const silkRef = useRef<HTMLDivElement>(null);
  const seamRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const gen = shown.curGen;
    if (gen === 0) return;
    const done = () => setShown((x) => (x.curGen === gen ? { ...x, prev: null } : x));
    const el = shown.cur === home ? homeRef.current : curRef.current;
    if (!el || !box.current || reduced) {
      done();
      return;
    }
    const { width: w, height: h } = box.current.getBoundingClientRect();
    const amp = 14;
    const band = 110; // độ dày dải lụa
    // cả 3 lớp (nội dung, lụa, đường mép) đi CÙNG quãng → mép nội dung, lụa và đường viền luôn khớp nhau
    const base = { w, h, origin: [0, 0] as [number, number], dir: [0, 1] as [number, number], reach: h, amp, span: h + band + 4 * amp, wavelength: Math.max(260, w / 2.2) };
    const timing = { duration: SILK_MS, easing: "linear" };
    const anims = [
      el.animate({ clipPath: waveFrames(base) }, timing),
      silkRef.current?.animate({ clipPath: waveFrames({ ...base, band, trail: 0.9 }) }, timing),
      seamRef.current?.animate({ clipPath: waveFrames({ ...base, band: 2 }) }, timing),
    ];
    anims[0]?.finished.then(done).catch(() => undefined);
    return () => anims.forEach((a) => a?.cancel());
  }, [shown.curGen]); // chỉ chạy khi có lượt đổi lớp mới

  const layer = (v: V) => (v === shown.cur ? "cur" : v === shown.prev ? "prev" : "off");
  return (
    <div ref={box} className={s.stack}>
      <div ref={homeRef} className={s.layer} data-layer={layer(home)} aria-hidden={layer(home) !== "cur"}>
        {render(home)}
      </div>
      {shown.prev !== null && shown.prev !== home && (
        <div key={`${shown.prev}:${shown.prevGen}`} className={s.layer} data-layer="prev" aria-hidden>
          {render(shown.prev)}
        </div>
      )}
      {shown.cur !== home && (
        <div key={`${shown.cur}:${shown.curGen}`} ref={curRef} className={s.layer} data-layer="cur">
          {render(shown.cur)}
        </div>
      )}
      <div ref={silkRef} className={s.silk} aria-hidden />
      <div ref={seamRef} className={s.seam} aria-hidden />
    </div>
  );
}
