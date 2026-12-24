/**
 * Vẽ hoạ tiết của bàn Analyst rồi ghi thành mask trong web/components/desk/motifs.module.css (màu do CSS từng chỗ tự chọn).
 * Khuê 2026-12-24: "hình vẽ tượng trưng, trừu tượng đơn giản, nhỏ nhắn thôi, like a tattoo" → mỗi hình = vài nét mảnh + chấm,
 * đọc được ở cỡ 50px, không mảng đặc, không viền răng cưa. Tối ↔ sáng đứng cùng chỗ: lửa ↔ sen, vòng tuổi ↔ nhành cây,
 * thớ đá ↔ sóng, sao trên đường ngưỡng ↔ giọt sương; ấn (logo, dấu ✓, lưng thẻ) = vòng tròn + chấm + hình của theme.
 * Ra file CSS vì design/labs/desk-lab.html mở thẳng từ ổ đĩa cũng nạp nó.
 * Usage (trong web/): node scripts/build-motifs.mjs
 */
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const TAU = Math.PI * 2;
const n1 = (x) => +x.toFixed(1);
const at = (r, a, c = 50) => [c + r * Math.cos(a), c + r * Math.sin(a)];
const W = 2.7; // nét chính, khung 100 → ~1.5px ở cỡ 56px
const line = (d, w = W) => `<path d='${d}' stroke-width='${w}'/>`;
const dot = (x, y, r = 2.2) => `<circle cx='${n1(x)}' cy='${n1(y)}' r='${r}' fill='#000' stroke='none'/>`;
const ring = (r, w = W, more = "") => `<circle cx='50' cy='50' r='${r}' stroke-width='${w}'${more}/>`;
/** Cung tròn quanh tâm, từ góc a tới b (vòng, 0 = 3 giờ, thuận kim đồng hồ). */
const arc = (r, a, b, w = W) => line(`M${at(r, a * TAU).map(n1).join(" ")}A${r} ${r} 0 ${b - a > 0.5 ? 1 : 0} 1 ${at(r, b * TAU).map(n1).join(" ")}`, w);
/** Hình thoi mảnh nhọn 2 đầu, đặc. */
const spike = (x, y, l, w, up) => `<path fill='#000' stroke='none' d='${up ? `M${x} ${y - l}Q${x + w} ${y} ${x} ${y + l}Q${x - w} ${y} ${x} ${y - l}Z` : `M${x - l} ${y}Q${x} ${y + w} ${x + l} ${y}Q${x} ${y - w} ${x - l} ${y}Z`}'/>`;
const put = (body, x, y, k, deg = 0) => `<g transform='translate(${x} ${y}) rotate(${deg}) scale(${k})'>${body}</g>`;

// ───────────── Theme tối
/** Ngọn lửa 1 nét, trong có 1 giọt. */
const flame = (w = W) => line("M50 91C27 91 17 72 25 54C31 41 43 37 43 20C43 15 42 11 40 7C56 13 61 25 61 36C64 34 66 30 66 26C77 37 82 49 80 62C78 80 66 91 50 91Z", w) + line("M50 91C41 84 40 73 50 61C60 73 59 84 50 91Z", w);
const fire = () => flame() + dot(24, 31) + dot(79, 19, 1.6);
/** Vòng tuổi của gỗ = thời gian: các cung hở, 1 chấm chạy trên vòng ngoài. */
const rings = () => arc(41, -0.17, 0.76) + dot(...at(41, -0.205 * TAU), 2.8) + arc(30, 0.12, 0.94) + arc(19.5, -0.3, 0.52) + arc(9.5, 0.2, 0.98) + dot(50, 50, 2);
/** Thớ đá uốn quanh 1 hốc (ref earth.png). */
const earth = () =>
  ["M10 38C26 24 40 34 52 27C64 20 74 12 87 28", "M9 52C28 36 38 49 53 41C68 33 76 26 91 42", "M10 65C28 50 33 60 43 60M66 51C76 44 82 44 91 55", "M17 78C30 66 36 74 50 74C66 74 72 60 87 70", "M33 89C42 83 58 90 71 84"].map((d) => line(d)).join("") + dot(54.5, 57, 2.8);
/** Ngưỡng: ngôi sao nhỏ trên 1 đường ngang, bên dưới nhạt dần. */
const rule = () => spike(50, 32, 25, 5, true) + spike(50, 32, 15, 4, false) + line("M11 67H89") + line("M31 78H69", 2.3) + line("M42 88H58", 2) + dot(23, 48, 1.8) + dot(77, 48, 1.8);

// ───────────── Theme sáng
const lotus = (w = W) =>
  line("M50 18C62 31 64 52 50 72C36 52 38 31 50 18Z", w) + line("M37.5 42C31 36 25 33 19 32C17 50 28 66 50 72C72 66 83 50 81 32C75 33 69 36 62.5 42", w) + line("M21 51C15 51 10 52 6 54C13 68 30 75 50 72C70 75 87 68 94 54C90 52 85 51 79 51", w);
const bloom = () => lotus() + line("M30 88H70", 2.3) + dot(50, 8, 2);
/** Nhành cây: 1 thân, lá mọc so le. */
const tree = () => {
  const leaf = "M0 0C4 -9 14 -13 24 -11C20 -2 10 3 0 0Z";
  return line("M50 94C48 74 52 60 50 36") + [[50.4, 76, 1, 0], [49.8, 66, -1, 0], [51, 56, 1, -8], [50.4, 46, -1, -8]].map(([x, y, s, d]) => `<g transform='translate(${x} ${y}) scale(${s} 1) rotate(${d})'>${line(leaf)}</g>`).join("") + line("M50 36C42 27 43 16 50 7C57 16 58 27 50 36Z") + dot(24, 26, 1.8) + dot(76, 26, 1.8);
};
const waves = () => [30, 44, 58, 72].map((y, i) => { const x = [22, 11, 11, 22][i], n = [2, 3, 3, 2][i], s = (100 - 2 * x) / n; return line(`M${x} ${y}${Array.from({ length: n }, () => `q${n1(s / 4)} ${-9} ${n1(s / 2)} 0t${n1(s / 2)} 0`).join("")}`); }).join("") + dot(50, 14) + dot(50, 87, 1.7);
const dew = () => line("M50 9C54 26 69 37 69 52C69 63 61 70 50 70C39 70 31 63 31 52C31 37 46 26 50 9Z") + line("M40 52C40 57 43 61 47 62", 2.2) + line("M27 78C40 84 60 84 73 78") + line("M14 84C36 96 64 96 86 84", 2.3);

// ───────────── Ấn: logo 36px, dấu ✓, lưng thẻ
const beads = (r, n, q) => Array.from({ length: n }, (_, i) => dot(...at(r, (i / n) * TAU), q)).join("");
const seal = (body) => ring(46.5, 2.6) + beads(39.5, 20, 1.3) + body;
const brand = () => seal(put(flame(5), 22, 20, 0.56));
const rosette = () => seal(put(lotus(4.8), 19.5, 26, 0.61));

/** Vòng quay trên lưng thẻ lúc chạy SQL: cung hở + hạt, nhìn ra được là đang quay. */
const halo = () => arc(47, -0.2, 0.22, 1.5) + arc(47, 0.3, 0.72, 1.5) + dot(...at(47, 0.26 * TAU), 2.2) + dot(...at(47, 0.76 * TAU), 2.2) + beads(39, 28, 0.9);

/** Vết nứt trên thẻ ✗, khung 250 × 370: từ mép trên bên phải nứt xuống, dừng trước khi chạm chữ lớn giữa thẻ. */
const crack = () =>
  line("M205 0L196 30 210 56 190 88 199 118 178 150 183 172", 2) + line("M210 56L232 68 238 84", 1.2) + line("M190 88L166 82 154 90", 1.2) + line("M199 118L222 134 226 152", 1.1);
/** Mép nước trên thẻ ✗, lặp ngang được, khung 264 × 54. SVG giữ tỉ lệ nên `mask-size` phải đúng cỡ này. */
const surf = () => `<path fill='#000' stroke='none' d='M0 13C22 4 44 4 66 13S110 22 132 13 176 4 198 13 242 22 264 13V54H0Z'/>`;

// ───────────── Ghi file
const svg = (w, h, body, more = "") => `url("data:image/svg+xml,${`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'${more} fill='none' stroke='#000' stroke-linecap='round' stroke-linejoin='round'>${body}</svg>`.replace(/#/g, "%23")}")`;
const MOTIFS = {
  ...Object.fromEntries(Object.entries({ fire, rings, earth, rule, brand, lotus: bloom, tree, waves, dew, rosette }).map(([k, f]) => [k, svg(100, 100, f())])),
  halo: svg(100, 100, halo()),
  crack: svg(250, 370, crack(), " preserveAspectRatio='none'"),
  surf: svg(264, 54, surf()),
};
const out = fileURLToPath(new URL("../components/desk/motifs.module.css", import.meta.url));
writeFileSync(out, `/* FILE SINH TỰ ĐỘNG bởi web/scripts/build-motifs.mjs: sửa hình ở đó rồi chạy lại, đừng sửa tay ở đây. */\n.motifs {\n${Object.entries(MOTIFS).map(([k, v]) => `  --m-${k}: ${v};`).join("\n")}\n}\n`);
console.log(Object.entries(MOTIFS).map(([k, v]) => `${k} ${(v.length / 1024).toFixed(1)}KB`).join(" · "));
