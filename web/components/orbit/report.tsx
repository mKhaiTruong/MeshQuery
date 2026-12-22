"use client";
/**
 * Báo cáo Ready ở tông chat-div (Khuê 2026-12-22: bỏ nút nghe của màn báo cáo cũ; biểu đồ nằm ngay trong chat).
 * - `chat`: lời tóm tắt + 1 khung biểu đồ (nhiều biểu đồ → hàng tên nhỏ để đổi), nằm trong câu trả lời của chat-div.
 * - `full`: thẻ số + lời tóm tắt + mọi biểu đồ + nguồn (trang 1 ticket trong result-div).
 * Rê chuột lên 1 câu → biểu đồ câu đó nói tới hiện ra (chat) / sáng lên (full), điểm câu nhắc tới đậm, còn lại mờ.
 * Nối câu ↔ biểu đồ: `linkSentences` (lib/sentence-charts.ts, tất định, trước đây chạy theo giọng đọc).
 */
import { Fragment, useMemo, useState } from "react";
import type { PublishedReport } from "@/lib/contract";
import { buildDashboard, type DashCard } from "@/lib/dashboard-rules";
import { linkSentences, type SentenceLink } from "@/lib/sentence-charts";
import { splitSentences } from "@/hooks/useReportReader";
import { formatSummaryMoney } from "@/lib/format";
import { format } from "@/components/report/dashboardFormat";
import { domainLabel } from "@/lib/copy";
import { MiniChart } from "./charts";
import s from "./report.module.css";

export function ReportView({
  report,
  mode,
}: {
  report: PublishedReport;
  mode: "chat" | "full";
}) {
  const { cards, charts } = useMemo(
    () => buildDashboard(report, report.chart_choice?.id),
    [report],
  );
  const sentences = useMemo(
    () => splitSentences(report.summary_text),
    [report.summary_text],
  );
  const breaks = useMemo(
    () => lineBreaks(report.summary_text, sentences),
    [report.summary_text, sentences],
  );
  const links = useMemo(
    () => linkSentences(sentences, charts),
    [sentences, charts],
  );
  const [hover, setHover] = useState<number | null>(null);
  const [pick, setPick] = useState(0);
  const focus: SentenceLink[] = hover === null ? [] : (links[hover] ?? []);
  const linkFor = (id: string) => focus.find((l) => l.chartId === id) ?? null;

  // chat: câu đang rê nói tới biểu đồ nào thì tạm hiện biểu đồ đó; rời câu → về biểu đồ đã chọn.
  const shownId =
    mode === "chat" ? (focus[0]?.chartId ?? charts[pick]?.id) : null;
  const shown = charts.find((c) => c.id === shownId);

  return (
    <div className={s.report} data-mode={mode}>
      {mode === "full" && cards.length > 0 && <Cards cards={cards} />}
      <p className={s.summary} onMouseLeave={() => setHover(null)}>
        {sentences.map((t, i) => (
          <Fragment key={i}>
            {breaks[i] && <br />}
            <span
              className={s.sentence}
              data-linked={(links[i]?.length ?? 0) > 0}
              data-on={hover === i}
              data-off={hover !== null && hover !== i}
              onMouseEnter={() => setHover(i)}
            >
              {formatSummaryMoney(t)}{" "}
            </span>
          </Fragment>
        ))}
      </p>
      {mode === "chat" && shown && (
        <div className={s.stage}>
          {charts.length > 1 && (
            <div className={s.tabs} role="tablist" aria-label="Charts">
              {charts.map((c, i) => (
                <button
                  key={c.id}
                  type="button"
                  role="tab"
                  aria-selected={c.id === shown.id}
                  className={s.tab}
                  onClick={(e) => {
                    e.stopPropagation();
                    setPick(i);
                  }}
                >
                  {String(i + 1).padStart(2, "0")}
                </button>
              ))}
            </div>
          )}
          <MiniChart key={shown.id} chart={shown} focus={linkFor(shown.id)} />
        </div>
      )}
      {mode === "full" && (
        <>
          <div className={s.charts}>
            {charts.map((c) => (
              <div
                key={c.id}
                className={s.panel}
                data-lit={!!linkFor(c.id)}
                data-dim={focus.length > 0 && !linkFor(c.id)}
              >
                <MiniChart chart={c} focus={linkFor(c.id)} />
              </div>
            ))}
          </div>
          <Sources report={report} />
        </>
      )}
    </div>
  );
}

/** Câu i bắt đầu dòng mới trong lời gốc (danh sách "- Tổng: …" của báo cáo xu hướng) → true: giữ xuống dòng. */
function lineBreaks(text: string, sentences: readonly string[]): boolean[] {
  let from = 0;
  return sentences.map((x, i) => {
    const at = text.indexOf(x, from);
    const brk = i > 0 && at > from && text.slice(from, at).includes("\n");
    if (at >= 0) from = at + x.length;
    return brk;
  });
}

function Cards({ cards }: { cards: DashCard[] }) {
  return (
    <ul className={s.cards}>
      {cards.map((c) => (
        <li key={c.label} className={s.card} data-attention={!!c.attention}>
          <span className={s.cardLabel}>{c.label}</span>
          <span className={s.cardValue}>
            {format(c.value, c.unit, c.signed)}
          </span>
          {c.delta ? (
            <span className={s.cardNote}>
              {format(c.delta.value, c.delta.unit, true)} vs {c.delta.base}
            </span>
          ) : (
            c.note && <span className={s.cardNote}>{c.note}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

function Sources({ report }: { report: PublishedReport }) {
  if (!report.sources.length) return null;
  return (
    <dl className={s.sources}>
      {report.sources.map((x) => (
        <div key={x.domain}>
          <dt>{domainLabel(x.domain)}</dt>
          <dd>{x.metric_definition}</dd>
        </div>
      ))}
    </dl>
  );
}
