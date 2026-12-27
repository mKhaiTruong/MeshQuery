"use client";
/**
 * Card Overview của t9: mặt card và phần bên trong lúc mở (cơ chế mở / đóng: shelf.tsx).
 * Mặt card = câu trả lời bằng số lớn + dải số của cả báo cáo.
 * Mở ra = đúng câu trả lời đó + lời Analyst đã duyệt, bên cạnh là hình "vì sao / nghĩa là gì" kể bằng tiền, đáy là nguồn
 * (Khuê 2026-12-23: mặt card đẹp mà bên trong nhạt thì kỳ; người không rành số cũng phải hiểu). Dải số không lặp lại ở đây.
 * Số nào cũng đi kèm "của ai, tháng nào" (Khuê: "Chi phí 1 tỉ… chi phí cho cái gì?").
 */
import { Fragment, useMemo, type CSSProperties } from "react";
import { ArrowRight, LayoutDashboard } from "lucide-react";
import type { PublishedInsight, PublishedReport, ReportContext } from "@/lib/contract";
import type { DashCard, DashChart, DashScope } from "@/lib/dashboard-rules";
import { domainLabel } from "@/lib/copy";
import { format } from "@/lib/dash-format";
import { sayPeriods, scopeText, saySummary } from "@/lib/period-text";
import { restCards, type Answer, type Story } from "@/lib/report-answer";
import { analystNote, rangeNote, recheckNote, scopeLabel, sentence } from "@/lib/report-scope";
import { TONE, faded, seriesColor } from "./charts";
import { lineBreaks } from "./report";
import c from "./charts.module.css";
import o from "./overview.module.css";
import s from "./shelf.module.css";

export interface OverviewParts {
  report: PublishedReport;
  context?: ReportContext | null;
  cards: DashCard[];
  charts: DashChart[];
  scope: DashScope | null;
  sentences: string[];
  answer: Answer | null;
}

/** Mặt card. Báo cáo không có số để trả lời → lưới số (không có cả số thì lời Analyst), ai duyệt lúc nào. */
export function OverviewFace({ report, context, cards, charts, scope, sentences, answer }: OverviewParts) {
  const d = new Date(report.published_at);
  const insights = report.business_insights?.length ?? 0;
  return (
    <span className={`${s.face} ${o.face}`}>
      <Head scope={scope} answer={answer} />
      {answer ? (
        <BigAnswer answer={answer} charts={charts} context={context} />
      ) : cards.length > 0 ? (
        <span className={o.grid3} data-few={cards.length <= 4}>
          {cards.map((x) => (
            <Cell key={x.label} card={x} />
          ))}
        </span>
      ) : (
        <span className={o.quote}>{wordsOf(report.summary_text, sentences)[0]}</span>
      )}
      {!answer && <Changed context={context} />}
      <span className={s.foot}>
        {answer ? (
          <Strip cards={restCards(cards, answer)} of={answer.rest} />
        ) : (
          <span className={o.byline}>
            {report.approved_by ? `Approved by ${report.approved_by} · ${day(d)}` : DRAFT}
          </span>
        )}
        <span className={s.more}>
          <span>
            {insights ? `${insights} insight${insights > 1 ? "s" : ""}` : "Sources"} · Open overview <ArrowRight size={16} strokeWidth={2} />
          </span>
        </span>
      </span>
    </span>
  );
}

/** Bên trong card. Trái: câu trả lời + lời Analyst; phải: hình kể chuyện, không có hình thì lời Analyst sang phải.
 *  Không có cả câu trả lời bằng số → lời Analyst thành chữ to, dưới là dải số. */
export function OverviewInside({ report, context, cards, charts, scope, sentences, answer }: OverviewParts) {
  // Campaign bị ⚑ mà câu trả lời lớn chưa nhắc tới.
  const flags = cards.flatMap((x) => (x.attention && x.note ? x.note.split("\n") : [])).filter((x) => !answer || !x.startsWith(`${answer.name} ·`));
  const [lead, others] = useMemo(() => wordsOf(report.summary_text, sentences), [report.summary_text, sentences]);
  const story = answer?.story;
  const wide = !!story && report.summary_text.length > BESIDE_MAX;
  const words = (
    <div className={o.words} data-lead={!answer}>
      <p className={o.lead}>{lead}</p>
      {!wide && <Others lines={others} />}
    </div>
  );
  const flagged = flags.map((x) => (
    <p key={x} className={o.flag}>
      ⚑ {x}
    </p>
  ));
  return (
    <div className={`${s.recordBody} ${o.inside}`}>
      <Head scope={scope} answer={answer} />
      {answer ? (
        <div className={o.main}>
          <div className={o.left}>
            <BigAnswer answer={answer} charts={charts} context={context} />
            {story && words}
          </div>
          <div className={o.right}>
            {story ? <StoryBars story={story} /> : words}
            {flagged}
          </div>
          {wide && (
            <div className={o.wide}>
              <Others lines={others} />
            </div>
          )}
        </div>
      ) : (
        <>
          <Changed context={context} />
          {words}
          {flagged}
          <Strip cards={cards} />
        </>
      )}
      <Insights items={report.business_insights ?? []} />
      <Meta report={report} context={context} />
    </div>
  );
}

/** Nhận định kinh doanh Analyst đã duyệt ở Gate 2 (backend chỉ trả nhận định đã xác minh). Không có → không vẽ gì. */
function Insights({ items }: { items: PublishedInsight[] }) {
  if (!items.length) return null;
  return (
    <section className={o.insights} aria-label="Insights">
      <h3>{items.length > 1 ? "Insights" : "Insight"}</h3>
      <ul>
        {items.map((x) => (
          <li key={x.insight_id}>{saySummary(x.text)}</li>
        ))}
      </ul>
    </section>
  );
}

/** Báo cáo không có số lớn để ghi chú cạnh (BigAnswer) thì vẫn phải nói Analyst đã đổi phạm vi, hay khoảng hỏi đã bị cắt. */
function Changed({ context }: Pick<OverviewParts, "context">) {
  const text = sentence([rangeNote(context), analystNote(context)]);
  return text ? <span className={o.changed}>{text}</span> : null;
}

/** Logo "Overview" + số của tháng nào, mấy campaign. Mặt card và bên trong đặt cùng chỗ → lúc mở logo đứng yên. */
function Head({ scope, answer }: Pick<OverviewParts, "scope" | "answer">) {
  return (
    <span className={`${s.logo} ${o.logo}`}>
      <LayoutDashboard size={26} strokeWidth={2.2} />
      <span>Overview</span>
      {/* Có câu trả lời lớn thì tên chỉ số + mấy campaign đã nằm cạnh số, ở đây chỉ còn tháng nào. */}
      {scope && <span className={o.scope}>{scopeText(answer ? { periods: scope.periods, base: scope.base } : scope)}</span>}
    </span>
  );
}

/** Màu của 1 chuỗi trên các biểu đồ đang hiện; không biểu đồ nào vẽ chuỗi đó → không có màu để nhắc. */
function colorIn(charts: DashChart[], key: string | undefined): string | undefined {
  for (const x of charts) {
    const i = "series" in x ? x.series.findIndex((sr) => sr.key === key) : -1;
    if ("series" in x && i >= 0) return seriesColor(x.series, i);
  }
}

/** Câu trả lời của ticket bằng 1 dòng số lớn: số của ai, từ bao nhiêu → bao nhiêu; dưới mỗi số là nó là gì (ô màu = màu của
 *  chuỗi đó trên biểu đồ bên cạnh). */
function BigAnswer({ answer: { name, note, unit, figures }, charts, context }: { answer: Answer } & Pick<OverviewParts, "charts" | "context">) {
  const changed = sentence([rangeNote(context), analystNote(context)]) || undefined;
  // Analyst đổi kênh thì câu của Analyst đã nói kênh nào → khỏi nói 2 lần.
  const about = [context?.changed_by_analyst.includes("channels") ? undefined : scopeLabel(context), note].filter(Boolean).join(" · ");
  const text = figures.map((f) => format(f.value, unit));
  const colors = figures.map((f) => colorIn(charts, f.series));
  return (
    <span className={o.answer} style={{ "--chars": text.join("→→").length } as CSSProperties}>
      <span className={o.name}>
        <span>{name}</span>
        {(about || changed) && (
          <small>
            {about}
            {changed && (
              <em>
                {about && " · "}
                {changed}
              </em>
            )}
          </small>
        )}
      </span>
      <span className={o.figures}>
        {figures.map((f, i) => (
          <Fragment key={f.label}>
            {i > 0 && <ArrowRight strokeWidth={2.4} aria-label="→" />}
            <span className={o.figure}>
              <b>{text[i]}</b>
              <span>
                {colors[i] && <i style={{ background: colors[i] }} />}
                {f.label}
              </span>
            </span>
          </Fragment>
        ))}
      </span>
    </span>
  );
}

/** Vài thanh mập cùng thước đo dưới 1 câu kết luận; mọc ra lúc card mở xong như biểu đồ. Trên 3 dòng → nhãn nằm bên trái. */
function StoryBars({ story: { title, unit, suffix = "", signed, rows } }: { story: Story }) {
  const values = rows.flatMap((r) => r.bars.map((b) => b.value));
  const min = Math.min(0, ...values);
  const span = Math.max(0, ...values) - min || 1;
  const at = (v: number) => ((v - min) / span) * 100;
  const text = (v: number) => format(v, unit, signed) + suffix;
  // Chỗ chừa cho số ở đầu thanh dài nhất, tính bằng em: số chữ × 0,6 × cỡ chữ của .tip b (1,2em) / .tip small (0,9em).
  const tip = Math.max(...rows.flatMap((r) => r.bars.map((b) => text(b.value).length * 0.72 + (b.note ? b.note.length + 1 : 0) * 0.54)));
  return (
    <div className={o.story} data-many={rows.length > 3}>
      <p className={o.storyTitle}>
        {title.split(/(?<=,) /).map((x, i) => (
          <Fragment key={i}>
            {i > 0 && " "}
            <span>{x}</span>
          </Fragment>
        ))}
      </p>
      <div className={o.rows} style={{ "--tip": tip } as CSSProperties}>
        {rows.map((r, ri) => (
          <div key={r.label} className={o.row} style={{ "--i": ri } as CSSProperties}>
            <span className={o.rowLabel}>
              <span>{r.label}</span>
              {r.note && <small>{r.note}</small>}
            </span>
            <span className={o.bars}>
              {r.bars.map((b, i) => {
                const [left, right] = [at(b.value), at(0)].sort((x, y) => x - y);
                const color = TONE[r.tone];
                return (
                  <span key={i} className={o.track}>
                    <i className={c.grow} style={{ left: `${left}%`, width: `${right - left}%`, background: b.old ? faded(color) : color, transformOrigin: b.value < 0 ? "right" : "left" }} />
                    <span className={`${o.tip} ${c.show}`} style={{ left: `${right}%` }}>
                      <b>{text(b.value)}</b>
                      {b.note && <small>{b.note}</small>}
                    </span>
                  </span>
                );
              })}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Các số còn lại, 1 hàng; `of` = số của ai. */
function Strip({ cards, of }: { cards: DashCard[]; of?: string }) {
  if (!cards.length) return null;
  return (
    <span className={o.strip}>
      {of && <span className={o.stripOf}>{of}</span>}
      <span className={o.stripRow}>
        {cards.map((x) => (
          <Cell key={x.label} card={x}>
            {x.delta ? (
              <small>{format(x.delta.value, x.delta.unit, true)}</small>
            ) : (
              x.note && x.unit !== "count" && <small>{sayPeriods(x.note)}</small> // "Cao nhất" là của campaign nào / kỳ nào
            )}
          </Cell>
        ))}
      </span>
    </span>
  );
}

function Cell({ card, children }: { card: DashCard; children?: React.ReactNode }) {
  return (
    <span className={o.cell} data-attention={!!card.attention}>
      <span>{sayPeriods(card.label)}</span>
      <b>{format(card.value, card.unit, card.signed)}</b>
      {children}
    </span>
  );
}

const BESIDE_MAX = 260; // ký tự: lời ngắn nằm hết dưới câu trả lời (cột trái), dài hơn thì các câu sau trải hết bề ngang
const LEAD_MAX = 220; // ký tự: lời tóm tắt ngắn hơn thì cả lời là câu trả lời, dài hơn thì chỉ câu đầu (leadCount)

/** Lời tóm tắt = [câu trả lời, các câu giải thích còn lại]. Giữ nguyên chữ Analyst đã duyệt, chỉ bỏ gạch đầu dòng. */
function wordsOf(text: string, sentences: string[]): [React.ReactNode, string[]] {
  const say = (t: string) => saySummary(t.replace(/^-\s+/, ""));
  const n = leadCount(sentences);
  const breaks = lineBreaks(text, sentences);
  const lead = sentences.slice(0, n).map((t, i) => (
    <Fragment key={i}>
      {breaks[i] && <br />}
      {say(t)}{" "}
    </Fragment>
  ));
  return [lead, sentences.slice(n).map(say)];
}

function Others({ lines }: { lines: string[] }) {
  if (!lines.length) return null;
  return (
    <ul className={o.others}>
      {lines.map((t, i) => (
        <li key={i}>{t}</li>
      ))}
    </ul>
  );
}

/** Mấy câu đầu là câu trả lời: lời ngắn (≤ LEAD_MAX) → cả lời; lời dài → câu đầu (câu kết luận); lời dạng danh sách
 *  ("…:" rồi "- Tổng: …") → dòng mở đầu + mục đầu. */
function leadCount(sentences: readonly string[]): number {
  if (sentences.join(" ").length <= LEAD_MAX) return sentences.length;
  return sentences[0].endsWith(":") ? 2 : 1;
}

/** Chân card: ngày duyệt · người duyệt, nguồn số liệu mỗi domain. */
function Meta({ report, context }: Pick<OverviewParts, "report" | "context">) {
  const d = new Date(report.published_at);
  const again = recheckNote(context);
  return (
    <footer className={o.meta}>
      <span>
        {report.approved_by ? `${pad(d.getHours())}:${pad(d.getMinutes())} · ${day(d)} · approved by ${report.approved_by}` : DRAFT}
        {again && ` · ${again}`}
      </span>
      {report.sources.map((x) => (
        <span key={x.domain}>
          <b>{domainLabel(x.domain)}</b> {x.metric_definition}
        </span>
      ))}
    </footer>
  );
}

const DRAFT = "Draft · not sent yet"; // bản Analyst đang xem ở Gate 2 (chưa có người duyệt)
const pad = (n: number) => String(n).padStart(2, "0");
const day = (d: Date) => `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
