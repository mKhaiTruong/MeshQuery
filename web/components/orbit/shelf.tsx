"use client";
/**
 * Các card của t9 (Khuê 2026-12-22): t9 bên ngoài chỉ có header + các card, mỗi biểu đồ của báo cáo là 1 card dọc kiểu
 * Mobbin (ref design/refs/Screenshot 2026-12-22 144531.png): icon kiểu biểu đồ + số góc trên, câu tóm tắt chính của biểu đồ
 * to ở đáy, hover → card xám đi + lộ dòng "Bars · Open chart →". (Bản kệ đĩa trước đó: ref 142440, bỏ vì chỉnh kệ tốn công.)
 * Bấm 1 card → card nhấc lên rồi từ từ phóng phủ ~RECORD_COVER chat-div; phần chat-div còn lộ ra là nền mờ, bấm vào
 * (hoặc Esc) → card về chỗ. Mọi thông tin nằm TRONG card (Khuê: bên ngoài chỉ header + card).
 * Từ 2026-12-22 (Khuê: card 01 "vẫn ngộn"): số của CẢ báo cáo + ngày / người duyệt / nguồn tách ra 1 card Tổng quan rộng
 * ~44% hàng, 3 card biểu đồ nhỏ đứng sau (mặt card = tên biểu đồ).
 * Từ 2026-12-23 (Khuê: ném lời qua Tổng quan): chữ ở Tổng quan, hình ở card biểu đồ. Tổng quan mở = câu trả lời chữ to +
 * các câu còn lại, dải số ở giữa, ai duyệt + nguồn ở đáy; card biểu đồ mở = chỉ biểu đồ. Số nào cũng đi kèm "của tháng nào,
 * mấy campaign" (Khuê: "Chi phí 1 tỉ… chi phí cho cái gì?").
 * Tối đa 2 card biểu đồ (lib/dashboard-rules.ts): 01 trả lời câu hỏi, 02 cho biết vì sao / bao nhiêu tiền.
 */
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { ArrowRight, ChartBarBig, ChartColumnBig, ChartLine, ChartPie, LayoutDashboard, type LucideIcon } from "lucide-react";
import { createPortal } from "react-dom";
import type { DashCard, DashChart, DashScope } from "@/lib/dashboard-rules";
import { format, splitTitle } from "@/components/report/dashboardFormat";
import { domainLabel } from "@/lib/copy";
import type { PublishedReport } from "@/lib/contract";
import { formatSummaryMoney } from "@/lib/format";
import { sayPeriods, scopeText } from "@/lib/period-text";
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
const CARD_FRAME = 106; // px trong card biểu đồ mở không thuộc biểu đồ: lề trên + dưới, dòng "01 / 03" (.recordBody)
const LEAD_MAX = 220; // ký tự: lời tóm tắt ngắn hơn thì chữ to cả lời, dài hơn thì chỉ câu trả lời to (leadCount)

type Rect = { left: number; top: number; width: number; height: number };
type Phase = "opening" | "open" | "closing";
const OVERVIEW = "__overview"; // id của card Tổng quan (không trùng id biểu đồ)

export function Shelf({ report }: { report: PublishedReport }) {
  const { cards, charts, scope, sentences } = useReportParts(report);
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
        <OverviewFace cards={cards} scope={scope} report={report} />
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
                {opened ? <Face chart={opened} index={openedAt} /> : <OverviewFace cards={cards} scope={scope} report={report} />}
              </div>
              {opened ? (
                <div className={s.recordBody}>
                  <span className={s.recordNo}>
                    {pad(openedAt + 1)} / {pad(charts.length)}
                  </span>
                  <MiniChart chart={opened} room={to.height - CARD_FRAME} />
                </div>
              ) : (
                <div className={`${s.recordBody} ${s.overviewBody}`}>
                  <div>
                    <span className={s.recordNo}>OVERVIEW</span>
                    <Summary text={report.summary_text} sentences={sentences} />
                  </div>
                  {cards.length > 0 && <Stats cards={cards} scope={scope} />}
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

/** Mặt card biểu đồ (nhỏ): icon kiểu biểu đồ + số (như logo) góc trên; tên biểu đồ + tháng ở đáy; dòng meta chỉ lộ khi hover. */
function Face({ chart, index }: { chart: DashChart; index: number }) {
  const { icon: Icon, label } = KIND[chart.kind];
  const { main, period } = splitTitle(chart.title);
  return (
    <span className={s.face}>
      <span className={s.logo}>
        <Icon size={22} strokeWidth={2.2} />
        <span>{pad(index + 1)}</span>
      </span>
      <span className={s.foot}>
        <span className={s.headline}>{main}</span>
        {period && <span className={s.when}>{scopeText({ periods: period.split(" và ") })}</span>}
        <span className={s.more}>
          <span>
            {label} · Open chart <ArrowRight size={16} strokeWidth={2} />
          </span>
        </span>
      </span>
    </span>
  );
}

/** Mặt card Tổng quan: logo "Overview" + số của tháng nào, mấy campaign; lưới số của cả báo cáo; đáy = ai duyệt lúc nào. */
function OverviewFace({ cards, scope, report }: { cards: DashCard[]; scope: DashScope | null; report: PublishedReport }) {
  const d = new Date(report.published_at);
  return (
    <span className={`${s.face} ${s.overviewFace}`}>
      <span className={s.logo}>
        <LayoutDashboard size={26} strokeWidth={2.2} />
        <span>Overview</span>
        {scope && <span className={s.scope}>{scopeText(scope)}</span>}
      </span>
      {cards.length > 0 && (
        <span className={s.grid3} data-few={cards.length <= 4}>
          {cards.map((c) => (
            <span key={c.label} className={s.cell} data-attention={!!c.attention}>
              <span>{sayPeriods(c.label)}</span>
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

/** Cả lời tóm tắt (card Tổng quan mở): câu trả lời chữ to, các câu giải thích còn lại nhỏ hơn ở dưới, mỗi câu 1 dòng.
 *  Giữ nguyên chữ Analyst đã duyệt, chỉ bỏ gạch đầu dòng. */
function Summary({ text, sentences }: { text: string; sentences: string[] }) {
  if (!sentences.length) return null;
  const n = leadCount(sentences);
  const breaks = lineBreaks(text, sentences);
  const say = (t: string) => formatSummaryMoney(t.replace(/^-\s+/, ""));
  return (
    <>
      <p className={s.lead}>
        {sentences.slice(0, n).map((t, i) => (
          <Fragment key={i}>
            {breaks[i] && <br />}
            {say(t)}{" "}
          </Fragment>
        ))}
      </p>
      {n < sentences.length && (
        <ul className={s.rest}>
          {sentences.slice(n).map((t, i) => (
            <li key={i}>{say(t)}</li>
          ))}
        </ul>
      )}
    </>
  );
}

/** Mấy câu đầu là câu trả lời: lời ngắn (≤ LEAD_MAX) → cả lời; lời dài → câu đầu (câu kết luận); lời dạng danh sách
 *  ("…:" rồi "- Tổng: …") → dòng mở đầu + mục đầu. */
function leadCount(sentences: readonly string[]): number {
  if (sentences.join(" ").length <= LEAD_MAX) return sentences.length;
  return sentences[0].endsWith(":") ? 2 : 1;
}

/** Số của cả báo cáo (card Tổng quan mở ra): 1 dải số mảnh không khung (Khuê: 5 ô có nền làm card 01 rối), trên dải là số của
 *  tháng nào, mấy campaign; ghi chú của ô "Campaign cần chú ý" thành 1 dòng ⚑ dưới dải. */
function Stats({ cards, scope }: { cards: DashCard[]; scope: DashScope | null }) {
  const notes = cards.filter((c) => c.attention && c.note);
  return (
    <div className={s.statsBox}>
      {scope && <p className={s.scope}>{scopeText(scope)}</p>}
      <dl className={s.stats}>
        {cards.map((c) => (
          <div key={c.label} className={s.stat} data-attention={!!c.attention}>
            <dt>{sayPeriods(c.label)}</dt>
            <dd>
              {format(c.value, c.unit, c.signed)}
              {c.delta ? (
                <small>
                  {format(c.delta.value, c.delta.unit, true)}
                  {c.delta.base !== scope?.base && ` vs ${sayPeriods(c.delta.base)}`}
                </small>
              ) : (
                c.note && c.unit !== "count" && <small>{sayPeriods(c.note)}</small> // "Cao nhất" là của campaign nào / kỳ nào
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
