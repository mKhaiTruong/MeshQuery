/**
 * Vẽ mọi hoạ tiết của bàn Analyst rồi ghi thành mask trong web/components/desk/motifs.module.css (màu do CSS từng chỗ tự chọn).
 * Khuê 2026-12-24: tối = biểu tượng + cháy, đỏ máu chỉ là màu (không còn máu chảy, không trống đồng); sáng = cây, hoa, nước (nhẹ, uyển chuyển).
 * Mỗi cặp đứng cùng 1 chỗ: lửa ↔ sen, vòng gỗ ↔ cây, đất nứt ↔ sóng, đuốc ↔ giọt sương, ấn lửa ↔ đài sen, cành gai ↔ cành lá,
 * nhang vòng ↔ liễu, mép giấy cháy ↔ mặt nước. Riêng `altar` (vòng ấn nung vào mặt bàn, scene-gl.js đọc làm texture) chỉ có ở theme tối.
 * Kiểu khắc gỗ: mảng đặc + vết đục thuôn 2 đầu (`gouge`). Ra file CSS vì design/labs/desk-lab.html mở thẳng từ ổ đĩa cũng nạp nó.
 * Usage (trong web/): node scripts/build-motifs.mjs
 */
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const TAU = Math.PI * 2;
const n1 = (x) => +x.toFixed(1);
const rng = (seed) => () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32);
const at = (cx, cy, r, a) => [cx + r * Math.cos(a), cy + r * Math.sin(a)];
const path = (pts) => `M${pts.map((p) => p.map(n1).join(" ")).join("L")}Z`;
const INK = "#fff"; // trong mask: trắng = có mực, đen = đục bỏ
const CUT = "#000";
const fill = (d, c = INK, more = "") => `<path d='${d}' fill='${c}'${more}/>`;
const line = (d, w, c = INK, more = "") => `<path d='${d}' fill='none' stroke='${c}' stroke-width='${w}' stroke-linecap='round' stroke-linejoin='round'${more}/>`;
const disc = (x, y, r, c = INK) => `<circle cx='${n1(x)}' cy='${n1(y)}' r='${n1(r)}' fill='${c}'/>`;
const oval = (x, y, rx, ry, w, c = INK) => `<ellipse cx='${x}' cy='${y}' rx='${rx}' ry='${ry}' fill='none' stroke='${c}' stroke-width='${w}'/>`;

/** Vết đục: từ A tới B, cong qua C, dày `w` ở giữa và nhọn ở 2 đầu. */
function gouge(ax, ay, cx, cy, bx, by, w) {
  const len = Math.hypot(bx - ax, by - ay) || 1;
  const [nx, ny] = [(-(by - ay) / len) * w, ((bx - ax) / len) * w];
  return `M${n1(ax)} ${n1(ay)}Q${n1(cx + nx)} ${n1(cy + ny)} ${n1(bx)} ${n1(by)}Q${n1(cx - nx)} ${n1(cy - ny)} ${n1(ax)} ${n1(ay)}Z`;
}
/** Lá: gốc ở (x, y), mọc theo góc `a`, dài `l`, rộng `w`, cong `bend`. */
function leaf(x, y, a, l, w, bend = 0) {
  const [tx, ty] = at(x, y, l, a);
  const [mx, my] = at(x, y, l * 0.45, a + bend);
  return gouge(x, y, mx, my, tx, ty, w);
}
/** Cánh sen: gốc (0, 0), chĩa lên trên, đầu nhọn; đặt bằng transform. */
const petal = (l, w) => `M0 0C${-w} ${-l * 0.18} ${-w * 1.05} ${-l * 0.62} 0 ${-l}C${w * 1.05} ${-l * 0.62} ${w} ${-l * 0.18} 0 0Z`;
const veins = (l, w) => [-0.42, 0, 0.42].map((k) => fill(gouge(0, -l * 0.12, k * w * 1.5, -l * 0.45, k * w * 0.42, -l * (0.8 - Math.abs(k) * 0.24), 1.5), CUT)).join("");
const place = (body, x, y, deg, k = 1) => `<g transform='translate(${n1(x)} ${n1(y)}) rotate(${n1(deg)})${k === 1 ? "" : ` scale(${k})`}'>${body}</g>`;

// ───────────── Biểu tượng trên thẻ, khung 200 × 200

function fire() {
  const outer = "M104 4C100 44 150 62 153 112C160 102 162 88 157 70C186 100 192 134 170 164C154 186 126 196 100 196C72 196 44 186 29 162C10 130 22 98 47 72C44 92 48 106 58 114C56 72 98 52 104 4Z";
  const hollow = "M104 82C108 110 138 120 136 152C135 174 118 188 100 188C80 188 65 174 65 152C65 124 98 116 104 82Z";
  const core = "M101 116C105 134 122 142 121 160C120 174 110 182 100 182C89 182 79 174 79 160C79 142 98 138 101 116Z";
  const cuts = [
    [98, 40, 76, 78, 70, 122, 3], [112, 46, 134, 76, 143, 118, 3], [40, 104, 28, 134, 44, 164, 3.4], [168, 104, 176, 138, 156, 168, 3.4],
    [54, 134, 48, 158, 62, 176, 2.4], [148, 134, 152, 160, 138, 178, 2.4], [106, 30, 104, 52, 114, 66, 1.8], [84, 82, 66, 98, 64, 126, 1.6],
  ];
  return fill(outer) + cuts.map((c) => fill(gouge(...c), CUT)).join("") + fill(hollow, CUT) + fill(core) + fill(gouge(100, 142, 92, 156, 96, 174, 2.6), CUT);
}

function lotus() {
  const row = (angles, l, w, y) => angles.map((a) => place(fill(petal(l, w), INK, ` stroke='${CUT}' stroke-width='5' paint-order='stroke'`) + veins(l, w), 100, y, a)).join("");
  const water = [[100, 178, 88, 9, 2.6], [100, 180, 58, 5, 2.2]].map((o) => oval(...o)).join("");
  return water + row([-34, 34], 128, 25, 160) + row([-70, 70], 100, 20, 164) + row([0], 148, 29, 160) + row([-52, 52], 104, 23, 168) + row([-20, 20], 98, 24, 170) + row([-88, 88], 74, 14, 170);
}

function rings() { // khúc gỗ cưa ngang: vỏ sần, vòng năm, 1 vết nứt từ tâm ra vỏ
  const r = rng(7);
  const w = Array.from({ length: 5 }, () => r() * TAU);
  const wobble = (a, k) => 1 + 0.035 * k * Math.sin(2 * a + w[0]) + 0.025 * k * Math.sin(3 * a + w[1]) + 0.014 * k * Math.sin(7 * a + w[2]) + 0.01 * k * Math.sin(13 * a + w[3]);
  const loop = (rad, k = 1, rough = 0) => path(Array.from({ length: 120 }, (_, i) => { const a = (i / 120) * TAU; return at(100, 100, rad * wobble(a, k) + rough * (r() - 0.5), a); }));
  let out = fill(loop(93, 1, 7)) + line(loop(81), 3.4, CUT);
  for (let rad = 73, i = 0; rad > 9; rad -= 6.4 + (i % 3) * 2.2, i++) out += line(loop(rad, 0.5 + rad / 140), i % 3 === 1 ? 3.6 : 2, CUT, ` stroke-dasharray='${n1(40 + r() * 90)} ${n1(3 + r() * 6)}'`);
  out += disc(100, 100, 3.6, CUT) + fill(`M99 99L150 38 172 18 178 26 158 48Z`, CUT) + fill(gouge(98, 102, 60, 128, 30, 146, 3), CUT) + fill(gouge(104, 104, 112, 140, 108, 168, 2.4), CUT);
  for (let i = 0; i < 40; i++) { const a = (i / 40) * TAU + r() * 0.08; out += fill(gouge(...at(100, 100, 84, a), ...at(100, 100, 89, a + 0.02), ...at(100, 100, 96, a), 1.2), CUT); }
  return out;
}

function tree() { // cây sống, tán tròn như khúc gỗ
  const r = rng(21);
  const trunk = fill("M91 196C95 168 93 146 92 118L108 118C107 146 106 168 111 196C118 197 132 196 146 199L54 199C68 196 82 197 91 196Z") + fill(gouge(99, 192, 97, 160, 100, 128, 1.8), CUT) + fill(gouge(104, 190, 104, 170, 103, 150, 1.2), CUT);
  const limbs = [[99, 130, 74, 104, 50, 92], [101, 128, 128, 104, 152, 90], [100, 122, 96, 84, 90, 48], [100, 120, 112, 86, 122, 52], [82, 110, 62, 116, 42, 118], [118, 108, 140, 114, 160, 116]].map(([a, b, c, d, e, f]) => line(`M${a} ${b}Q${c} ${d} ${e} ${f}`, 4)).join("");
  let leaves = "";
  for (let i = 0; i < 132; i++) { // xếp như hạt hướng dương, lá chĩa ra ngoài
    const a = i * 2.39996, d = 76 * Math.sqrt((i + 1.5) / 133);
    const [x, y] = at(100, 82, d, a);
    leaves += fill(leaf(x, y * 0.96 + 2, a + (r() - 0.5) * 0.9, 13 + r() * 7, 7.4, 0.25), INK, ` stroke='${CUT}' stroke-width='1.6' paint-order='stroke'`);
  }
  return limbs + leaves + trunk;
}

/** Ô Voronoi của `seeds` trong 1 khung chữ nhật, co lại `gap` để hở khe nứt. */
function plates(seeds, box, gap) {
  return seeds.map((p) => {
    let poly = box;
    for (const q of seeds) {
      if (q === p) continue;
      const dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy);
      const side = (v) => (v[0] - p[0]) * dx + (v[1] - p[1]) * dy - (len * len) / 2 + (gap / 2) * len;
      const next = [];
      poly.forEach((v, i) => {
        const u = poly[(i + 1) % poly.length], a = side(v), b = side(u);
        if (a <= 0) next.push(v);
        if (a * b < 0) next.push([v[0] + ((u[0] - v[0]) * a) / (a - b), v[1] + ((u[1] - v[1]) * a) / (a - b)]);
      });
      poly = next;
      if (!poly.length) break;
    }
    return poly;
  }).filter((x) => x.length > 2);
}

function earth() { // tảng đất: mặt trên nứt nẻ, bên dưới là các lớp đất vỡ dần
  const r = rng(12);
  const seeds = Array.from({ length: 26 }, (_, i) => { const a = i * 2.39996, d = 104 * Math.sqrt((i + 0.6) / 26); return at((r() - 0.5) * 14, (r() - 0.5) * 14, d, a); });
  const top = plates(seeds, [[-130, -130], [130, -130], [130, 130], [-130, 130]], 7).map((p) => fill(path(p.map(([x, y]) => [100 + x * 0.94, 70 + y * 0.42])))).join("");
  const edge = Array.from({ length: 41 }, (_, i) => { const a = (i / 40) * Math.PI; return at(0, 0, 1, a).map((v, k) => (k ? 70 + v * 41 : 100 + v * 93)); });
  const under = [[193, 84], [187, 108], [172, 116], [168, 138], [150, 143], [141, 166], [124, 169], [109, 197], [97, 181], [80, 177], [70, 155], [49, 149], [40, 125], [18, 113], [7, 84]];
  const body = fill(path([...edge.map(([x, y]) => [x, y + 7]).reverse(), ...under.reverse()]));
  const strata = [[22, 104, 60, 132, 118, 130, 3], [176, 104, 158, 122, 128, 130, 2.4], [50, 134, 96, 156, 148, 134, 3], [74, 158, 100, 170, 128, 156, 2.4]].map((g) => fill(gouge(...g), CUT)).join("");
  const breaks = [[62, 112, 54, 124, 60, 146], [138, 114, 146, 128, 136, 152], [98, 122, 90, 142, 100, 178]].map((g) => fill(gouge(...g, 2.6), CUT)).join("");
  return `<clipPath id='e'><ellipse cx='100' cy='70' rx='93' ry='41'/></clipPath><g clip-path='url(#e)'>${top}</g>` + body + strata + breaks;
}

function waves() { // sóng nước kiểu áo bào: vảy đồng tâm xếp lớp, gọn trong 1 hình tròn
  let out = "";
  const R = 34;
  for (let row = 0; row < 11; row++) {
    const y = 26 + row * R * 0.5;
    for (let i = -1; i < 7; i++) {
      const x = (row % 2 ? 0 : R) + i * R * 2 - 4;
      out += `<use href='#s' x='${n1(x)}' y='${n1(y)}'/>`;
    }
  }
  const scale = disc(0, 0, R, CUT) + disc(0, 0, R - 1.6) + [26, 18.5, 11].map((q) => disc(0, 0, q, CUT) + disc(0, 0, q - 3.2)).join("");
  return `<defs><g id='s'>${scale}</g></defs><clipPath id='w'><circle cx='100' cy='100' r='88'/></clipPath><g clip-path='url(#w)'>${out}</g>` + `<circle cx='100' cy='100' r='93' fill='none' stroke='${INK}' stroke-width='4'/>`;
}

function torch() { // đuốc: ngọn lửa trên bát sắt có gai, cán quấn dây
  const bowl = "M52 104L148 104 140 118 126 130 74 130 60 118Z";
  const spikes = [[58, 108, 40, 92], [142, 108, 160, 92]].map(([x, y, tx, ty]) => fill(`M${x} ${y - 5}L${tx} ${ty} ${x} ${y + 9}Z`)).join("");
  const grip = "M86 134L114 134 108 192 100 199 92 192Z";
  const wraps = [146, 157, 168, 179].map((y) => fill(gouge(82, y + 5, 100, y + 2, 118, y - 4, 2.1), CUT)).join("");
  return place(fire(), 45.5, -4, 0, 0.545) + spikes + fill(bowl) + fill("M50 108.5H150V112H50Z", CUT) + fill(gouge(74, 121, 100, 126, 126, 121, 1.8), CUT) + fill(grip) + wraps;
}

/** Lưỡi lửa mọc trên vành tròn: gốc rộng `half` rad ở bán kính r0, ngọn ở r1 và vẹo đi `lean` rad. */
function lick(cx, cy, r0, r1, a, half, lean) {
  const L = r1 - r0, p = (k, t) => at(cx, cy, r0 + L * k, a + t).map(n1).join(" "); // bụng phình ở gốc, thắt lại rồi uốn ngược ở ngọn
  return `M${p(0, -half)}C${p(0.38, -half * 1.9)} ${p(0.62, half * 0.35 - lean * 0.5)} ${p(1, lean)}C${p(0.72, half * 0.75)} ${p(0.42, half * 1.9)} ${p(0, half)}Z`;
}
const around = (n, f, off = 0) => Array.from({ length: n }, (_, i) => f(((i + off) / n) * TAU, i)).join("");
const hoop = (c, q, w, ink = INK) => `<circle cx='${c}' cy='${c}' r='${q}' fill='none' stroke='${ink}' stroke-width='${w}'/>`;

/** Ấn lửa: con dấu ✓, logo, lưng thẻ, ô trống. Đĩa đặc có ngọn lửa đục thủng, quanh là vành lưỡi lửa. Phải còn rõ ở cỡ 36px. */
function brand() {
  const rays = around(24, (a, i) => fill(lick(100, 100, 70, i % 2 ? 87 : 100, a, 0.1, 0.09)));
  const studs = around(24, (a) => fill(gouge(...at(100, 100, 50, a), ...at(100, 100, 55, a + 0.02), ...at(100, 100, 60, a), 2.6), CUT), 0.5);
  const flame = place(fire(), 59, 55, 0, 0.41).replace(/#fff/g, "#t").replace(/#000/g, INK).replace(/#t/g, CUT); // đảo mực: lửa là chỗ đục
  return rays + hoop(100, 69, 4) + disc(100, 100, 63.5) + studs + hoop(100, 46.5, 1.8, CUT) + flame;
}

/** Vòng ấn lớn nung vào mặt bàn, khung 600: vành lửa, răng cưa, 4 biểu tượng của 4 thẻ ở 4 hướng, giữa để trống cho thẻ nằm. */
function altar() {
  const C = 300, sigil = (body, a) => place(`<g transform='translate(-100 -100)'>${body}</g>`, ...at(C, C, 178, a), 0, 0.42);
  const rays = around(48, (a, i) => fill(lick(C, C, 250, [299, 272, 286, 268][i % 4], a, 0.048, 0.035)));
  const teeth = around(96, (a) => fill(path([at(C, C, 228, a - 0.026), at(C, C, 240, a), at(C, C, 228, a + 0.026)])));
  const NEWS = [-0.25, 0, 0.25, 0.5].map((k) => k * TAU);
  const near = (a) => Math.min(...NEWS.map((q) => Math.abs(Math.atan2(Math.sin(a - q), Math.cos(a - q)))));
  const grooves = around(120, (a, i) => (near(a) < 0.3 ? "" : fill(gouge(...at(C, C, i % 2 ? 146 : 154, a), ...at(C, C, 178, a + 0.03), ...at(C, C, i % 2 ? 210 : 200, a), 2.2))));
  const stars = around(4, (a) => { const [x, y] = at(C, C, 178, a); return disc(x, y, 25, CUT) + around(8, (t, i) => fill(leaf(x, y, t, i % 2 ? 14 : 22, 3.4))); }, 0.5);
  return rays + hoop(C, 249, 4) + hoop(C, 243, 1.4) + teeth + hoop(C, 217, 2.4) + grooves + stars + [fire, rings, earth, torch].map((f, i) => sigil(f(), NEWS[i])).join("") + hoop(C, 139, 2.4) + around(60, (a) => fill(path([at(C, C, 135, a - 0.04), at(C, C, 124, a), at(C, C, 135, a + 0.04)])));
}

function dew() { // giọt sương rời đầu lá, mặt nước gợn vòng tròn
  const drop = "M100 66C103 90 130 104 130 128C130 146 117 157 100 157C83 157 70 146 70 128C70 104 97 90 100 66Z";
  const blade = "M8 20C46 -2 92 14 101 62C66 70 24 58 8 20Z";
  const ribs = [[34, 20, 40, 32, 38, 48], [54, 22, 60, 38, 58, 57], [74, 29, 80, 44, 80, 61]].map((g) => fill(gouge(...g, 1.4), CUT)).join("");
  return fill(blade) + fill(gouge(10, 21, 58, 30, 100, 61, 2.2), CUT) + ribs + fill(drop) + fill(gouge(84, 116, 76, 134, 94, 147, 4), CUT) + oval(100, 178, 34, 6, 3) + oval(100, 179, 62, 11, 2.6) + oval(100, 180, 90, 16, 2.2) + line(drop, 5, CUT) + fill(drop) + fill(gouge(84, 116, 76, 134, 94, 147, 4), CUT);
}

/** Đài sen nhìn từ trên: cùng cỡ với ấn lửa (`brand`). */
function rosette(framed) {
  const around = (n, f, off = 0) => Array.from({ length: n }, (_, i) => f(((i + off) / n) * TAU)).join("");
  const deg = (a) => (a * 360) / TAU + 90;
  const cut = ` stroke='${CUT}' stroke-width='3' paint-order='stroke'`;
  const layer = (n, l, w, off) => around(n, (a) => place(fill(petal(l, w), INK, cut) + veins(l, w * 0.8), ...at(100, 100, 12, a), deg(a)), off);
  const bloom = layer(16, 70, 11, 0.5) + layer(8, 62, 15, 0) + layer(8, 44, 12, 0.5) + disc(100, 100, 20, CUT) + disc(100, 100, 17.5) + disc(100, 100, 3, CUT) + around(7, (a) => disc(...at(100, 100, 10.5, a), 2.7, CUT));
  if (!framed) return bloom;
  const edge = around(40, (a) => fill(`M${at(100, 100, 90, a - 0.07).map(n1).join(" ")}Q${at(100, 100, 102, a).map(n1).join(" ")} ${at(100, 100, 90, a + 0.07).map(n1).join(" ")}Z`));
  const hoop = (q, w) => `<circle cx='100' cy='100' r='${q}' fill='none' stroke='${INK}' stroke-width='${w}'/>`;
  return hoop(88, 1.6) + edge + hoop(84.5, 1.2) + bloom;
}

// ───────────── Cảnh quanh bàn: 1 cành từ góc phải trên, khung 700 × 520 (x từ -60). Cành dùng chung; lá + hoa chỉ có ở theme sáng, gai ở theme tối.

function bough() {
  const r = rng(33);
  const wood = [], leaves = [], blooms = [], thorns = [];
  const IN = (x, y, m = 34) => x > -60 + m && y < 520 - m; // ra khỏi khung là bị cắt thẳng mép
  const grow = (x, y, a, len, w, depth) => {
    if (depth < 3) while (len > 40 && !IN(x + Math.cos(a) * len * 1.1, y + Math.sin(a) * len * 1.1, 40)) len *= 0.85;
    const steps = 5;
    let [px, py] = [x, y];
    const left = [], right = [];
    for (let i = 0; i <= steps; i++) {
      const k = i / steps, ww = w * (i === steps ? 0.12 : 1 - k * 0.62);
      left.push([px + Math.cos(a - Math.PI / 2) * ww, py + Math.sin(a - Math.PI / 2) * ww]);
      right.unshift([px + Math.cos(a + Math.PI / 2) * ww, py + Math.sin(a + Math.PI / 2) * ww]);
      if (i === steps) break;
      if (depth > 0 && i > 0) {
        const side = i % 2 ? 1 : -1;
        if (r() < 0.86) grow(px, py, a + side * (0.5 + r() * 0.45), len * (0.5 + r() * 0.16), ww * 0.62, depth - 1);
        thorns.push(leaf(px, py, a - side * (1.1 + r() * 0.4), 9 + ww * 1.6, 3));
      }
      if (depth < 2 && i > 0) for (const s of [-1, 1]) if (r() < 0.8) leaves.push(leaf(px, py, a + s * (0.7 + r() * 0.5) + 0.25, 20 + r() * 14, 9, s * 0.2));
      a += (r() - 0.5) * 0.42 + (depth === 3 ? 0.012 : 0.03);
      px += Math.cos(a) * (len / steps);
      py += Math.sin(a) * (len / steps);
    }
    wood.push(path([...left, [px, py], ...right]));
    if (depth === 0) { leaves.push(leaf(px, py, a, 30, 10)); thorns.push(leaf(px, py, a, 20, 2.4)); if (r() < 0.34) blooms.push([px, py, 7 + r() * 6, r() * 360]); }
  };
  grow(660, 34, Math.PI * 0.955, 520, 17, 3);
  const bark = Array.from({ length: 16 }, (_, i) => { const x = 632 - i * 24; return gouge(x, 40 + i * 4.4, x - 14, 44 + i * 4.4, x - 32, 44 + i * 4.6, 1.5); });
  const flower = ([x, y, k, d]) => place([0, 72, 144, 216, 288].map((a) => place(fill("M0 0C-9 -4 -10 -16 -3 -19L0 -16 3 -19C10 -16 9 -4 0 0Z", INK, ` stroke='${CUT}' stroke-width='1.4' paint-order='stroke'`), 0, 0, a)).join("") + disc(0, 0, 3, CUT), x, y, d, n1(k / 10));
  const inside = (d) => [...d.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].every((q) => IN(+q[1], +q[2], 6));
  return { wood: fill(wood.join("")) + fill(bark.join(""), CUT), leaves: fill(leaves.filter(inside).join("")), blooms: blooms.map(flower).join(""), thorns: fill(thorns.join("")) };
}

/** Lá sen nổi: đĩa tròn khuyết 1 góc, gân toả ra. */
function pad() {
  const ribs = Array.from({ length: 13 }, (_, i) => { const a = 0.55 + (i / 13) * (TAU - 0.55); return fill(gouge(...at(100, 100, 10, a), ...at(100, 100, 50, a + 0.06), ...at(100, 100, 86, a), 1.5), CUT); }).join("");
  return disc(100, 100, 96) + fill(`M100 100L${at(100, 100, 120, -0.02).map(n1).join(" ")}L${at(100, 100, 120, 0.42).map(n1).join(" ")}Z`, CUT) + ribs;
}

/** 1 nhành liễu rủ, khung 40 × 260. */
function willow(seed) {
  const r = rng(seed);
  let out = line("M20 0Q26 90 19 170T22 246", 1.8);
  for (let y = 8, s = 1; y < 246; y += 9.5, s = -s) out += fill(leaf(20 + Math.sin(y / 42) * 3, y, Math.PI / 2 - s * (0.42 + r() * 0.2), 24 - y * 0.03 + r() * 5, 4.2, s * 0.12));
  return out;
}
/** Nhang vòng treo, khung 120 × 170: dây, rồi 1 sợi nhang cuộn xoắn ốc rộng dần xuống dưới. Đầu đang cháy ở (114, 143): scene.module.css đặt đốm than ở đó. */
function coil() {
  const TURNS = 6, pts = Array.from({ length: TURNS * 40 + 1 }, (_, i) => { const t = i / 40, r = 5 + t * 8.2, a = t * TAU; return [60 + r * Math.cos(a), 42 + t * 16 + r * 0.26 * Math.sin(a)]; });
  return line("M60 0V40", 1.6) + line(`M60 14L38 74M60 14L82 74`, 0.9) + line(`M${pts.map((q) => q.map(n1).join(" ")).join("L")}`, 4.2);
}
/** Mép thẻ ✗, lặp ngang được, khung 264 × 54: giấy cháy dở (tối) · mặt nước (sáng). SVG giữ tỉ lệ nên `mask-size` phải đúng cỡ
 *  này, khác đi là hở khe giữa 2 lần lặp. */
function char() { // từng miếng cháy lõm vào giấy, chỗ nông chỗ sâu
  const r = rng(17), xs = [0];
  while (xs.at(-1) < 244) xs.push(xs.at(-1) + 9 + r() * 15);
  const y = xs.map((x) => 14 + 3.6 * Math.sin((x / 264) * TAU * 2 + 1) + 2.6 * Math.sin((x / 264) * TAU * 5 + 0.4) + (r() - 0.5) * 5);
  const q = [...xs.map((x, i) => [x, y[i]]), [264, y[0]]];
  return fill(`M${q[0].map(n1).join(" ")}${q.slice(1).map((b, i) => `Q${n1((q[i][0] + b[0]) / 2)} ${n1(Math.min(q[i][1], b[1]) - 5 - r() * 5)} ${b.map(n1).join(" ")}`).join("")}V54H0Z`);
}
const surf = () => fill("M0 13C22 4 44 4 66 13S110 22 132 13 176 4 198 13 242 22 264 13V54H0Z");

// ───────────── Ghi file
const svg = (w, h, body, x = 0) => `url("data:image/svg+xml,${`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='${x} 0 ${w} ${h}'><mask id='m' maskUnits='userSpaceOnUse' x='${x}' y='0' width='${w}' height='${h}'>${body}</mask><rect x='${x}' width='${w}' height='${h}' mask='url(#m)'/></svg>`.replace(/#/g, "%23")}")`;
const b = bough();
const MOTIFS = {
  fire: svg(200, 200, fire()), lotus: svg(200, 200, lotus()), rings: svg(200, 200, rings()), tree: svg(200, 200, tree()),
  earth: svg(200, 200, earth()), waves: svg(200, 200, waves()), torch: svg(200, 200, torch()), dew: svg(200, 200, dew()),
  brand: svg(200, 200, brand()), altar: svg(600, 600, altar()), rosette: svg(200, 200, rosette(true)), flower: svg(200, 200, rosette(false)), pad: svg(200, 200, pad()),
  wood: svg(700, 520, b.wood, -60), thorns: svg(700, 520, b.thorns, -60), leaves: svg(700, 520, b.leaves, -60), blooms: svg(700, 520, b.blooms, -60),
  willow: svg(40, 260, willow(4)), coil: svg(120, 170, coil()), char: svg(264, 54, char()), surf: svg(264, 54, surf()),
};
const out = fileURLToPath(new URL("../components/desk/motifs.module.css", import.meta.url));
writeFileSync(out, `/* FILE SINH TỰ ĐỘNG bởi web/scripts/build-motifs.mjs: sửa hình ở đó rồi chạy lại, đừng sửa tay ở đây. */\n.motifs {\n${Object.entries(MOTIFS).map(([k, v]) => `  --m-${k}: ${v};`).join("\n")}\n}\n`);
console.log(Object.entries(MOTIFS).map(([k, v]) => `${k} ${(v.length / 1024).toFixed(1)}KB`).join(" · "));
