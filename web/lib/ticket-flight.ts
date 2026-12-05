/**
 * Manager đổi giữa "Ticket của tôi" và màn khác: ticket bay giữa "Gần đây" (sidebar) và dòng cùng ticket trong bảng.
 * Chụp lại lúc bấm (`captureTickets` / `captureRows`), bay khi màn mới đã dựng xong, trước khi vẽ (`flyTickets` / `flyBack`).
 * Chỉ dùng transform / opacity trên lớp phủ; khối / dòng thật nằm sẵn đúng chỗ bên dưới.
 */
const FLY_MS = 450;
const STAGGER_MS = 40;
const FADE_MS = 200;
/** Thời điểm (tỉ lệ) lớp bay đã khớp dòng thật và bắt đầu mờ đi. */
const LANDED = 0.6;
const EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
/** Trang mở chậm hơn mức này → không bay nữa. */
const EXPIRE_MS = 5000;

/** Cỡ chữ câu hỏi: dòng trong bảng 14px, khối ở sidebar 13px. */
const TEXT_SCALE = 14 / 13;

type Box = { left: number; top: number; width: number; height: number };
type Shot = { id?: string; node: HTMLElement; rect: Box; text?: DOMRect };
/** `to`: màn mà ảnh chụp sẽ bay tới. */
let shots: { to: "table" | "sidebar"; at: number; items: Shot[] } | null = null;

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const recentList = () => document.querySelector<HTMLElement>("[data-recent-list]");
const questionOf = (row: Element) => row.querySelector("td")!.firstElementChild!;
const colorOf = (el: Element) => getComputedStyle(el).color;
const onScreen = (r: DOMRect) => r.top < innerHeight && r.bottom > 0;

/** Các khối đang thấy trong "Gần đây". */
function visibleCards(list: HTMLElement) {
  const view = list.getBoundingClientRect();
  return [...list.querySelectorAll<HTMLElement>("[data-recent-id]")].filter((el) => {
    const r = el.getBoundingClientRect();
    return r.top + r.height / 2 > view.top && r.top < view.bottom;
  });
}

/** Phần dòng nhìn thấy được (bảng có thể đang cuộn ngang). */
function rowBox(row: Element): Box {
  const { left, top, width, height } = row.getBoundingClientRect();
  return { left, top, width: Math.min(width, row.closest("table")!.parentElement!.clientWidth), height };
}

const skinOf = (card: HTMLElement) => {
  const { backgroundColor: background, borderTopColor, borderRadius } = getComputedStyle(card);
  return { background, border: `1px solid ${borderTopColor}`, borderRadius };
};

/** Chụp tiêu đề + các ticket đang thấy trong "Gần đây". */
export function captureTickets() {
  shots = null;
  const list = recentList();
  if (!list || still()) return;
  const shoot = (el: HTMLElement): Shot => {
    const node = el.cloneNode(true) as HTMLElement;
    Object.assign(node.style, skinOf(el));
    return { id: el.dataset.recentId, node, rect: el.getBoundingClientRect() };
  };
  const heading = list.previousElementSibling as HTMLElement;
  shots = { to: "table", at: Date.now(), items: [{ node: heading.cloneNode(true) as HTMLElement, rect: heading.getBoundingClientRect() }, ...visibleCards(list).map(shoot)] };
}

/** Chụp các dòng đang thấy trong bảng "Ticket của tôi". */
export function captureRows() {
  shots = null;
  if (still()) return;
  const rows = [...document.querySelectorAll<HTMLTableRowElement>('tr[id^="ticket-"]')].filter((r) => onScreen(r.getBoundingClientRect()));
  const items = rows.map((row): Shot => {
    // Dòng tách khỏi bảng → bọc lại trong bảng riêng, giữ đúng bề rộng từng ô.
    const copy = row.cloneNode(true) as HTMLTableRowElement;
    copy.removeAttribute("id");
    copy.style.animation = "none";
    [...row.cells].forEach((c, i) => (copy.cells[i].style.width = `${c.getBoundingClientRect().width}px`));
    const table = row.closest("table")!.cloneNode(false) as HTMLTableElement;
    table.append(copy);
    return { id: row.id.slice("ticket-".length), node: table, rect: row.getBoundingClientRect(), text: questionOf(row).getBoundingClientRect() };
  });
  shots = { to: "sidebar", at: Date.now(), items };
}

/** Lấy ảnh chụp dành cho màn này. StrictMode (dev) gọi effect lại ngay sau đó → giữ ảnh thêm một chút. */
function takeShots(to: "table" | "sidebar") {
  const used = shots;
  if (used?.to !== to || Date.now() - used.at > EXPIRE_MS) return null;
  setTimeout(() => shots === used && (shots = null), 100);
  return used.items.map((s) => ({ ...s, node: s.node.cloneNode(true) as HTMLElement }));
}

/** Lớp phủ để bay: không chặn click, không sinh thanh cuộn. */
function openStage() {
  const layer = document.createElement("div");
  layer.inert = true;
  layer.style.cssText = "position:fixed;inset:0;overflow:hidden;pointer-events:none;z-index:40";
  document.body.append(layer);
  // Khối user nằm trên lớp bay: ticket cuối danh sách đang khuất một phần dưới nó không bị lộ ra.
  const userBlock = document.querySelector<HTMLElement>("[data-user-block]");
  if (userBlock) userBlock.style.zIndex = "41";
  const real: Animation[] = [];
  let flying = 0;
  return {
    put(el: HTMLElement, r: Box, style?: Partial<CSSStyleDeclaration>) {
      el.removeAttribute("id");
      Object.assign(el.style, { position: "absolute", margin: "0", boxSizing: "border-box", transformOrigin: "0 0", transition: "none" }, style);
      for (const k of ["left", "top", "width", "height"] as const) el.style[k] = `${r[k]}px`;
      layer.append(el);
      return el;
    },
    /** Thời gian của ticket tiếp theo; phần tử thật ẩn tới khi lớp bay phủ kín nó. */
    next(target: HTMLElement) {
      const delay = flying++ * STAGGER_MS;
      real.push(target.animate({ opacity: [0, 0] }, delay + FLY_MS * LANDED));
      const fade = { duration: FLY_MS, delay, fill: "both" } as const;
      return { fade, move: { ...fade, easing: EASE } };
    },
    fadeIn: (el: Element) => real.push(el.animate({ opacity: [0, 1] }, FADE_MS)),
    /** Hẹn giờ dọn; trả về hàm dọn, gọi lúc nào cũng được. */
    close() {
      const clean = () => {
        clearTimeout(timer);
        layer.remove();
        real.forEach((a) => a.cancel());
        if (userBlock) userBlock.style.zIndex = "";
      };
      const timer = setTimeout(clean, Math.max(FADE_MS, flying && FLY_MS + (flying - 1) * STAGGER_MS) + 50);
      return clean;
    },
  };
}

/** Biến đổi đưa khung `from` khớp lên khung `to`. */
const fit = (from: Box, to: Box) => `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(${to.width / from.width}, ${to.height / from.height})`;
/** Biến đổi đưa chữ `text` (nằm trong `box`) tới đúng chữ `to`. */
const fitText = (box: Box, text: Box, to: Box, k: number) =>
  `translate(${to.left - box.left - (text.left - box.left) * k}px, ${to.top - box.top - (text.top - box.top) * k}px) scale(${k})`;

const FRAME = { background: "var(--color-surface)", boxShadow: "var(--shadow-card)" };
const BARE = { background: "none", borderColor: "transparent" };

/** "Gần đây" → bảng. Trả về hàm dọn. */
export function flyTickets(): (() => void) | undefined {
  const items = takeShots("table");
  if (!items) return;
  // Bỏ hiệu ứng hiện dòng: đang trượt thì đo lệch và bảng nhú thanh cuộn.
  document.querySelectorAll('tr[id^="ticket-"]').forEach((tr) => tr.getAnimations().forEach((a) => a.finish()));
  const stage = openStage();
  for (const { id, node, rect } of items) {
    const row = id ? document.getElementById(`ticket-${id}`) : null;
    if (!row || !onScreen(row.getBoundingClientRect())) {
      stage.put(node, rect).animate({ opacity: [1, 0] }, { duration: FADE_MS, fill: "forwards" });
      continue;
    }
    const { move, fade } = stage.next(row);
    const to = rowBox(row);
    // Nền trắng phóng từ khối thành dòng.
    const frame = stage.put(document.createElement("div"), to, FRAME);
    frame.animate({ transform: [fit(to, rect), "none"] }, move);
    frame.animate({ opacity: [0, 1, 1, 0], offset: [0, 0.1, LANDED, 1] }, fade);
    // Viền + nền của khối, mờ dần khi phóng to.
    const { background, border, borderRadius } = node.style;
    const shell = stage.put(document.createElement("div"), rect, { background, border, borderRadius });
    shell.animate({ transform: ["none", fit(rect, to)] }, move);
    shell.animate({ opacity: [1, 0, 0], offset: [0, 0.35, 1] }, fade);
    // Câu hỏi bay tới đúng chữ trong dòng; nhãn + giờ mờ đi trước.
    const text = stage.put(node, rect, BARE);
    const [question, meta] = node.children;
    text.animate({ transform: ["none", fitText(rect, question.getBoundingClientRect(), questionOf(row).getBoundingClientRect(), TEXT_SCALE)] }, move);
    text.animate({ opacity: [1, 1, 0], offset: [0, LANDED, 1] }, fade);
    // Chữ sáng (nền navy) → chữ đậm (nền trắng), cùng nhịp với nền của khối.
    question.animate({ color: [colorOf(question), colorOf(questionOf(row)), colorOf(questionOf(row))], offset: [0, 0.35, 1] }, fade);
    meta?.animate({ opacity: [1, 0, 0], offset: [0, 0.3, 1] }, fade);
  }
  return stage.close();
}

/** Bảng → "Gần đây" (làm ngược). Trả về hàm dọn. */
export function flyBack(): (() => void) | undefined {
  const list = recentList();
  const items = list && takeShots("sidebar");
  if (!items) return;
  // Cả mục đang tự mờ dần vào (kèm trượt 4px) → bỏ, thay bằng hiệu ứng riêng cho tiêu đề và từng khối.
  list.parentElement!.getAnimations().forEach((a) => a.finish());
  const stage = openStage();
  stage.fadeIn(list.previousElementSibling!);
  const cards = new Map(visibleCards(list).map((el) => [el.dataset.recentId, el]));
  for (const { id, node, rect, text: from } of items) {
    const card = cards.get(id);
    if (!card) {
      stage.put(node, rect, { background: "var(--color-surface)" }).animate({ opacity: [1, 0] }, { duration: FADE_MS, fill: "forwards" });
      continue;
    }
    cards.delete(id);
    const { move, fade } = stage.next(card);
    const to = card.getBoundingClientRect();
    const question = card.firstElementChild!.getBoundingClientRect();
    // Nền trắng thu từ dòng về khối.
    const frame = stage.put(document.createElement("div"), rect, FRAME);
    frame.animate({ transform: ["none", fit(rect, to)] }, move);
    frame.animate({ opacity: [1, 1, 0], offset: [0, LANDED, 1] }, fade);
    // Viền + nền của khối, rõ dần khi thu nhỏ.
    const shell = stage.put(document.createElement("div"), to, skinOf(card));
    shell.animate({ transform: [fit(to, rect), "none"] }, move);
    shell.animate({ opacity: [0, 1, 1], offset: [0, LANDED, 1] }, fade);
    // Chữ của dòng mờ đi, chữ của khối rõ dần; câu hỏi của hai lớp luôn chồng khít.
    const row = stage.put(node, rect);
    const rowColor = colorOf(questionOf(row));
    row.animate({ transform: ["none", fitText(rect, from!, question, 1 / TEXT_SCALE)] }, move);
    row.animate({ opacity: [1, 0, 0], offset: [0, 0.3, 1] }, fade);
    // Phần ngoài câu hỏi mờ ngay từ đầu → không trôi ra ngoài khung đang thu nhỏ.
    row.querySelectorAll("td:not(:first-child), td > :not(:first-child)").forEach((el) => el.animate({ opacity: [1, 0, 0], offset: [0, 0.1, 1] }, fade));
    const text = stage.put(card.cloneNode(true) as HTMLElement, to, BARE);
    text.animate({ transform: [fitText(to, question, from!, TEXT_SCALE), "none"] }, move);
    text.animate({ opacity: [0, 1, 1], offset: [0, 0.3, 1] }, fade);
    const [label] = text.children;
    label.animate({ color: [rowColor, colorOf(label), colorOf(label)], offset: [0, LANDED, 1] }, fade);
    text.children[1]?.animate({ opacity: [0, 0, 1], offset: [0, 0.4, 1] }, fade);
  }
  cards.forEach((el) => stage.fadeIn(el)); // khối không có dòng đang thấy trong bảng
  return stage.close();
}
