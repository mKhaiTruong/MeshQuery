"use client";
/**
 * Gate 2 trên bàn: chia ra đúng các card Manager sẽ thấy (kệ của t9, orbit/shelf.tsx), dựng từ bản nháp. "Source rows ^" = bảng
 * thô để đối chiếu. Lời tóm tắt: code viết thì khoá (backend chỉ nhận đúng bản đó), còn lại sửa được ở "Edit the words ^".
 */
import { useMemo, useState } from "react";
import { useReportDecision } from "@/hooks/mutations";
import { EDITED_SUMMARY_MAX, type DomainResult, type DraftReport, type PublishedReport, type TicketView } from "@/lib/contract";
import { cellNumber, formatCell, withoutIds } from "@/lib/format";
import { sayPeriod } from "@/lib/plan-cards";
import { canApproveReport, reportSummaryMode } from "@/lib/ticket-selectors";
import { Shelf } from "@/components/orbit/shelf";
import { DecisionBar, type Asking, type Decide } from "./decide";
import { Sheet } from "./sheet";
import s from "./desk.module.css";

/** Bản nháp dưới dạng báo cáo Manager sẽ nhận; chưa có người duyệt. */
function preview(view: TicketView, draft: DraftReport, summary: string): PublishedReport {
  const { evidence, report_id, chart_choice, business_insights } = draft;
  const { rows, comparisons, thresholds, metric_table, trend_table } = evidence;
  const insights = business_insights?.insights.length ? business_insights.insights : null;
  return withoutIds({
    report_id, chart_choice, rows, comparisons, thresholds, metric_table, trend_table,
    summary_text: summary, business_insights: insights, sources: [], approved_by: "", published_at: view.ticket.updated_at,
  });
}

export function ReportTable({ view, draft, decide }: { view: TicketView; draft: DraftReport; decide: Decide }) {
  const id = view.ticket.ticket_id;
  const send = useReportDecision(id, { toast: false });
  const [asking, setAsking] = useState<Asking>(null);
  const [sheet, setSheet] = useState<"rows" | "words" | null>(null);
  const [summary, setSummary] = useState(draft.summary_text ?? "");
  const mode = reportSummaryMode(draft);
  const canType = mode === "editable" || mode === "required";
  const edited = canType && summary.trim() !== (draft.summary_text ?? "").trim();
  const report = useMemo(() => preview(view, draft, summary), [view, draft, summary]);
  const unchecked = view.insight_gate?.blocking ?? 0;
  const status = unchecked
    ? `${unchecked} insight${unchecked > 1 ? "s" : ""} still to check.`
    : mode === "unavailable"
      ? "This report has no summary, so it can’t be sent."
      : !summary.trim()
        ? "Write the summary before sending."
        : edited
          ? "You changed the words."
          : undefined;
  const ready = canApproveReport(view, summary) && !unchecked;
  const at = { revision: draft.evidence.plan_revision, ...(draft.revision ? { report_revision: draft.revision } : {}) };

  return (
    <>
      <div className={s.stage}>
        <div className={s.report} data-deal>
          <Shelf report={report} />
        </div>
        <div className={s.pulls}>
          <button type="button" className={s.pull} onClick={() => setSheet("rows")}>
            Source rows ^
          </button>
          {canType && (
            <button type="button" className={s.pull} data-alert={!summary.trim() || undefined} onClick={() => setSheet("words")}>
              Edit the words ^
            </button>
          )}
          {unchecked > 0 && (
            <a className={s.pull} href={`/queue/${encodeURIComponent(id)}`}>
              Check insights
            </a>
          )}
        </div>
      </div>
      <DecisionBar
        asking={asking}
        setAsking={setAsking}
        mode={ready ? "go" : undefined}
        approve="Send to the Manager"
        running="Sending…"
        status={status}
        canApprove={ready}
        decide={decide}
        onApprove={() => decide.run("approve", () => send.mutateAsync({ action: "approve", ...at, ...(edited ? { edited_summary: summary.trim() } : {}) }))}
        onSay={(action, feedback) => decide.run(action, () => send.mutateAsync({ action, ...at, feedback }))}
      />
      {sheet === "rows" && (
        <Sheet title="Source rows" onClose={() => setSheet(null)}>
          {draft.evidence.domain_results.map((r) => (
            <Rows key={r.query_id} r={r} />
          ))}
        </Sheet>
      )}
      {sheet === "words" && (
        <Sheet title="Summary" onClose={() => setSheet(null)}>
          <textarea className={s.words} value={summary} maxLength={EDITED_SUMMARY_MAX} aria-label="Summary" autoFocus onChange={(e) => setSummary(e.target.value)} />
          <p className={s.why}>Numbers must match the source rows, or the report won’t be sent.</p>
        </Sheet>
      )}
    </>
  );
}

function Rows({ r }: { r: DomainResult }) {
  const at = r.columns.indexOf("period");
  const period = at >= 0 && r.rows.length ? ` · ${sayPeriod(String(r.rows[0][at]))}` : "";
  return (
    <section className={s.query}>
      <h3>
        {r.domain === "marketing" ? "Marketing" : "Sales"}
        {period}{" "}
        <small>{r.status === "source_error" ? "didn’t answer" : `${r.rows.length} row${r.rows.length === 1 ? "" : "s"}`}</small>
      </h3>
      <div className={s.rowsBox}>
        <table className={s.rows}>
          <thead>
            <tr>
              {r.columns.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.rows.map((row, i) => (
              <tr key={i}>
                {row.map((x, j) => (
                  <td key={j} data-number={cellNumber(x) !== null}>
                    {formatCell(x)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
