"use client";
/**
 * Kệ đĩa của t9 (Khuê 2026-12-22, ảnh ref design/refs/Screenshot 2026-12-22 142440.png): mỗi biểu đồ của báo cáo là 1
 * bìa đĩa vuông dựng trên tấm ván (bìa = phần vạch của biểu đồ, không chữ: CoverArt). Bấm 1 đĩa → đĩa nhấc lên khỏi kệ
 * rồi từ từ phóng lên phủ ~RECORD_COVER chat-div; phần chat-div còn lộ ra là nền mờ, bấm vào (hoặc Esc) → đĩa về kệ.
 * Đĩa đã mở = biểu đồ đầy đủ + các câu trong lời tóm tắt nói về nó.
 * `lifted`: biểu đồ câu đang hover trong lời tóm tắt nói tới → đĩa đó nhô lên.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import type { DashChart } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import { formatSummaryMoney } from "@/lib/format";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { CoverArt, MiniChart } from "./charts";
import s from "./shelf.module.css";

const PER_SHELF = 3; // số đĩa mỗi tầng kệ
const RECORD_COVER = 0.78; // đĩa mở chiếm chừng này bề rộng / cao chat-div (phần còn lại = nền bấm để thoát)
const OPEN_MS = 1100; // nhấc lên + phóng ra
const CLOSE_MS = 750; // về kệ
const LIFT_AT = 0.28; // phần đầu của OPEN_MS: chỉ nhấc thẳng lên khỏi kệ
const LIFT_PX = 34; // nhấc cao chừng này trước khi phóng
const EASE = "cubic-bezier(0.65, 0, 0.25, 1)";

type Rect = { left: number; top: number; width: number; height: number };
type Phase = "opening" | "open" | "closing";

export function Shelf({
  charts,
  sentences,
  links,
  lifted,
}: {
  charts: DashChart[];
  sentences: readonly string[];
  links: readonly SentenceLink[][];
  lifted: ReadonlySet<string>;
}) {
  const reduced = useReducedMotion();
  const box = useRef<HTMLDivElement>(null);
  const sleeves = useRef(new Map<string, HTMLButtonElement>());
  const record = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<{ id: string; phase: Phase; frame: Rect; radius: string; host: Element } | null>(null);

  // Khung chat-div (section chứa kệ): đĩa mở + nền mờ nằm đúng trên khung này.
  const frameOf = () => {
    const el = box.current?.closest("section");
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { rect: { left: r.left, top: r.top, width: r.width, height: r.height }, radius: getComputedStyle(el).borderRadius };
  };
  const sleeveRect = (id: string): Rect | null => {
    const r = sleeves.current.get(id)?.getBoundingClientRect();
    return r ? { left: r.left, top: r.top, width: r.width, height: r.height } : null;
  };

  const pick = (id: string) => {
    const f = frameOf();
    if (!f || open) return;
    // Portal vào <main> của Manager (không phải body) để còn thừa hưởng biến màu --chat-* / Invert Color.
    setOpen({ id, phase: "opening", frame: f.rect, radius: f.radius, host: box.current?.closest("main") ?? document.body });
  };
  const close = useCallback(() => setOpen((o) => (o && o.phase !== "closing" ? { ...o, phase: "closing" } : o)), []);

  // Chạy animation theo pha. Đĩa là phần tử fixed: animate left/top/width/height (1 phần tử, nội dung đầy đủ chỉ hiện
  // khi đã mở xong → không phải tính lại layout biểu đồ mỗi frame).
  useLayoutEffect(() => {
    const el = record.current;
    if (!open || !el) return;
    const from = sleeveRect(open.id);
    const to = target(open.frame);
    if (!from) return;
    const px = (r: Rect) => ({ left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
    const up = { ...from, top: from.top - LIFT_PX };
    if (open.phase === "opening") {
      const a = el.animate(
        [
          { ...px(from), offset: 0 },
          { ...px(up), offset: LIFT_AT, easing: EASE },
          { ...px(to), offset: 1 },
        ],
        { duration: reduced ? 0 : OPEN_MS, easing: "ease-out", fill: "forwards" },
      );
      a.onfinish = () => setOpen((o) => (o && o.phase === "opening" ? { ...o, phase: "open" } : o));
      return () => a.cancel();
    }
    if (open.phase === "open") {
      Object.assign(el.style, px(to));
      return;
    }
    const a = el.animate([px(to), { ...px(up), offset: 0.7 }, px(from)], { duration: reduced ? 0 : CLOSE_MS, easing: EASE, fill: "forwards" });
    a.onfinish = () => setOpen(null);
    return () => a.cancel();
  }, [open, reduced]);

  // Esc = cất đĩa; đổi cỡ cửa sổ khi đang mở → đo lại khung, đĩa nhảy thẳng tới chỗ mới.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    const onResize = () => {
      const f = frameOf();
      if (f) setOpen((o) => (o ? { ...o, frame: f.rect, phase: o.phase === "opening" ? "open" : o.phase } : o));
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onResize);
    };
  }, [open, close]);

  const rows: DashChart[][] = [];
  for (let i = 0; i < charts.length; i += PER_SHELF) rows.push(charts.slice(i, i + PER_SHELF));
  const opened = open ? charts.find((c) => c.id === open.id) : undefined;
  const openedAt = opened ? charts.indexOf(opened) : -1;
  const to = open ? target(open.frame) : null;

  return (
    <div ref={box} className={s.shelves}>
      {rows.map((row, r) => (
        <div key={r} className={s.tier}>
          <div className={s.sleeves}>
            {row.map((c) => {
              const i = charts.indexOf(c);
              return (
                <button
                  key={c.id}
                  ref={(el) => {
                    if (el) sleeves.current.set(c.id, el);
                    else sleeves.current.delete(c.id);
                  }}
                  type="button"
                  className={s.sleeve}
                  data-tone={tone(i)}
                  data-lift={lifted.has(c.id)}
                  data-out={open?.id === c.id}
                  aria-label={`Open chart ${i + 1}: ${c.title}`}
                  onClick={() => pick(c.id)}
                >
                  <Cover chart={c} index={i} />
                </button>
              );
            })}
          </div>
          <div className={s.plank} aria-hidden />
        </div>
      ))}
      {open &&
        opened &&
        to &&
        createPortal(
          <>
            <div
              className={s.scrim}
              data-show={open.phase !== "closing"}
              style={{ ...rectStyle(open.frame), borderRadius: open.radius }}
              onClick={close}
              aria-hidden
            />
            <div ref={record} className={s.record} data-phase={open.phase} data-tone={tone(openedAt)} role="dialog" aria-modal aria-label={opened.title}>
              <div className={s.recordCover} aria-hidden>
                <Cover chart={opened} index={openedAt} />
              </div>
              <div className={s.recordBody}>
                <span className={s.recordNo}>
                  {pad(openedAt + 1)} / {pad(charts.length)}
                </span>
                <MiniChart chart={opened} height={Math.max(220, Math.round(to.height * 0.5))} />
                <Related id={opened.id} sentences={sentences} links={links} />
              </div>
            </div>
          </>,
          open.host,
        )}
    </div>
  );
}

/** Bìa: số thứ tự góc trên, vạch biểu đồ ở giữa, tên dưới. */
function Cover({ chart, index }: { chart: DashChart; index: number }) {
  return (
    <span className={s.cover}>
      <span className={s.coverNo}>{pad(index + 1)}</span>
      <span className={s.coverArt}>
        <CoverArt chart={chart} />
      </span>
      <span className={s.coverTitle}>{chart.title}</span>
    </span>
  );
}

/** Các câu của lời tóm tắt nói về biểu đồ này (linkSentences). */
function Related({ id, sentences, links }: { id: string; sentences: readonly string[]; links: readonly SentenceLink[][] }) {
  const said = sentences.filter((_, i) => links[i]?.some((l) => l.chartId === id));
  if (!said.length) return null;
  return (
    <ul className={s.related}>
      {said.map((t, i) => (
        <li key={i}>{formatSummaryMoney(t)}</li>
      ))}
    </ul>
  );
}

/** Chỗ đĩa mở: giữa khung chat-div, RECORD_COVER bề rộng / cao. */
function target(f: Rect): Rect {
  const width = f.width * RECORD_COVER;
  const height = f.height * RECORD_COVER;
  return { left: f.left + (f.width - width) / 2, top: f.top + (f.height - height) / 2, width, height };
}

const rectStyle = (r: Rect): CSSProperties => ({ left: r.left, top: r.top, width: r.width, height: r.height });
const pad = (n: number) => String(n).padStart(2, "0");
/** Bìa xen kẽ mực / giấy cho giống 1 dãy bìa album. */
const tone = (i: number) => (i % 2 === 0 ? "ink" : "paper");
