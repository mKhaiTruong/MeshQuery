"use client";
/**
 * Báo cáo Ready trong câu trả lời của chat-div (Khuê 2026-12-22: bỏ nút nghe của màn báo cáo cũ; biểu đồ nằm ngay trong chat):
 * lời tóm tắt + 1 khung biểu đồ (nhiều biểu đồ → hàng số nhỏ 01 02 03 để đổi).
 * Rê chuột lên 1 câu → biểu đồ câu đó nói tới hiện ra, điểm câu nhắc tới đậm, còn lại mờ.
 * Nối câu ↔ biểu đồ: `linkSentences` (lib/sentence-charts.ts, tất định, trước đây chạy theo giọng đọc).
 * Trang t9 (1 ticket Ready mở từ History) là kệ đĩa: shelf.tsx.
 */
import { Fragment, useMemo, useState } from "react";
import { CalendarClock, PencilLine } from "lucide-react";
import type { PublishedReport, ReportContext } from "@/lib/contract";
import { buildDashboard } from "@/lib/dashboard-rules";
import { linkSentences, type SentenceLink } from "@/lib/sentence-charts";
import { withoutIds } from "@/lib/format";
import { analystNotice, rangeNotice, recheckNote, scopeLabel, sentence } from "@/lib/report-scope";
import { splitSentences } from "@/lib/sentences";
import { saySummary } from "@/lib/period-text";
import { MiniChart } from "./charts";
import s from "./report.module.css";

/** Biểu đồ + câu + câu ↔ biểu đồ của 1 báo cáo (dùng chung chat-div và kệ t9). */
export function useReportParts(report: PublishedReport) {
  const { cards, charts, scope } = useMemo(() => buildDashboard(report, report.chart_choice?.id), [report]);
  const sentences = useMemo(() => splitSentences(report.summary_text), [report.summary_text]);
  const links = useMemo(() => linkSentences(sentences, charts), [sentences, charts]);
  return { cards, charts, scope, sentences, links };
}

export function ReportView({ report: raw, context }: { report: PublishedReport; context?: ReportContext | null }) {
  const report = useMemo(() => withoutIds(raw), [raw]);
  const { charts, sentences, links } = useReportParts(report);
  const breaks = useMemo(() => lineBreaks(report.summary_text, sentences), [report.summary_text, sentences]);
  const [hover, setHover] = useState<number | null>(null);
  const [pick, setPick] = useState(0);
  const focus: SentenceLink[] = hover === null ? [] : (links[hover] ?? []);

  // Câu đang rê nói tới biểu đồ nào thì tạm hiện biểu đồ đó; rời câu → về biểu đồ đã chọn.
  const again = recheckNote(context);
  const about = sentence([scopeLabel(context), again, again && `approved by ${report.approved_by}`]);
  const notices = [analystNotice(context), rangeNotice(context)];
  const shown = charts.find((c) => c.id === (focus[0]?.chartId ?? charts[pick]?.id));

  return (
    <div className={s.report}>
      {notices.map((notice, i) => {
        const Icon = i ? CalendarClock : PencilLine;
        return (
          notice && (
            <p key={i} className={s.notice} role="note">
              <Icon size={18} strokeWidth={2.2} aria-hidden />
              <span>
                <b>{notice.what}</b> {notice.before}
              </span>
            </p>
          )
        );
      })}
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
              {saySummary(t)}{" "}
            </span>
          </Fragment>
        ))}
      </p>
      {about && <p className={s.about}>{about}</p>}
      {shown && (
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
                  onClick={() => setPick(i)}
                >
                  {String(i + 1).padStart(2, "0")}
                </button>
              ))}
            </div>
          )}
          <MiniChart key={shown.id} chart={shown} focus={focus.find((l) => l.chartId === shown.id) ?? null} />
        </div>
      )}
    </div>
  );
}

/** Câu i bắt đầu dòng mới trong lời gốc (danh sách "- Tổng: …" của báo cáo xu hướng) → true: giữ xuống dòng. */
export function lineBreaks(text: string, sentences: readonly string[]): boolean[] {
  let from = 0;
  return sentences.map((x, i) => {
    const at = text.indexOf(x, from);
    const brk = i > 0 && at > from && text.slice(from, at).includes("\n");
    if (at >= 0) from = at + x.length;
    return brk;
  });
}
