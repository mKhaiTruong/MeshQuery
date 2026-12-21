"use client";
/**
 * Đồng hồ quỹ đạo của clock-div (/manager). Giữa: giờ HH : MM. Quanh: 00 → 59 hiện dần theo từng giây (ngược chiều kim),
 * mỗi số kéo 1 sợi dây về tâm; sang phút mới bắt đầu lại.
 *
 * Dây "thở" (Khuê 2026-12-21): mỗi sợi đung đưa + 2 lớp gợn sóng chạy dọc thân (2 đầu ghim chặt, biên độ phập phồng
 * theo thời gian cho mềm), và độ sáng dây lên xuống nhẹ thành sóng chạy dọc dây như đang thở (không có vệt đậm).
 * Hiệu năng (trace 2026-12-21): animate stroke của 60 path SVG = vẽ lại cả SVG mỗi frame → giật nhất trang. Nên dây
 * vẽ bằng 1 <canvas> + 1 vòng rAF: mỗi frame 1 lần xoá + gom nét theo độ mờ (≤ ~20 lần stroke, không shadowBlur),
 * chặn ở ~60fps (chuyển động chậm, màn 120Hz không cần vẽ mỗi 8ms). Chữ số + giờ vẫn là SVG, chỉ đổi mỗi giây.
 * SVG chia lớp: TĨNH (số đã xong + giờ), ĐỘNG (chỉ số của giây hiện tại, layer GPU riêng), PHAI (sang phút mới:
 * bộ số cũ mờ đi bằng opacity). Dây của phút cũ mờ đi trong canvas cùng nhịp 0.6s.
 */
import { useEffect, useRef, useState, type RefObject } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import s from "./clock.module.css";

const N = 60;
const R = 205; // bán kính quỹ đạo số giây (viewBox 456×456, tâm 0,0)
const VIEW = 456;
const VB = "-228 -228 456 456";
const HUB = { x: 0, y: 10 }; // nơi mọi sợi dây hội tụ: ngay dưới dấu ":" của giờ
const pad = (n: number) => String(n).padStart(2, "0");

const SEG = 24; // số đoạn lấy mẫu 1 sợi dây (gợn sóng cần điểm giữa thân dây)
const STRING_W = 0.6; // bề dày dây, đơn vị viewBox
const STRING_A = 0.28;
const DRAW_MS = 700; // dây của giây mới kéo từ số về tâm
const FADE_MS = 600; // sang phút mới: dây cũ mờ đi
const LEVELS = 8; // lượng tử hoá độ sáng → gom mọi khúc cùng mức vào 1 lần stroke
const TURN_MS = 600; // mỗi giây vòng số xoay 6° theo chiều kim trong chừng này
const MIN_FRAME_MS = 12; // 120Hz → vẽ mỗi frame thứ 2; 60Hz → mọi frame
const TAU = Math.PI * 2;

/** Số giả ngẫu nhiên cố định theo (giây, khoá): mỗi sợi 1 nhịp riêng nhưng lần nào tải trang cũng giống nhau. */
const hash = (i: number, k: number) => {
  const v = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return v - Math.floor(v);
};

/** Giây i: 00 ở hướng ~1 giờ, chạy NGƯỢC chiều kim đồng hồ (05 ở đỉnh, 20 bên trái). Toạ độ SVG (y hướng xuống). */
const ORBIT = Array.from({ length: N }, (_, i) => {
  const a = ((60 + 6 * i) * Math.PI) / 180;
  const at = (r: number) => ({ x: r * Math.cos(a), y: -r * Math.sin(a) });
  const label = at(R);
  const from = at(R - 16);
  // Dây cong: điểm điều khiển lệch vuông góc khỏi dây cung, độ cong khác nhau từng giây (cố định; tính ở sample()).
  const bend = Math.sin(i * 2.39) * 0.17;
  return {
    label,
    fx: from.x,
    fy: from.y,
    bend,
    swayAmp: 3 + 3 * hash(i, 1),
    swayW: TAU / (4 + 3 * hash(i, 2)), // chu kỳ 4–7s
    swayPh: TAU * hash(i, 3),
    // Sóng chính (dài, chậm) + sóng phụ (ngắn, nhanh hơn): chồng 2 lớp → thân dây uốn mềm, không cứng như 1 hình sin.
    waveAmp: 3.2 + 1.8 * hash(i, 4),
    waveK: TAU * (0.9 + 0.5 * hash(i, 5)), // ~0.9–1.4 bước sóng trên thân dây
    waveW: TAU / (3.5 + 2 * hash(i, 6)),
    wavePh: TAU * hash(i, 7),
    wave2Amp: 1.2 + 0.8 * hash(i, 11),
    wave2K: TAU * (2 + 0.8 * hash(i, 12)),
    wave2W: TAU / (2 + 1.2 * hash(i, 13)),
    wave2Ph: TAU * hash(i, 14),
    swellW: TAU / (5 + 4 * hash(i, 15)), // biên độ sóng phập phồng 60–100%, chu kỳ 5–9s
    swellPh: TAU * hash(i, 16),
    // Độ sáng "thở": 1 sóng sáng chạy từ số về tâm (~0.7–1.1 bước sóng / dây), cả sợi sáng lên / dịu xuống theo nhịp riêng.
    glowK: TAU * (0.7 + 0.4 * hash(i, 8)),
    glowW: TAU / (4 + 3 * hash(i, 9)),
    glowPh: TAU * hash(i, 10),
    breathW: TAU / (6 + 4 * hash(i, 17)),
    breathPh: TAU * hash(i, 18),
  };
});

type Ctx = CanvasRenderingContext2D;

/**
 * Góc xoay vòng số (độ, theo chiều kim): mỗi giây +6° (1/60 vòng), xoay trong TURN_MS đầu giây.
 * Số mọc NGƯỢC chiều kim, vòng xoay THEO chiều kim → số giây mới nhất luôn hiện đúng 1 chỗ (hướng ~1 giờ).
 * Tính thuần từ đồng hồ máy → canvas (đầu dây) và lớp số (CSS transform) luôn khớp nhau.
 */
function orbitTurn(nowMs: number, motion: boolean) {
  const sec = Math.floor(nowMs / 1000) % 60;
  const f = motion ? easeInOut(Math.min(1, (nowMs % 1000) / TURN_MS)) : 1;
  return 6 * (sec - 1 + f); // giây 0: -6° → 0° (= 354° → 360°), không quay ngược cả vòng
}

/** Lấy mẫu sợi i vào out (SEG+1 điểm). Đầu số xoay theo vòng (rc, rs = cos / sin góc), đầu tâm đứng yên.
 *  motion = false → đúng đường cong gốc, không đung đưa. */
function sample(i: number, t: number, breath: number, motion: boolean, rc: number, rs: number, out: Float32Array) {
  const o = ORBIT[i];
  const fx = o.fx * rc - o.fy * rs;
  const fy = o.fx * rs + o.fy * rc;
  const dx = HUB.x - fx;
  const dy = HUB.y - fy;
  const len = Math.hypot(dx, dy);
  const nx = -dy / len; // pháp tuyến của dây cung: hướng đung đưa / gợn
  const ny = dx / len;
  const sw = motion ? o.swayAmp * breath * Math.sin(o.swayW * t + o.swayPh) : 0;
  const cx = fx + dx / 2 - dy * o.bend + nx * sw;
  const cy = fy + dy / 2 + dx * o.bend + ny * sw;
  const base = i * (SEG + 1) * 2;
  const swell = motion ? 0.6 + 0.4 * (0.5 + 0.5 * Math.sin(o.swellW * t + o.swellPh)) : 0;
  for (let j = 0; j <= SEG; j++) {
    const u = j / SEG;
    const v = 1 - u;
    let x = v * v * fx + 2 * v * u * cx + u * u * HUB.x;
    let y = v * v * fy + 2 * v * u * cy + u * u * HUB.y;
    if (motion) {
      // Sóng chạy từ số về tâm; bao sin(πu) = 0 ở 2 đầu → đầu số và đầu tâm đứng yên.
      const off =
        swell *
        Math.sin(Math.PI * u) *
        (o.waveAmp * Math.sin(o.waveK * u - o.waveW * t + o.wavePh) + o.wave2Amp * Math.sin(o.wave2K * u - o.wave2W * t + o.wave2Ph));
      x += nx * off;
      y += ny * off;
    }
    out[base + 2 * j] = x;
    out[base + 2 * j + 1] = y;
  }
}

/** Thêm vào path khúc [a, b] (0 = đầu số, 1 = tâm) của sợi i, nội suy giữa các điểm mẫu. */
function tracePart(ctx: Ctx, p: Float32Array, i: number, a: number, b: number) {
  const base = i * (SEG + 1) * 2;
  const at = (f: number) => {
    const j = Math.min(Math.floor(f), SEG - 1);
    const r = f - j;
    const k = base + 2 * j;
    return [p[k] + (p[k + 2] - p[k]) * r, p[k + 1] + (p[k + 3] - p[k + 1]) * r] as const;
  };
  const fa = a * SEG;
  const fb = b * SEG;
  const [x0, y0] = at(fa);
  ctx.moveTo(x0, y0);
  for (let j = Math.floor(fa) + 1; j < fb; j++) ctx.lineTo(p[base + 2 * j], p[base + 2 * j + 1]);
  const [x1, y1] = at(fb);
  ctx.lineTo(x1, y1);
}

const easeOut = (x: number) => 1 - (1 - x) * (1 - x);
const easeInOut = (x: number) => 0.5 - 0.5 * Math.cos(Math.PI * x);

/** Lớp dây: canvas tự chạy theo Date.now() (không cần React re-render mỗi frame). */
function Strings({ reduced, ring }: { reduced: boolean; ring: RefObject<HTMLDivElement | null> }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext("2d");
    if (!cv || !ctx) return;
    const motion = !reduced;
    const pts = new Float32Array(N * (SEG + 1) * 2);
    const buckets: number[][] = Array.from({ length: LEVELS }, () => []); // [i, a, b, …] theo mức sáng
    const startMinute = Math.floor(Date.now() / 60000); // phút đầu tiên không có dây cũ để mờ
    let scale = 1;
    let ink = "#1a0f0a";
    // 3 lớp nét của vệt sáng (quầng rộng → thân → lõi); alpha 0 = bỏ lớp đó.
    let layers: { color: string; width: number; alpha: number }[] = [];

    // Màu từ biến CSS (đổi theo Invert Color): đọc lại khi <main data-inverted> đổi, không đọc mỗi frame.
    const readColors = () => {
      const cs = getComputedStyle(cv);
      const v = (name: string, dflt: string) => cs.getPropertyValue(name).trim() || dflt;
      ink = v("--clock-ink", ink);
      layers = ["glow", "body", "light"]
        .map((k) => ({
          color: v(`--string-${k}`, "#ffffff"),
          width: parseFloat(v(`--string-${k}-width`, "1")),
          alpha: parseFloat(v(`--string-${k}-alpha`, "0")),
        }))
        .filter((l) => l.alpha > 0);
    };
    // clientWidth = kích thước layout, KHÔNG tính transform scale lúc OPEN → canvas không đổi cỡ khi mở / đóng.
    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = Math.round(cv.clientWidth * dpr);
      if (!w) return;
      if (cv.width !== w) cv.width = cv.height = w;
      scale = w / VIEW;
    };

    const draw = (now: number) => {
      const t = now / 1000;
      const ms = Date.now() % 60000;
      const sec = Math.floor(ms / 1000);
      const fading = motion && Math.floor(Date.now() / 60000) > startMinute && ms < FADE_MS;
      const breath = motion ? 0.8 + 0.2 * Math.sin((TAU * t) / 6.5) : 1; // nhịp thở chung, rất nhẹ
      const W = cv.width;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, W, W);
      ctx.setTransform(scale, 0, 0, scale, W / 2, W / 2);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      const deg = orbitTurn(Date.now(), motion);
      const rad = (deg * Math.PI) / 180;
      const rc = Math.cos(rad);
      const rs = Math.sin(rad);
      // Vòng số xoay theo --turn, từng số xoay ngược --turn để luôn đứng thẳng (như cabin vòng đu quay).
      // Mọi thứ là transform trên layer riêng → compositor làm, không vẽ lại chữ; mỗi frame chỉ ghi 1 biến CSS.
      const turn = `${deg.toFixed(2)}deg`;
      if (ring.current && ring.current.style.getPropertyValue("--turn") !== turn) ring.current.style.setProperty("--turn", turn);
      const count = fading ? N : sec + 1;
      for (let i = 0; i < count; i++) sample(i, t, breath, motion, rc, rs, pts);

      ctx.strokeStyle = ink;
      ctx.lineWidth = STRING_W;
      if (fading) {
        ctx.globalAlpha = STRING_A * (1 - easeOut(ms / FADE_MS));
        ctx.beginPath();
        for (let i = 0; i < N; i++) tracePart(ctx, pts, i, 0, 1);
        ctx.stroke();
      }
      // Dây đã xong + dây của giây hiện tại (đang kéo về tâm), chung 1 lần stroke.
      ctx.globalAlpha = STRING_A * (motion ? 0.92 + 0.08 * breath : 1);
      ctx.beginPath();
      for (let i = 0; i < sec; i++) tracePart(ctx, pts, i, 0, 1);
      const p = motion ? easeOut(Math.min(1, (ms % 1000) / DRAW_MS)) : 1;
      if (p > 0) tracePart(ctx, pts, sec, 0, p);
      ctx.stroke();
      if (!motion) return;

      // Dây thở: mỗi khúc 1 mức sáng = sóng sáng chạy dọc dây × nhịp thở của cả sợi; mờ dần về 2 đầu (tâm hội tụ
      // 60 sợi → không để sáng dồn thành đốm). Khúc cùng mức gom chung 1 lần stroke.
      for (const b of buckets) b.length = 0;
      for (let i = 0; i < sec; i++) {
        const o = ORBIT[i];
        const breathe = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(o.breathW * t + o.breathPh));
        for (let j = 0; j < SEG; j++) {
          const u = (j + 0.5) / SEG;
          const ends = Math.min(1, u * 5) * Math.min(1, (1 - u) * 3);
          const wave = 0.5 + 0.5 * Math.sin(o.glowK * u - o.glowW * t + o.glowPh);
          const level = Math.round(breathe * ends * wave * wave * LEVELS) - 1;
          if (level >= 0) buckets[level].push(i, j / SEG, (j + 1) / SEG);
        }
      }
      // Quầng (nét rộng, mờ) trước, lõi (nét mảnh, sáng) sau; mỗi lớp × mỗi mức sáng = 1 lần stroke.
      ctx.lineCap = "butt";
      for (const { color, width, alpha } of layers) {
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        for (let q = 0; q < LEVELS; q++) {
          const list = buckets[q];
          if (!list.length) continue;
          ctx.globalAlpha = (alpha * (q + 1)) / LEVELS;
          ctx.beginPath();
          for (let n = 0; n < list.length; n += 3) tracePart(ctx, pts, list[n], list[n + 1], list[n + 2]);
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
    };

    readColors();
    resize();
    draw(performance.now());
    const ro = new ResizeObserver(() => {
      resize();
      draw(performance.now());
    });
    ro.observe(cv);
    const main = cv.closest("main");
    const mo = new MutationObserver(() => {
      readColors();
      draw(performance.now());
    });
    if (main) mo.observe(main, { attributes: true, attributeFilter: ["data-inverted"] });

    let raf = 0;
    let timer = 0;
    let last = 0;
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      if (now - last < MIN_FRAME_MS) return;
      last = now;
      draw(now);
    };
    // Giảm chuyển động: dây đứng yên, chỉ vẽ lại 1 lần mỗi giây (canh mép giây như đồng hồ).
    const tick = () => {
      draw(performance.now());
      timer = window.setTimeout(tick, 1000 - (Date.now() % 1000) + 8);
    };
    const start = () => {
      if (document.hidden) return;
      if (motion) raf = requestAnimationFrame(frame);
      else tick();
    };
    const stop = () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
    const onVisible = () => (document.hidden ? stop() : (stop(), start()));
    document.addEventListener("visibilitychange", onVisible);
    start();
    return () => {
      stop();
      ro.disconnect();
      mo.disconnect();
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [reduced]);
  return <canvas ref={ref} className={s.strings} aria-hidden />;
}

export function OrbitClock() {
  const reduced = useReducedMotion();
  const ring = useRef<HTMLDivElement>(null);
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
  // Số giây là chữ HTML (không phải SVG) để từng số xoay ngược riêng mà không vẽ lại: vị trí theo % của khung vuông.
  const label = (i: number, cls: string, key: string | number = i) => (
    <span
      key={key}
      className={cls}
      style={{ left: `${(50 + (ORBIT[i].label.x / VIEW) * 100).toFixed(2)}%`, top: `${(50 + (ORBIT[i].label.y / VIEW) * 100).toFixed(2)}%` }}
    >
      {pad(i)}
    </span>
  );
  return (
    <div className={s.clockStack}>
      <Strings reduced={reduced} ring={ring} />
      {/* Vòng số: 3 lớp SVG (tĩnh / số mới / phai) cùng xoay 6° mỗi giây (Strings ghi transform). Giờ ở giữa không xoay. */}
      <div ref={ring} className={s.ring} aria-hidden>
        {ORBIT.map((_, i) => (i < sec ? label(i, s.sec) : null))}
        {sec >= 0 && label(sec, s.secLive, `live-${sec}`)}
        {rolled > 0 && sec === 0 && (
          <div key={rolled} className={`${s.ringLayer} ${s.clockFade}`}>
            {ORBIT.map((_, i) => label(i, s.sec))}
          </div>
        )}
      </div>
      <svg className={`${s.clock} ${s.clockLayer}`} viewBox={VB} role="img" aria-label={now ? `It is ${hh}:${mm}` : "Clock"}>
        {now && (
          <text className={s.time} x="0" y="0">
            {hh}
            <tspan className={s.colon} dx="6">:</tspan>
            <tspan dx="6">{mm}</tspan>
          </text>
        )}
      </svg>
    </div>
  );
}
