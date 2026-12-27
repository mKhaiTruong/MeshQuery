"use client";
/**
 * Các card của t9 (Khuê 2026-12-22): t9 bên ngoài chỉ có header + các card, mỗi biểu đồ của báo cáo là 1 card dọc kiểu
 * Mobbin (ref design/refs/Screenshot 2026-12-22 144531.png): icon kiểu biểu đồ + số góc trên, câu tóm tắt chính của biểu đồ
 * to ở đáy, hover → card xám đi + lộ dòng "Bars · Open chart →". (Bản kệ đĩa trước đó: ref 142440, bỏ vì chỉnh kệ tốn công.)
 * Bấm 1 card → card nhấc lên rồi từ từ phóng phủ ~RECORD_COVER chat-div; phần chat-div còn lộ ra là nền mờ, bấm vào
 * (hoặc Esc) → card về chỗ. Mọi thông tin nằm TRONG card (Khuê: bên ngoài chỉ header + card).
 * Card đầu = Overview (overview.tsx): câu trả lời, mọi chữ, ai duyệt + nguồn; các card sau = biểu đồ, mở ra chỉ có biểu đồ
 * (Khuê 2026-12-23: ném lời qua Tổng quan). Hàng card cao hết trang.
 * Tối đa 2 card biểu đồ (lib/dashboard-rules.ts): 01 trả lời câu hỏi, 02 cho biết vì sao / bao nhiêu tiền.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { ArrowRight, ChartBarBig, ChartColumnBig, ChartLine, ChartPie, type LucideIcon } from "lucide-react";
import { createPortal } from "react-dom";
import type { DashChart } from "@/lib/dashboard-rules";
import { splitTitle } from "@/components/report/dashboardFormat";
import type { PublishedReport, ReportContext } from "@/lib/contract";
import { scopeText } from "@/lib/period-text";
import { reportAnswer } from "@/lib/report-answer";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { MiniChart } from "./charts";
import { OverviewFace, OverviewInside } from "./overview";
import { useReportParts } from "./report";
import { Thumb, facePoints, starsOf } from "./thumb";
import s from "./shelf.module.css";

const RECORD_COVER = 0.78; // đĩa mở chiếm chừng này bề rộng / cao chat-div (phần còn lại = nền bấm để thoát)
const OPEN_MS = 1100; // nhấc lên + phóng ra
const CLOSE_MS = 750; // về kệ
const LIFT_AT = 0.28; // phần đầu của OPEN_MS: chỉ nhấc thẳng lên khỏi kệ
const LIFT_PX = 34; // nhấc cao chừng này trước khi phóng
const EASE = "cubic-bezier(0.65, 0, 0.25, 1)";
const CARD_FRAME = 106; // px trong card biểu đồ mở không thuộc biểu đồ: lề trên + dưới, dòng "01 / 03" (.chartBody)
/** Bề ngang hàng card theo số biểu đồ: Overview + từng biểu đồ (Khuê 2026-12-23: mỗi biểu đồ 20% thì ngột ngạt).
 *  480px = Overview vẫn đủ chỗ cho 4 nhãn số trên 1 hàng ở màn nhỏ. */
const COLUMNS = ["1fr", "minmax(0, 60fr) minmax(0, 40fr)", "minmax(min(480px, 60%), 52fr) minmax(0, 24fr) minmax(0, 24fr)"];

type Rect = { left: number; top: number; width: number; height: number };
type Phase = "opening" | "open" | "closing";
const OVERVIEW = "__overview"; // id của card Tổng quan (không trùng id biểu đồ)

export function Shelf({ report, context }: { report: PublishedReport; context?: ReportContext | null }) {
  const { cards, charts, scope, sentences } = useReportParts(report);
  const answer = useMemo(() => reportAnswer(report), [report]);
  const stars = useMemo(() => starsOf(charts, answer?.name), [charts, answer]);
  const overview = { report, context, cards, charts, scope, sentences, answer };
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

  const opened = open ? charts.find((c) => c.id === open.id) : undefined;
  const openedAt = opened ? charts.indexOf(opened) : -1;
  const to = open ? target(open.frame) : null;
  const keep = (id: string) => (el: HTMLButtonElement | null) => {
    if (el) sleeves.current.set(id, el);
    else sleeves.current.delete(id);
  };

  return (
    <div ref={box} className={s.grid} style={{ gridTemplateColumns: COLUMNS[charts.length] }}>
      <button
        ref={keep(OVERVIEW)}
        type="button"
        className={s.sleeve}
        data-out={open?.id === OVERVIEW}
        aria-label="Open overview"
        onClick={() => pick(OVERVIEW)}
      >
        <OverviewFace {...overview} />
      </button>
      {charts.map((c, i) => (
        <button
          key={c.id}
          ref={keep(c.id)}
          type="button"
          className={s.sleeve}
          data-out={open?.id === c.id}
          aria-label={`Open chart ${i + 1}: ${c.title}`}
          onClick={() => pick(c.id)}
        >
          <Face chart={c} index={i} stars={stars} />
        </button>
      ))}
      {open &&
        (opened || open.id === OVERVIEW) &&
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
            <div ref={record} className={s.record} data-phase={open.phase} role="dialog" aria-modal aria-label={opened?.title ?? "Overview"}>
              <div className={s.recordCover} aria-hidden>
                {opened ? <Face chart={opened} index={openedAt} stars={stars} /> : <OverviewFace {...overview} />}
              </div>
              {opened ? (
                <div className={`${s.recordBody} ${s.chartBody}`}>
                  <span className={s.recordNo}>
                    {pad(openedAt + 1)} / {pad(charts.length)}
                  </span>
                  <MiniChart chart={opened} room={to.height - CARD_FRAME} />
                </div>
              ) : (
                <OverviewInside {...overview} />
              )}
            </div>
          </>,
          open.host,
        )}
    </div>
  );
}

const KIND: Record<DashChart["kind"], { icon: LucideIcon; label: string }> = {
  hbar: { icon: ChartBarBig, label: "Bars" },
  column: { icon: ChartColumnBig, label: "Columns" },
  line: { icon: ChartLine, label: "Trend" },
  donut: { icon: ChartPie, label: "Share" },
};

/** Mặt card biểu đồ: icon kiểu biểu đồ + số (như logo) góc trên; biểu đồ thu nhỏ; tên biểu đồ + tháng ở đáy; dòng meta chỉ
 *  lộ khi hover. */
function Face({ chart, index, stars }: { chart: DashChart; index: number; stars: Set<string> }) {
  const { icon: Icon, label } = KIND[chart.kind];
  const { main, period } = splitTitle(chart.title);
  const shown = chart.kind === "hbar" || chart.kind === "column" ? facePoints(chart, stars).length : chart.data.length;
  const under = [period && scopeText({ periods: period.split(" và ") }), shown < chart.data.length && `${shown}/${chart.data.length} ${chart.id.includes("_by_channel:") ? "kênh" : "campaign"}`].filter(Boolean).join(" · ");
  return (
    <span className={`${s.face} ${s.chartFace}`}>
      <span className={s.logo}>
        <Icon size={22} strokeWidth={2.2} />
        <span>{pad(index + 1)}</span>
      </span>
      <Thumb chart={chart} stars={stars} />
      <span className={s.foot}>
        <span className={s.headline}>{main}</span>
        {under && <span className={s.when}>{under}</span>}
        <span className={s.more}>
          <span>
            {label} · Open chart <ArrowRight size={16} strokeWidth={2} />
          </span>
        </span>
      </span>
    </span>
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
