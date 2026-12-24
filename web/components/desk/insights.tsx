"use client";
/**
 * Gate 2, nhận định AI viết: mỗi nhận định 1 thẻ giấy, lời ở trên, các số nó dựa vào ở dưới, chấm ✓ / ✗ như Gate 1. ✓ = gửi kèm
 * báo cáo cho Manager, ✗ = bỏ. Trái với số liệu (backend kiểm) thì chỉ bỏ được. Chấm xong bấm nút dưới mới gửi, một lượt.
 */
import { useRef } from "react";
import { useInsightEvidence } from "@/hooks/tickets";
import type { DraftReport } from "@/lib/contract";
import { formatSummaryMoney } from "@/lib/format";
import { proofOf } from "@/lib/insight-review";
import type { Decide } from "./decide";
import { Veil } from "./sheet";
import { Judge, Tide, type Verdict } from "./slot";
import s from "./desk.module.css";
import c from "./cards.module.css";

export type InsightVerdicts = Record<string, Verdict | undefined>;

export function InsightTable({
  id,
  draft,
  verdicts,
  onJudge,
  onSettle,
  onClose,
  decide: { busy, error },
}: {
  id: string;
  draft: DraftReport;
  verdicts: InsightVerdicts;
  onJudge: (insightId: string, v: Verdict) => void;
  /** Gửi mọi ✓ / ✗; xong thì gọi `close`. */
  onSettle: (close: () => void) => void;
  onClose: () => void;
  decide: Decide;
}) {
  const data = draft.business_insights!;
  const evidence = useInsightEvidence(id, data.evidence_id);
  const claims = evidence.data?.evidence_id === data.evidence_id ? evidence.data.verified_claims : null;
  // Đang gửi: thẻ bị bỏ biến mất dần khỏi bản nháp → giữ nguyên các thẻ trên bàn tới khi xong.
  const shown = useRef(data.insights);
  if (!busy) shown.current = data.insights;
  const items = shown.current;
  const names = new Map(draft.evidence.rows.map((r) => [r.campaign_id, r.campaign_name]));

  const keep = items.filter((x) => verdicts[x.insight_id] === "ok").length;
  const drop = items.filter((x) => verdicts[x.insight_id] === "no").length;
  const left = items.length - keep - drop;
  const saved = !drop && items.every((x) => x.review_status === "verified");
  const all = items.length > 1 ? `all ${items.length}` : "it";
  const label = busy ? "Saving…" : left ? `${left} left to check` : saved ? "Done" : !drop ? `Keep ${all}` : !keep ? `Drop ${all}` : `Keep ${keep}, drop ${drop}`;

  return (
    <Veil label="Insights" onClose={onClose}>
      {(close) => (
        <div className={s.hand}>
          {/* Tới 4 thẻ thì chung 1 hàng; nhiều hơn thì 3 thẻ 1 hàng, cuộn xuống, nút gửi vẫn dính đáy. */}
          <div className={c.insights} style={{ "--cols": items.length > 4 ? 3 : items.length } as React.CSSProperties}>
            {items.map((x, i) => {
              const verdict = verdicts[x.insight_id];
              const wrong = x.verdict === "unsupported";
              return (
                <div key={x.insight_id} className={c.slotWrap} style={{ "--i": i } as React.CSSProperties}>
                  <article className={c.insight} data-verdict={verdict}>
                    <h3 className={c.title}>Insight {i + 1}</h3>
                    <div className={c.insightBody}>
                      <p className={c.claim}>{formatSummaryMoney(x.text)}</p>
                      {wrong && <p className={c.clash}>The numbers say otherwise, so it can only be dropped.</p>}
                      {claims ? (
                        proofOf(x, claims, names).map(({ who, rows }) => (
                          <dl key={who} className={c.proof}>
                            <dt>{who}</dt>
                            {rows.map((r) => (
                              <dd key={r.what}>
                                <span>{r.what}</span>
                                <b>{r.value}</b>
                              </dd>
                            ))}
                          </dl>
                        ))
                      ) : (
                        <p className={c.next}>{evidence.isError ? "The numbers behind this didn’t load, so it can’t be kept yet." : "…"}</p>
                      )}
                      {x.next_analysis && (
                        <p className={c.next}>
                          <b>Next step</b> {formatSummaryMoney(x.next_analysis)}
                        </p>
                      )}
                    </div>
                    {verdict === "ok" && <span className={c.seal} aria-hidden />}
                    {verdict === "no" && <Tide />}
                  </article>
                  <Judge label={`Insight ${i + 1}`} verdict={verdict} disabled={!!busy} onlyNo={wrong || !claims} onJudge={(v) => onJudge(x.insight_id, v)} />
                </div>
              );
            })}
          </div>
          <footer className={s.handBar}>
            {error ? (
              <p className={s.problem} role="alert">
                {error.message}
              </p>
            ) : (
              <p className={s.note}>The Manager only sees the ones you keep.</p>
            )}
            <button type="button" className={s.act} disabled={!!busy || left > 0} onClick={() => (saved ? close() : onSettle(close))}>
              {label}
            </button>
          </footer>
        </div>
      )}
    </Veil>
  );
}
