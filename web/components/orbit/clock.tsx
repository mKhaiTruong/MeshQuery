"use client";
/**
 * Đồng hồ quỹ đạo của clock-div (/manager). Giữa: giờ HH : MM. Quanh: 00 → 59 hiện dần theo từng giây (ngược chiều kim,
 * 00 ở hướng 9 giờ như ảnh ref), mỗi số kéo 1 sợi dây về tâm; sang phút mới bắt đầu lại.
 *
 * Dây = quả lắc (Khuê chốt 2026-12-22 bằng design/labs/clock-lab.html, mọi hằng số dưới đây lấy từ lab): mỗi sợi là
 * bezier bậc 3, 2 đầu ghim, thân võng qua lại theo cos như quả lắc. Mỗi sợi 1 kiểu riêng (hash cố định theo giây):
 * pha, hướng lắc (nghiêng tới ±90° so với trục ngang màn hình), biên độ, chu kỳ → cả bó không đánh cùng 1 phía.
 * Dây mới quăng ra với 1 vòng võng to rồi dịu dần (dao động tắt dần ~2.5s).
 * Ánh sáng chạy (Khuê 2026-12-22, thay cho ánh sáng thở; số chốt trong lab, theme tối): 1 khúc sáng dài LIGHT_LEN
 * chạy từ TÂM (u = 1) ra đầu số (u = 0) trong LIGHT_TRAVEL_S giây, nghỉ LIGHT_GAP_S rồi lặp lại; ngoài khúc chỉ còn màu
 * xám của dây. Tâm khúc đi từ 1 + L/2 tới -L/2 → khúc vào từ quá tâm và ra hẳn ngoài đầu số, lặp lại không giật. Mép
 * khúc mềm theo nửa cos (LIGHT_FEATHER = 1: cả khúc là 1 vòm). RAND_LIGHT = lệch pha từng sợi. Độ sáng = alpha của
 * từng lớp trong clock.module.css (độ đậm / bề dày dây cũng ở đó, riêng theo theme; chốt ở lab v5).
 * Hiệu năng (trace 2026-12-21): animate stroke của 60 path SVG = vẽ lại cả SVG mỗi frame → giật nhất trang. Nên dây
 * vẽ bằng 1 <canvas> + 1 vòng rAF: mỗi frame 1 lần xoá + gom nét theo độ sáng (≤ ~26 lần stroke, không shadowBlur),
 * chặn ở ~60fps (chuyển động chậm, màn 120Hz không cần vẽ mỗi 8ms). Chữ số + giờ vẫn là SVG, chỉ đổi mỗi giây.
 * SVG chia lớp: TĨNH (số đã xong + giờ), ĐỘNG (chỉ số của giây hiện tại, layer GPU riêng), PHAI (sang phút mới:
 * bộ số cũ bị hút về tâm, xem SUCK_MS). Dây của phút cũ rút ngắn trong canvas cùng nhịp.
 */
import { useEffect, useRef, useState, type CSSProperties, type RefObject } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import s from "./clock.module.css";

const N = 60;
const R = 185; // bán kính quỹ đạo số giây (viewBox 456×456, tâm 0,0). Khuê 2026-12-22: thu nhỏ (cũ 205), giờ giữ cỡ
const VIEW = 456;
const VB = "-228 -228 456 456";
const HUB = { x: 0, y: 10 }; // nơi mọi sợi dây hội tụ: ngay dưới dấu ":" của giờ
const pad = (n: number) => String(n).padStart(2, "0");

const SEG = 32; // số đoạn lấy mẫu 1 sợi dây
const DRAW_MS = 700; // dây của giây mới kéo từ số về tâm
// Sang phút mới (Khuê 2026-12-22): 60 số bị HÚT về tâm theo thứ tự ngẫu nhiên (cố định theo giây) trong SUCK_MS đầu
// giây 00: mỗi số hút trong SUCK_ONE_MS, dây rút ngắn từ đầu số về tâm, số bay về tâm + nhỏ dần (CSS .secSuck cùng
// delay / thời lượng / easing). Hút xong 00 mới hiện (CSS .secLate) và dây của nó kéo về tâm trong phần còn lại của giây.
const SUCK_MS = 700;
const SUCK_ONE_MS = 320;
/** Lúc bắt đầu bị hút của số i (ms tính từ đầu giây 00). */
const suckDelay = (i: number) => hash(i, 12) * (SUCK_MS - SUCK_ONE_MS);
/** Tiến độ hút 0..1 của số i, ease-in (chậm rồi vụt vào) = cubic-bezier(0.55, 0, 1, 0.45) của CSS. */
const suckAt = (i: number, ms: number) => {
  const x = Math.min(1, Math.max(0, (ms - suckDelay(i)) / SUCK_ONE_MS));
  return x * x * x;
};
// Quả lắc (giá trị chốt từ lab). Đổi số → thử ở design/labs/clock-lab.html trước.
const PEND_AMP = 0.2; // độ võng tối đa, tỉ lệ độ dài dây
const PEND_PERIOD_S = 3; // trái → phải → trái
const PEND_LAG = 1; // lệch pha lan dần quanh vòng (1 = cả vòng 1 chu kỳ)
const RAND_AMP = 0.5; // sợi lắc ít nhất còn 50% biên độ
const RAND_PERIOD = 0.2; // chu kỳ từng sợi ±10%
const RAND_DIR = 1; // hướng lắc nghiêng tới ±90°
const BEND = 0.04; // độ cong tĩnh khác nhau từng sợi
// Biên độ thở (lab v5): biên độ cả bó phồng / xẹp theo nhịp AMP_BREATH_S, lúc xẹp nhất còn (1 - AMP_BREATH).
const AMP_BREATH = 0.5;
const AMP_BREATH_S = 2;
const STR_PIECES = 12; // dây nhạt dần dọc thân (--string-ink-taper ≠ 0): chia 12 khúc, mỗi khúc 1 lần stroke
const THROW = 0.4; // dây mới: độ võng ban đầu (tỉ lệ độ dài dây), tắt dần
const SETTLE_S = 2.5; // sau chừng này giây dây mới coi như đã dịu
const LEVELS = 24; // lượng tử hoá độ sáng → gom mọi khúc cùng mức vào 1 lần stroke (nhiều mức = chuyển sáng mượt)
const LIGHT_SEG = 64; // số khúc tính độ sáng trên 1 dây (mịn hơn điểm mẫu hình dáng)
// Ánh sáng chạy (giá trị chốt từ design/labs/clock-lab.html, 2026-12-22).
const LIGHT_LEN = 0.6; // độ dài khúc sáng, tỉ lệ độ dài dây
const LIGHT_TRAVEL_S = 1.4; // khúc sáng chạy hết 1 dây trong chừng này
const LIGHT_GAP_S = 0; // nghỉ giữa 2 lượt
const LIGHT_FEATHER = 1; // 0 = mép cắt gọn; 1 = cả khúc là 1 vòm cos
const RAND_LIGHT = 0.1; // lệch pha từng sợi: 0 = cùng lúc; 1 = mỗi sợi 1 lúc bất kỳ trong nhịp
const LIGHT_CYCLE_S = LIGHT_TRAVEL_S + LIGHT_GAP_S;
const TURN_MS = 600; // mỗi giây vòng số xoay 6° theo chiều kim trong chừng này
// Né chuột (Khuê 2026-12-22): chuột tới gần dây → khúc dây gần chuột võng sang phía kia (chuông Gauss quanh điểm gần
// nhất, 2 đầu vẫn ghim), rồi trôi về khi chuột đi. Đơn vị viewBox 456 (~1px ở cỡ đồng hồ hiện tại).
// Số chỉnh ở design/labs/clock-lab.html v8 (mục né chuột).
const DODGE_R = 30; // chuột trong bán kính này mới đẩy (Khuê: né xa hơn, cũ 22)
const DODGE_P = 1; // độ gắt: né = AMP × (1 - d/R)^P
const DODGE_AMP = 16; // độ né tối đa (cũ 8)
const DODGE_W = 0.2; // bề rộng khúc võng, tỉ lệ độ dài dây
const DODGE_K_IN = 0.18; // tốc độ né (lò xo)
const DODGE_K_OUT = 0.18; // tốc độ trôi về
const DODGE_BOUNCE = 0; // nảy: 0 = về êm; > 0 = rung qua lại vài nhịp như dây đàn
const HIDE_MS = 300; // = transition opacity của .strings / .ring khi compact (clock.module.css)
const MIN_FRAME_MS = 12; // 120Hz → vẽ mỗi frame thứ 2; 60Hz → mọi frame
const TAU = Math.PI * 2;

/** Số giả ngẫu nhiên cố định theo (giây, khoá): mỗi sợi 1 nhịp riêng nhưng lần nào tải trang cũng giống nhau. */
const hash = (i: number, k: number) => {
  const v = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return v - Math.floor(v);
};

/** Giây i: 00 ở hướng 9 giờ (180°), chạy NGƯỢC chiều kim đồng hồ. Toạ độ SVG (y hướng xuống). */
const START_DEG = 180;
const ORBIT = Array.from({ length: N }, (_, i) => {
  const a = ((START_DEG + 6 * i) * Math.PI) / 180;
  const at = (r: number) => ({ x: r * Math.cos(a), y: -r * Math.sin(a) });
  const label = at(R);
  const from = at(R - 16);
  // Dây cong: điểm điều khiển lệch vuông góc khỏi dây cung, độ cong khác nhau từng giây (cố định; tính ở sample()).
  const bend = Math.sin(i * 2.39) * BEND;
  // Quả lắc riêng của sợi i (hash cố định → tải lại trang vẫn y vậy).
  const dir = (hash(i, 9) - 0.5) * Math.PI * RAND_DIR;
  return {
    label,
    fx: from.x,
    fy: from.y,
    bend,
    amp: PEND_AMP * (1 - RAND_AMP * hash(i, 6)),
    w: TAU / (PEND_PERIOD_S * 1000 * (1 + RAND_PERIOD * (hash(i, 7) - 0.5))), // rad / ms
    ph: TAU * (PEND_LAG * (i / N) + hash(i, 8)),
    dirX: Math.cos(dir),
    dirY: Math.sin(dir),
    throwDir: hash(i, 5) < 0.5 ? -1 : 1,
    lightLag: RAND_LIGHT * hash(i, 10) * LIGHT_CYCLE_S, // giây
  };
});

type Ctx = CanvasRenderingContext2D;

/**
 * Góc xoay vòng số (độ, theo chiều kim): mỗi giây +6° (1/60 vòng), xoay trong TURN_MS đầu giây.
 * Số mọc NGƯỢC chiều kim, vòng xoay THEO chiều kim → số giây mới nhất luôn hiện đúng 1 chỗ (hướng 9 giờ).
 * Tính thuần từ đồng hồ máy → canvas (đầu dây) và lớp số (CSS transform) luôn khớp nhau.
 */
function orbitTurn(nowMs: number, motion: boolean) {
  const sec = Math.floor(nowMs / 1000) % 60;
  const f = motion ? easeInOut(Math.min(1, (nowMs % 1000) / TURN_MS)) : 1;
  return 6 * (sec - 1 + f); // giây 0: -6° → 0° (= 354° → 360°), không quay ngược cả vòng
}

/** Lấy mẫu sợi i vào out (SEG+1 điểm), bezier bậc 3 từ đầu số tới tâm. Đầu số xoay theo vòng (rc, rs = cos / sin
 *  góc), đầu tâm đứng yên. nowMs = giờ máy (quả lắc), age = số giây từ khi sợi mọc (dây mới võng to rồi dịu).
 *  motion = false → cong tĩnh. */
function sample(i: number, nowMs: number, age: number, motion: boolean, rc: number, rs: number, out: Float32Array) {
  const o = ORBIT[i];
  const fx = o.fx * rc - o.fy * rs;
  const fy = o.fx * rs + o.fy * rc;
  const dx = HUB.x - fx;
  const dy = HUB.y - fy;
  // Lệch theo pháp tuyến (-dy, dx), tính theo tỉ lệ độ dài dây → dây dài lượn rộng, dây ngắn lượn hẹp.
  let b1 = o.bend;
  let b2 = o.bend;
  // Quả lắc: cả 2 điểm điều khiển dời cùng 1 vector (hướng riêng của sợi × độ dài dây) → thân võng chữ C qua lại.
  let ox = 0;
  let oy = 0;
  if (motion) {
    const breath = 1 - AMP_BREATH * (0.5 - 0.5 * Math.cos((TAU * nowMs) / 1000 / AMP_BREATH_S));
    const sw = o.amp * breath * Math.cos(o.w * nowMs - o.ph) * Math.hypot(dx, dy);
    ox = sw * o.dirX;
    oy = sw * o.dirY;
    if (age < SETTLE_S) {
      const k = THROW * o.throwDir * Math.exp(-1.8 * age) * Math.cos(3.2 * age);
      b1 += k;
      b2 += k * 0.8;
    }
  }
  const c1x = fx + dx / 3 - dy * b1 + ox;
  const c1y = fy + dy / 3 + dx * b1 + oy;
  const c2x = fx + (2 * dx) / 3 - dy * b2 + ox;
  const c2y = fy + (2 * dy) / 3 + dx * b2 + oy;
  const base = i * (SEG + 1) * 2;
  for (let j = 0; j <= SEG; j++) {
    const u = j / SEG;
    const v = 1 - u;
    out[base + 2 * j] = v * v * v * fx + 3 * v * v * u * c1x + 3 * v * u * u * c2x + u * u * u * HUB.x;
    out[base + 2 * j + 1] = v * v * v * fy + 3 * v * v * u * c1y + 3 * v * u * u * c2y + u * u * u * HUB.y;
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

/** Tâm khúc sáng (u) lúc t giây; null = đang nghỉ giữa 2 lượt. */
function lightCenter(t: number) {
  const k = ((t % LIGHT_CYCLE_S) + LIGHT_CYCLE_S) % LIGHT_CYCLE_S;
  if (k >= LIGHT_TRAVEL_S) return null;
  return 1 + LIGHT_LEN / 2 - (k / LIGHT_TRAVEL_S) * (1 + LIGHT_LEN); // từ tâm (u = 1) ra đầu số (u = 0)
}

/** Độ sáng 0..1 tại u khi tâm khúc ở c: lõi phẳng rộng (1 - LIGHT_FEATHER) × LIGHT_LEN, 2 mép hạ theo nửa cos. */
function lightAt(u: number, c: number) {
  const d = Math.abs(u - c) / (LIGHT_LEN / 2);
  if (d >= 1) return 0;
  const core = 1 - LIGHT_FEATHER;
  if (d <= core) return 1;
  return 0.5 + 0.5 * Math.cos((Math.PI * (d - core)) / LIGHT_FEATHER);
}

/** Ghi vào out các đoạn [a, b, mức] liền nhau cùng mức sáng trên 1 dây (gom → ít mối nối, nét liền mạch). Sát 2 đầu
 *  mờ đi 1 đoạn ngắn: 60 sợi hội tụ ở tâm, không để sáng dồn thành đốm. */
function lightRuns(c: number, out: number[]) {
  out.length = 0;
  let runStart = 0;
  let runLevel = -1;
  const flush = (end: number) => {
    if (runLevel >= 0) out.push(runStart / LIGHT_SEG, end / LIGHT_SEG, runLevel);
  };
  for (let j = 0; j < LIGHT_SEG; j++) {
    const u = (j + 0.5) / LIGHT_SEG;
    const ends = Math.min(1, u * 16) * Math.min(1, (1 - u) * 16);
    const level = Math.round(lightAt(u, c) * ends * LEVELS) - 1;
    if (level === runLevel) continue;
    flush(j);
    runStart = j;
    runLevel = level;
  }
  flush(LIGHT_SEG);
}

const easeOut = (x: number) => 1 - (1 - x) * (1 - x);
const easeInOut = (x: number) => 0.5 - 0.5 * Math.cos(Math.PI * x);

/** Lớp dây: canvas tự chạy theo Date.now() (không cần React re-render mỗi frame). */
function Strings({ reduced, compact, ring }: { reduced: boolean; compact: boolean; ring: RefObject<HTMLDivElement | null> }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext("2d");
    if (!cv || !ctx) return;
    const motion = !reduced;
    const pts = new Float32Array(N * (SEG + 1) * 2);
    const startMinute = Math.floor(Date.now() / 60000); // phút đầu tiên không có dây cũ để mờ
    let scale = 1;
    let ink = "#1a0f0a";
    let strW = 0.4; // nét dây: bề dày / opacity theo theme (--string-ink-*)
    let strA = 0.16;
    let strTaper = 0; // < 0 = nhạt dần ra đầu số, > 0 = nhạt dần về tâm (--string-ink-taper)

    // Màu từ biến CSS (đổi theo Invert Color): đọc lại khi <main data-inverted> đổi, không đọc mỗi frame.
    const buckets: number[][] = Array.from({ length: LEVELS }, () => []); // [i, a, b, …] theo mức sáng
    const runs: number[] = []; // [a, b, mức, …] của 1 dây (dùng lại, không cấp phát mỗi frame)
    // 3 lớp nét của ánh sáng (quầng rộng → thân → lõi); alpha 0 = bỏ lớp đó.
    let layers: { color: string; width: number; alpha: number }[] = [];
    const readColors = () => {
      const cs = getComputedStyle(cv);
      const v = (name: string, dflt: string) => cs.getPropertyValue(name).trim() || dflt;
      ink = v("--clock-ink", ink);
      strW = parseFloat(v("--string-ink-width", String(strW)));
      strA = parseFloat(v("--string-ink-alpha", String(strA)));
      strTaper = parseFloat(v("--string-ink-taper", "0"));
      layers = ["glow", "body", "light"]
        .map((k) => ({
          color: v(`--string-${k}`, "#ffffff"),
          width: parseFloat(v(`--string-${k}-width`, "1")),
          alpha: Math.min(1, parseFloat(v(`--string-${k}-alpha`, "0"))),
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

    // Né chuột: toạ độ chuột (viewBox, xa tít = không có) + lò xo mỗi sợi.
    let mx = 1e9;
    let my = 1e9;
    const dodge = new Float32Array(N * 4); // [độ né, u tâm khúc võng, phía ±1, vận tốc]
    const raw = new Float32Array((SEG + 1) * 2); // bản sao 1 sợi CHƯA né: pháp tuyến tính trên đây, không trên điểm đã dời
    const stack = cv.parentElement;
    const onMove = (e: PointerEvent) => {
      const r = cv.getBoundingClientRect();
      mx = ((e.clientX - r.left) / r.width) * VIEW - VIEW / 2;
      my = ((e.clientY - r.top) / r.height) * VIEW - VIEW / 2;
    };
    const onLeave = () => {
      mx = 1e9;
      my = 1e9;
    };
    /** Đẩy dây khỏi chuột. Khoảng cách đo trên dây CHƯA né (vừa lấy mẫu) → không tự dao động. Phía né = phía của chuột
     *  so với dây, giữ nguyên khi chuột nằm sát trên dây → chuột cắt ngang dây không làm dây giật qua bên kia. */
    const applyDodge = (count: number) => {
      for (let i = 0; i < count; i++) {
        const base = i * (SEG + 1) * 2;
        const k = i * 4;
        let best = Infinity;
        let bj = 0;
        if (mx < 1e8) {
          for (let j = 0; j <= SEG; j++) {
            const ddx = pts[base + 2 * j] - mx;
            const ddy = pts[base + 2 * j + 1] - my;
            const d2 = ddx * ddx + ddy * ddy;
            if (d2 < best) {
              best = d2;
              bj = j;
            }
          }
        }
        const d = Math.sqrt(best);
        let target = 0;
        if (d < DODGE_R) {
          target = DODGE_AMP * Math.pow(1 - d / DODGE_R, DODGE_P);
          const j0 = Math.min(bj, SEG - 1);
          const tx = pts[base + 2 * j0 + 2] - pts[base + 2 * j0];
          const ty = pts[base + 2 * j0 + 3] - pts[base + 2 * j0 + 1];
          const side = (pts[base + 2 * bj] - mx) * -ty + (pts[base + 2 * bj + 1] - my) * tx;
          if (d > 1.5 || dodge[k + 2] === 0) dodge[k + 2] = side >= 0 ? 1 : -1;
          dodge[k + 1] = bj / SEG;
        }
        // Lò xo rời rạc: kk = tốc độ (né / trôi về), giảm chấn 1 - 2kk(1 - nảy) → nảy 0 = vừa đủ không vọt quá.
        const kk = target > 0 ? DODGE_K_IN : DODGE_K_OUT;
        const vel = dodge[k + 3] * (1 - 2 * kk * (1 - DODGE_BOUNCE)) + (target - dodge[k]) * kk * kk;
        dodge[k + 3] = vel;
        dodge[k] += vel;
        if (Math.abs(dodge[k]) < 0.02 && Math.abs(vel) < 0.02) {
          dodge[k] = 0;
          dodge[k + 3] = 0;
          continue;
        }
        const u0 = dodge[k + 1];
        const amt = dodge[k] * dodge[k + 2];
        raw.set(pts.subarray(base, base + (SEG + 1) * 2));
        for (let j = 1; j < SEG; j++) {
          const u = j / SEG;
          const tx = raw[2 * j + 2] - raw[2 * j - 2];
          const ty = raw[2 * j + 3] - raw[2 * j - 1];
          const tl = Math.hypot(tx, ty) || 1;
          const g = amt * Math.exp(-(((u - u0) / DODGE_W) ** 2)) * Math.min(1, u * 6) * Math.min(1, (1 - u) * 6);
          pts[base + 2 * j] += (-ty / tl) * g;
          pts[base + 2 * j + 1] += (tx / tl) * g;
        }
      }
    };

    const draw = (now: number) => {
      const t = now / 1000;
      const ms = Date.now() % 60000;
      const sec = Math.floor(ms / 1000);
      const sucking = motion && Math.floor(Date.now() / 60000) > startMinute && ms < SUCK_MS;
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
      const count = sucking ? N : sec + 1;
      for (let i = 0; i < count; i++) sample(i, Date.now(), sucking ? SETTLE_S : (ms - i * 1000) / 1000, motion, rc, rs, pts);
      if (motion && !compact) applyDodge(count);

      // Nét dây. taper = 0 → 1 path, 1 lần stroke. taper ≠ 0 → chia STR_PIECES khúc; độ nhạt chỉ phụ thuộc vị trí dọc
      // dây (mọi sợi như nhau) → khúc k của mọi sợi chung 1 lần stroke (12 lần / lớp). full = số sợi đã mọc xong,
      // partial = độ dài đã kéo của sợi kế tiếp (0 = không có), from(i) = dây bắt đầu từ đâu (> 0 = đang bị hút ngắn lại).
      const noCut = () => 0;
      const strokeStrings = (full: number, partial: number, mul: number, from: (i: number) => number = noCut) => {
        ctx.strokeStyle = ink;
        ctx.lineWidth = strW;
        if (strTaper === 0) {
          ctx.lineCap = "round";
          ctx.globalAlpha = strA * mul;
          ctx.beginPath();
          for (let i = 0; i < full; i++) {
            const f = from(i);
            if (f < 1) tracePart(ctx, pts, i, f, 1);
          }
          if (partial > 0) tracePart(ctx, pts, full, 0, partial);
          ctx.stroke();
          return;
        }
        ctx.lineCap = "butt";
        for (let k = 0; k < STR_PIECES; k++) {
          const a = k / STR_PIECES;
          const b = (k + 1) / STR_PIECES;
          const u = (a + b) / 2;
          const g = strTaper >= 0 ? 1 - strTaper * u : 1 + strTaper * (1 - u);
          if (g <= 0) continue;
          ctx.globalAlpha = strA * mul * g;
          ctx.beginPath();
          for (let i = 0; i < full; i++) {
            const f = Math.max(a, from(i));
            if (f < b) tracePart(ctx, pts, i, f, b);
          }
          if (partial > a) tracePart(ctx, pts, full, a, Math.min(b, partial));
          ctx.stroke();
        }
      };
      // Đang hút (đầu giây 00 của phút mới): chỉ có 60 dây cũ đang rút ngắn, 00 mới chưa mọc.
      if (sucking) strokeStrings(N, 0, 1, (i) => suckAt(i, ms));
      else {
        // Dây đã xong + dây của giây hiện tại (đang kéo về tâm). Giây 00 sau đợt hút: kéo trong phần còn lại của giây.
        const late = sec === 0 && Math.floor(Date.now() / 60000) > startMinute;
        const k = late ? (ms - SUCK_MS) / (1000 - SUCK_MS) : (ms % 1000) / DRAW_MS;
        strokeStrings(sec, motion ? easeOut(Math.min(1, k)) : 1, 1);
      }
      if (!motion) {
        ctx.globalAlpha = 1;
        return;
      }

      // Ánh sáng chạy (xem đầu file). Mỗi sợi 1 tâm khúc c; cùng c (RAND_LIGHT = 0) → chỉ tính đoạn sáng 1 lần.
      // Khúc cùng mức của mọi sợi gom chung 1 lần stroke.
      for (const b of buckets) b.length = 0;
      let lastC = NaN;
      for (let i = 0; i < sec; i++) {
        const c = lightCenter(t + ORBIT[i].lightLag);
        if (c === null) continue;
        if (c !== lastC) {
          lightRuns(c, runs);
          lastC = c;
        }
        for (let n = 0; n < runs.length; n += 3) buckets[runs[n + 2]].push(i, runs[n], runs[n + 1]);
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
    // compact (đồng hồ thu nhỏ khi OPEN): dây + số mờ đi bằng CSS trong HIDE_MS, vẽ nốt chừng đó rồi ngừng hẳn.
    let stopAt = Infinity;
    if (motion && !compact && stack) {
      stack.addEventListener("pointermove", onMove);
      stack.addEventListener("pointerleave", onLeave);
    }
    const frame = (now: number) => {
      if (now > stopAt) return;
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
      if (compact) {
        if (motion) {
          stopAt = performance.now() + HIDE_MS;
          raf = requestAnimationFrame(frame);
        }
        return;
      }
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
      stack?.removeEventListener("pointermove", onMove);
      stack?.removeEventListener("pointerleave", onLeave);
      ro.disconnect();
      mo.disconnect();
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [reduced, compact]);
  return <canvas ref={ref} className={s.strings} aria-hidden />;
}

/** compact = đồng hồ đang thu nhỏ ở đầu cột OPEN: chỉ còn HH : MM (Khuê 2026-12-22), dây + số giây mờ đi. */
export function OrbitClock({ compact = false }: { compact?: boolean }) {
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
  const label = (i: number, cls: string, key: string | number = i, extra?: CSSProperties) => (
    <span
      key={key}
      className={cls}
      style={
        {
          left: `${(50 + (ORBIT[i].label.x / VIEW) * 100).toFixed(2)}%`,
          top: `${(50 + (ORBIT[i].label.y / VIEW) * 100).toFixed(2)}%`,
          "--ad": `${250 + Math.round(hash(i, 13) * 750)}ms`, // lúc hiện lại khi hết compact (clock.module.css)
          ...extra,
        } as CSSProperties
      }
    >
      {pad(i)}
    </span>
  );
  return (
    <div className={s.clockStack} data-compact={compact}>
      <Strings reduced={reduced} compact={compact} ring={ring} />
      {/* Vòng số: 3 lớp SVG (tĩnh / số mới / phai) cùng xoay 6° mỗi giây (Strings ghi transform). Giờ ở giữa không xoay. */}
      <div ref={ring} className={s.ring} aria-hidden>
        {ORBIT.map((_, i) => (i < sec ? label(i, s.sec) : null))}
        {sec >= 0 && label(sec, rolled > 0 && sec === 0 ? `${s.secLive} ${s.secLate}` : s.secLive, `live-${sec}`)}
        {/* Sang phút mới: bộ số cũ bị hút về tâm, mỗi số 1 lúc (cùng delay với dây trong canvas). */}
        {rolled > 0 && sec === 0 && (
          <div key={rolled} className={s.ringLayer}>
            {ORBIT.map((o, i) =>
              label(i, `${s.sec} ${s.secSuck}`, i, {
                "--sx": `${((-o.label.x / VIEW) * 100).toFixed(2)}cqw`,
                "--sy": `${((-o.label.y / VIEW) * 100).toFixed(2)}cqw`,
                animationDelay: `${Math.round(suckDelay(i))}ms`,
              } as CSSProperties),
            )}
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
