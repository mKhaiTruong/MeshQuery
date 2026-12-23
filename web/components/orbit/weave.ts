/**
 * Dải hoa văn thổ cẩm, chỉ dành cho ticket Ready ở History (Khuê 2026-12-23: perfect ticket phải có dấu riêng, kiểu hoạ tiết
 * dân tộc). Hoạ tiết vẽ theo ô như mũi thêu (# = 1 mũi), ghép thành 1 nhịp lặp lại, xuất ra ảnh SVG làm mask → màu lấy từ CSS.
 * Đây là hình học thổ cẩm chung, không chép hoa văn của riêng dân tộc nào. Bản thử: design/labs/history-lab.html.
 */
const DIAMOND = ["....#....", "...###...", "..##.##..", ".##.#.##.", "##.###.##", ".##.#.##.", "..##.##..", "...###...", "....#...."];
const PERSON = ["#..###..#", "#..###..#", "##..#..##", ".#######.", "...###...", "...###...", "..#####..", ".##...##.", "##.....##"];
const STAR = ["..#...#..", ".###.###.", "####.####", ".###.###.", "....#....", ".###.###.", "####.####", ".###.###.", "..#...#.."];
const PEAKS = ["#...#", "##.##", ".###.", "..#..", ".....", "..#..", ".###.", "##.##", "#...#"];

const STITCH = 2; // px mỗi mũi
const GAP = 2; // mũi trống giữa 2 hoạ tiết
const MOTIFS = [DIAMOND, PEAKS, PERSON, PEAKS, STAR, PEAKS, PERSON, PEAKS];

const widthOf = (motifs: string[][]) => motifs.reduce((n, m) => n + m[0].length + GAP, 0);
const cells = widthOf(MOTIFS);
let x = 0;
const path = MOTIFS.map((m) => {
  const d = m.flatMap((row, y) => [...row].map((c, i) => (c === "#" ? `M${x + i} ${y}h1v1h-1z` : ""))).join("");
  x += m[0].length + GAP;
  return d;
}).join("");
const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='${cells * STITCH}' height='${9 * STITCH}' viewBox='0 0 ${cells} 9' shape-rendering='crispEdges'><path d='${path}'/></svg>`;

export const WEAVE = {
  image: `url("data:image/svg+xml,${encodeURIComponent(svg)}")`,
  /** Bề rộng 1 nhịp (px). */
  unit: cells * STITCH,
  /** Lúc nghỉ chỉ hiện 5 hoạ tiết đầu: thoi · đỉnh · người · đỉnh · sao. */
  rest: (widthOf(MOTIFS.slice(0, 5)) - GAP) * STITCH,
};
