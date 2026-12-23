/**
 * Hoạ tiết trống đồng Đông Sơn, vẽ tĩnh, chỉ dành cho ticket Ready ở History (Khuê 2026-12-23: "hình vẽ trống đồng Việt Nam
 * nằm gần border ticket, no effect"). Tự vẽ theo bố cục mặt trống: mặt trời 14 tia ở giữa, vành vòng tròn chấm giữa, vành
 * chim Lạc bay ngược chiều kim đồng hồ, vành răng cưa. Xuất ra ảnh SVG làm mask → màu lấy từ CSS (--st).
 * Bản thử các cách đặt: design/labs/history-lab.html (chép nguyên các hàm dưới đây).
 */
const TAU = Math.PI * 2;
const r2 = (n: number) => Math.round(n * 100) / 100;
const polar = (r: number, a: number) => `${r2(r * Math.cos(a))} ${r2(r * Math.sin(a))}`;
const dot = (x: number, y: number, r: number) => `<circle cx='${r2(x)}' cy='${r2(y)}' r='${r}'/>`;
const ring = (x: number, y: number, r: number, w: number) => `<circle cx='${r2(x)}' cy='${r2(y)}' r='${r}' fill='none' stroke='#000' stroke-width='${w}'/>`;
const image = (w: number, h: number, box: string, body: string) =>
  `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='${box}'>${body}</svg>`)}")`;

/** Chim Lạc bay sang phải, khung 60 × 24: mỏ dài, mào hất ra sau, 2 cánh xoè, đuôi dài; các khe trắng là lông cánh / đuôi. */
const BIRD =
  "M60 12.4 47 9.6Q44 7 40 6.4L31 1.6 36.5 8.6 30 9.6 17 0 21.5 10 1 7.2 4 11.8 0 16 21.5 13.2 15 24 31 13.8 42 13Q46 13.4 47.4 12.4Z" +
  "M42.6 9.9a1.1 1.1 0 1 0 2.2 0a1.1 1.1 0 1 0-2.2 0ZM26 9.4 19.6 3.6 23 9.6ZM26 13.8 18.6 20.6 23 13.6ZM19 11.1 6 9.6 7 11.2ZM19 12.3 7 12.4 5.4 14Z";
const bird = (transform: string) => `<path fill-rule='evenodd' transform='${transform}' d='${BIRD}'/>`;

/** Mặt trống, đường kính `size` px. */
export function drumFace(size: number): string {
  const around = (n: number, f: (a: number) => string) => Array.from({ length: n }, (_, i) => f((i / n) * TAU - TAU / 4)).join("");
  const sun = `<path d='M${Array.from({ length: 28 }, (_, i) => polar(i % 2 ? 8.5 : 25, (i / 28) * TAU - TAU / 4)).join("L")}Z'/>`;
  const teeth = around(56, (a) => `<path d='M${polar(92, a - 0.05)}L${polar(98.5, a)}L${polar(92, a + 0.05)}Z'/>`);
  const birds = around(8, (a) => bird(`rotate(${r2((a * 360) / TAU - 90)}) translate(0 63) scale(.68) translate(-30 -12)`));
  const eyes = around(26, (a) => ring(38 * Math.cos(a), 38 * Math.sin(a), 3, 1.3) + dot(38 * Math.cos(a), 38 * Math.sin(a), 1));
  const rings = [28.5, 32.5, 43.5, 47, 79, 82.5, 90.5].map((r) => ring(0, 0, r, 1.2)).join("");
  const studs = around(48, (a) => dot(86.5 * Math.cos(a), 86.5 * Math.sin(a), 1.4));
  return image(size, size, "-100 -100 200 200", sun + eyes + birds + studs + teeth + rings + ring(0, 0, 99.2, 1.4));
}

/** Dải viền lặp ngang (1 nhịp `unit` × `height`): răng cưa sát mép, dưới là vòng tròn chấm giữa nối nhau bằng tiếp tuyến. */
export const EDGE = {
  unit: 24,
  height: 15,
  image: image(
    24,
    15,
    "0 0 24 15",
    `<path d='M0 0h6L3 4.6ZM6 0h6L9 4.6ZM12 0h6l-3 4.6ZM18 0h6l-3 4.6Z'/>${[4, 16].map((x) => ring(x, 10.4, 3, 1) + dot(x, 10.4, 1.1)).join("")}<path d='M6.6 12.4 13.4 8.4M18.6 12.4 25.4 8.4M-5.4 12.4 1.4 8.4' stroke='#000' stroke-width='1' fill='none'/>`,
  ),
};
