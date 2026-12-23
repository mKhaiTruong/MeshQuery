"use client";
/**
 * Các card của t9 (Khuê 2026-12-22): t9 bên ngoài chỉ có header + các card, mỗi biểu đồ của báo cáo là 1 card dọc kiểu
 * Mobbin (ref design/refs/Screenshot 2026-12-22 144531.png): icon kiểu biểu đồ + số góc trên, câu tóm tắt chính của biểu đồ
 * to ở đáy, hover → card xám đi + lộ dòng "Bars · Open chart →". (Bản kệ đĩa trước đó: ref 142440, bỏ vì chỉnh kệ tốn công.)
 * Bấm 1 card → card nhấc lên rồi từ từ phóng phủ ~RECORD_COVER chat-div; phần chat-div còn lộ ra là nền mờ, bấm vào
 * (hoặc Esc) → card về chỗ. Mọi thông tin nằm TRONG card (Khuê: bên ngoài chỉ header + card): card mở = biểu đồ đọc được
 * + các câu của lời tóm tắt nói về nó + chân (ngày duyệt · người duyệt · nguồn). Card 01 thêm thẻ số + các câu không nhắc
 * biểu đồ nào.
 * Từ 2026-12-22 (Khuê: card 01 "vẫn ngộn"): số của CẢ báo cáo + ngày / người duyệt / nguồn tách ra 1 card Tổng quan rộng
 * ~44% hàng, 3 card biểu đồ nhỏ đứng sau (mặt card = tên biểu đồ). Card biểu đồ mở = chỉ biểu đồ + các câu nói về nó.
 * Card Tổng quan mở (2026-12-23) = câu trả lời chữ to ở trên (`leadOf`), dải số ở giữa, ai duyệt + nguồn ở đáy.
 */
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { ArrowRight, ChartBarBig, ChartColumnBig, ChartLine, ChartPie, LayoutDashboard, type LucideIcon } from "lucide-react";
import { createPortal } from "react-dom";
import type { DashCard, DashChart } from "@/lib/dashboard-rules";
import { format } from "@/components/report/dashboardFormat";
import { domainLabel } from "@/lib/copy";
import type { PublishedReport } from "@/lib/contract";
import type { SentenceLink } from "@/lib/sentence-charts";
import { formatSummaryMoney } from "@/lib/format";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { MiniChart } from "./charts";
import { lineBreaks, useReportParts } from "./report";
import s from "./shelf.module.css";

const RECORD_COVER = 0.78; // đĩa mở chiếm chừng này bề rộng / cao chat-div (phần còn lại = nền bấm để thoát)
const OPEN_MS = 1100; // nhấc lên + phóng ra
const CLOSE_MS = 750; // về kệ
const LIFT_AT = 0.28; // phần đầu của OPEN_MS: chỉ nhấc thẳng lên khỏi kệ
const LIFT_PX = 34; // nhấc cao chừng này trước khi phóng
const EASE = "cubic-bezier(0.65, 0, 0.25, 1)";
const LEAD_MAX = 220; // ký tự: lời tóm tắt ngắn hơn thì card Tổng quan hiện cả lời, dài hơn thì chỉ câu trả lời (leadOf)

type Rect = { left: number; top: number; width: number; height: number };
type Phase = "opening" | "open" | "closing";
const OVERVIEW = "__overview"; // id của card Tổng quan (không trùng id biểu đồ)

export function Shelf({ report }: { report: PublishedReport }) {
  const { cards, charts, sentences, links } = useReportParts(report);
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
    <div ref={box} className={s.grid} style={{ "--minis": charts.length } as CSSProperties}>
      <button
        ref={keep(OVERVIEW)}
        type="button"
        className={`${s.sleeve} ${s.overview}`}
        data-out={open?.id === OVERVIEW}
        aria-label="Open overview"
        onClick={() => pick(OVERVIEW)}
      >
        <OverviewFace cards={cards} report={report} />
      </button>
      {charts.map((c, i) => (
        <button
          key={c.id}
          ref={keep(c.id)}
          type="button"
          className={`${s.sleeve} ${s.mini}`}
          data-out={open?.id === c.id}
          aria-label={`Open chart ${i + 1}: ${c.title}`}
          onClick={() => pick(c.id)}
        >
          <Face chart={c} index={i} />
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
                {opened ? <Face chart={opened} index={openedAt} /> : <OverviewFace cards={cards} report={report} />}
              </div>
              {opened ? (
                <div className={s.recordBody}>
                  <span className={s.recordNo}>
                    {pad(openedAt + 1)} / {pad(charts.length)}
                  </span>
                  <MiniChart chart={opened} height={Math.max(220, Math.round(to.height * 0.5))} />
                  <Related id={opened.id} first={openedAt === 0} sentences={sentences} links={links} />
                </div>
              ) : (
                <div className={`${s.recordBody} ${s.overviewBody}`}>
                  <div>
                    <span className={s.recordNo}>OVERVIEW</span>
                    <Lead text={report.summary_text} sentences={sentences} />
                  </div>
                  {cards.length > 0 && <Stats cards={cards} />}
                  <Meta report={report} />
                </div>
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

/** Mặt card biểu đồ (nhỏ): icon kiểu biểu đồ + số (như logo) góc trên; tên biểu đồ ở đáy; dòng meta chỉ lộ khi hover. */
function Face({ chart, index }: { chart: DashChart; index: number }) {
  const { icon: Icon, label } = KIND[chart.kind];
  return (
    <span className={s.face}>
      <span className={s.logo}>
        <Icon size={22} strokeWidth={2.2} />
        <span>{pad(index + 1)}</span>
      </span>
      <span className={s.foot}>
        <span className={s.headline}>{keepPeriod(chart.title)}</span>
        <span className={s.more}>
          <span>
            {label} · Open chart <ArrowRight size={16} strokeWidth={2} />
          </span>
        </span>
      </span>
    </span>
  );
}

/** Mặt card Tổng quan: logo "Overview", lưới số của cả báo cáo, đáy = ai duyệt lúc nào. */
function OverviewFace({ cards, report }: { cards: DashCard[]; report: PublishedReport }) {
  const d = new Date(report.published_at);
  return (
    <span className={`${s.face} ${s.overviewFace}`}>
      <span className={s.logo}>
        <LayoutDashboard size={26} strokeWidth={2.2} />
        <span>Overview</span>
      </span>
      {cards.length > 0 && (
        <span className={s.grid3} data-few={cards.length <= 4}>
          {cards.map((c) => (
            <span key={c.label} className={s.cell} data-attention={!!c.attention}>
              <span>{c.label}</span>
              <b>{format(c.value, c.unit, c.signed)}</b>
            </span>
          ))}
        </span>
      )}
      <span className={s.foot}>
        <span className={s.byline}>
          Approved by {report.approved_by} · {pad(d.getDate())}/{pad(d.getMonth() + 1)}/{d.getFullYear()}
        </span>
        <span className={s.more}>
          <span>
            Sources · Open overview <ArrowRight size={16} strokeWidth={2} />
          </span>
        </span>
      </span>
    </span>
  );
}

/** Câu trả lời của báo cáo (card Tổng quan mở): Manager hỏi gì thì thấy đáp án ngay ở đây, khỏi phải mở card 01. */
function Lead({ text, sentences }: { text: string; sentences: string[] }) {
  const lead = leadOf(sentences);
  const breaks = lineBreaks(text, sentences);
  if (!lead.length) return null;
  return (
    <p className={s.lead}>
      {lead.map((t, i) => (
        <Fragment key={i}>
          {breaks[i] && <br />}
          {formatSummaryMoney(t)}{" "}
        </Fragment>
      ))}
    </p>
  );
}

/** Lời ngắn (≤ LEAD_MAX) → cả lời. Lời dài → câu đầu (câu kết luận); lời dạng danh sách ("…:" rồi "- Tổng: …") → dòng mở
 *  đầu + mục đầu. Giữ nguyên chữ Analyst đã duyệt, chỉ bỏ gạch đầu dòng. */
function leadOf(sentences: readonly string[]): string[] {
  const whole = sentences.join(" ").length <= LEAD_MAX;
  const n = whole ? sentences.length : sentences[0].endsWith(":") ? 2 : 1;
  return sentences.slice(0, n).map((t) => t.replace(/^-\s+/, ""));
}

/** Các câu của lời tóm tắt nói về biểu đồ này (linkSentences). */
function Related({ id, first, sentences, links }: { id: string; first: boolean; sentences: readonly string[]; links: readonly SentenceLink[][] }) {
  const said = sentences.filter((_, i) => links[i]?.some((l) => l.chartId === id) || (first && !links[i]?.length));
  if (!said.length) return null;
  return (
    <ul className={s.related}>
      {said.map((t, i) => (
        <li key={i}>{formatSummaryMoney(t)}</li>
      ))}
    </ul>
  );
}

/** Số của cả báo cáo (card Tổng quan mở ra): 1 dải số mảnh không khung (Khuê: 5 ô có nền làm card 01 rối); ghi chú của ô
 *  "Cần chú ý" thành 1 dòng ⚑ dưới dải. */
function Stats({ cards }: { cards: DashCard[] }) {
  const notes = cards.filter((c) => c.attention && c.note);
  return (
    <div className={s.statsBox}>
      <dl className={s.stats}>
        {cards.map((c) => (
          <div key={c.label} className={s.stat} data-attention={!!c.attention}>
            <dt>{c.label}</dt>
            <dd>
              {format(c.value, c.unit, c.signed)}
              {c.delta && (
                <small>
                  {format(c.delta.value, c.delta.unit, true)} vs {c.delta.base}
                </small>
              )}
            </dd>
          </div>
        ))}
      </dl>
      {notes.map((c) => (
        <p key={c.label} className={s.flag}>
          ⚑ {c.note}
        </p>
      ))}
    </div>
  );
}

/** Chân đĩa: ngày duyệt · người duyệt, nguồn số liệu mỗi domain. */
function Meta({ report }: { report: PublishedReport }) {
  const d = new Date(report.published_at);
  const p2 = (n: number) => String(n).padStart(2, "0");
  return (
    <footer className={s.meta}>
      <span>
        {p2(d.getHours())}:{p2(d.getMinutes())} · {p2(d.getDate())}/{p2(d.getMonth() + 1)}/{d.getFullYear()} · approved by {report.approved_by}
      </span>
      {report.sources.map((x) => (
        <span key={x.domain}>
          <b>{domainLabel(x.domain)}</b> {x.metric_definition}
        </span>
      ))}
    </footer>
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
/** Kỳ "2026-10" trong tên biểu đồ không bị bẻ đôi ở dấu gạch khi card hẹp. */
const keepPeriod = (t: string) =>
  t.split(/(\d{4}-\d{2})/).map((x, i) => (i % 2 ? <span key={i} className={s.period}>{x}</span> : x));
