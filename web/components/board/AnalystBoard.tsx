"use client";
/**
 * Review Table của Analyst kiểu thẻ bài (prototype, route /board, chưa nối API).
 * Khung kiểu MLflow: sidebar làn (tự thu gọn) · breadcrumb. Lịch sử nằm ở mặt sau thẻ đề (bấm để lật). Vùng chính = Review Table:
 * ticket treo phía trên (xếp chồng như rèm, hover → vén ra + trượt xuống), bấm hoặc kéo thả → thẻ bay xuống bàn.
 */
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { Check, ChevronRight, Lock, Moon, RotateCcw, Sun, X } from "lucide-react";
import { useTheme } from "@/lib/theme";
import { LANES, TICKETS, type Lane, type Slot, type Ticket } from "./boardData";
import s from "./board.module.css";

type Verdict = "ok" | "no";

/** Ghép SQL đầy đủ từ các thẻ slot (prototype: chỉ để xem). */
function fullSql(t: Ticket) {
  if (!t.slots) return "-- Ticket này không có kế hoạch SQL ở bước hiện tại.";
  return `SELECT a.campaign_id,\n  ${t.slots
    .filter((x) => x.sql)
    .map((x) => `${x.sql}   -- ${x.label}`)
    .join("\n  ")}`;
}
type Drag = { id: string; x: number; y: number; offX: number; offY: number; w: number; h: number; moved: boolean };

const CARD_W = 196;
const CARD_GAP = 18;

export function AnalystBoard() {
  const [theme, setTheme] = useTheme();
  const [lane, setLane] = useState<Lane>("gate1");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [verdicts, setVerdicts] = useState<Record<string, Record<string, Verdict>>>({});
  const [inspect, setInspect] = useState<{ key: string; from: DOMRect } | null>(null);
  // SQL card: closed → open (trượt lên) → closing (trượt xuống) → closed
  const [sql, setSql] = useState<"closed" | "open" | "closing">("closed");
  const sqlOpen = sql !== "closed";
  const closeSql = () => setSql((x) => (x === "open" ? "closing" : x));
  const [drag, setDrag] = useState<Drag | null>(null);
  const [armed, setArmed] = useState(false);
  const [overlap, setOverlap] = useState(0);

  const railRef = useRef<HTMLDivElement>(null);
  const tableRef = useRef<HTMLElement>(null);
  const railRefs = useRef(new Map<string, HTMLElement>());
  const deskRef = useRef<HTMLDivElement>(null);
  const flyFrom = useRef<DOMRect | null>(null);
  const swallowClick = useRef(false);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const t of TICKETS) c[t.lane] = (c[t.lane] ?? 0) + 1;
    return c;
  }, []);
  const hanging = TICKETS.filter((t) => t.lane === lane);
  const selected = TICKETS.find((t) => t.id === selectedId) ?? null;

  // Rèm thẻ: hàng đợi dài hơn bề ngang → các thẻ chồng lên nhau vừa đủ để nằm gọn trong 1 hàng.
  useLayoutEffect(() => {
    const el = railRef.current;
    if (!el) return;
    const n = hanging.length;
    const fit = () => {
      const avail = el.clientWidth - 56;
      setOverlap(n > 1 ? Math.max(0, Math.ceil(CARD_GAP - (avail - n * CARD_W) / (n - 1))) : 0);
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [hanging.length]);

  function pick(t: Ticket, from?: DOMRect) {
    flyFrom.current = from ?? railRefs.current.get(t.id)?.getBoundingClientRect() ?? null;
    setSelectedId(t.id);
    setSql("closed");
    setInspect(null);
  }

  // Thẻ bay xuống bàn (FLIP: đo vị trí cũ → vẽ ở vị trí mới → animate ngược về 0).
  useLayoutEffect(() => {
    const from = flyFrom.current;
    const el = deskRef.current;
    flyFrom.current = null;
    if (!from || !el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const to = el.getBoundingClientRect();
    const dx = from.left - to.left;
    const dy = from.top - to.top;
    const sc = from.width / to.width;
    el.animate(
      // "Phóng" như chia bài: lao thẳng, xoay nhanh, đập xuống bàn (hơi nảy).
      [
        { transform: `translate(${dx}px, ${dy}px) scale(${sc}) rotate(-14deg)`, transformOrigin: "top left" },
        { transform: "translate(0, 0) scale(1.06) rotate(2deg)", transformOrigin: "top left", offset: 0.72 },
        { transform: "translate(0, 0) scale(0.98) rotate(0deg)", transformOrigin: "top left", offset: 0.86 },
        { transform: "none", transformOrigin: "top left" },
      ],
      { duration: 360, easing: "cubic-bezier(.05,.75,.2,1)" },
    );
  }, [selectedId]);

  // ── Kéo thả thẻ treo vào Review Table ──
  function onDown(e: RPointerEvent<HTMLButtonElement>, t: Ticket) {
    if (e.button !== 0) return;
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.setPointerCapture(e.pointerId);
    // Thẻ đang treo bị giấu phần trên → lúc kéo, hiện cả thẻ với điểm cầm ở gần đáy.
    setDrag({ id: t.id, x: e.clientX, y: e.clientY, offX: e.clientX - r.left, offY: Math.min(e.clientY - r.top, 40) + (250 - 60), w: r.width, h: 250, moved: false });
  }
  function onMove(e: RPointerEvent<HTMLButtonElement>) {
    if (!drag) return;
    const moved = drag.moved || Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 6;
    setDrag({ ...drag, x: e.clientX, y: e.clientY, moved });
    if (moved) {
      const tr = tableRef.current?.getBoundingClientRect();
      setArmed(!!tr && e.clientX >= tr.left && e.clientX <= tr.right && e.clientY >= tr.top && e.clientY <= tr.bottom);
    }
  }
  function onUp(t: Ticket) {
    if (drag?.moved) {
      swallowClick.current = true;
      if (armed) pick(t, new DOMRect(drag.x - drag.offX, drag.y - drag.offY, drag.w, drag.h));
    }
    setDrag(null);
    setArmed(false);
  }
  useEffect(() => {
    if (!drag?.moved) return;
    document.body.style.cursor = "grabbing";
    return () => {
      document.body.style.cursor = "";
    };
  }, [drag?.moved]);

  const v = selected ? verdicts[selected.id] ?? {} : {};
  function judge(slot: Slot, verdict: Verdict) {
    if (!selected) return;
    setVerdicts((p) => {
      const cur = { ...(p[selected.id] ?? {}) };
      if (cur[slot.key] === verdict) delete cur[slot.key];
      else cur[slot.key] = verdict;
      return { ...p, [selected.id]: cur };
    });
  }
  const live = selected?.slots?.filter((x) => x.value !== null) ?? [];
  const allNo = live.length > 0 && live.every((x) => v[x.key] === "no");
  const inspected = inspect && selected?.slots?.find((x) => x.key === inspect.key);

  useEffect(() => {
    if (!inspect && !sqlOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setInspect(null);
        closeSql();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [inspect, sqlOpen]);

  const dragTicket = drag?.moved ? TICKETS.find((t) => t.id === drag.id) : null;

  return (
    <div className={s.root} data-theme={theme}>
      {/* ── Sidebar: thu gọn mặc định, hover mới mở ── */}
      <aside className={s.side}>
        <span className={s.logo}>◆</span>
        <nav className={s.nav}>
          {LANES.map((l) => (
            <button
              key={l.id}
              className={s.laneBtn}
              data-active={l.id === lane || undefined}
              title={l.label}
              onClick={() => {
                setLane(l.id);
                setSelectedId(null);
              }}
            >
              <span className={s.short}>{l.short}</span>
              <span className={s.long}>{l.label}</span>
              <span className={s.count}>{counts[l.id] ?? 0}</span>
            </button>
          ))}
        </nav>
      </aside>

      <main className={s.main}>
        {/* ── Thẻ treo (rèm) ── */}
        <div ref={railRef} className={s.rail} style={{ ["--ov" as string]: `${overlap}px` }} aria-label="Ticket đang chờ">
          <div className={s.rod} />
          {hanging.length === 0 && <p className={s.railEmpty}>No tickets in this lane.</p>}
          {hanging.map((t, i) => (
            <button
              key={t.id}
              ref={(el) => {
                if (el) railRefs.current.set(t.id, el);
                else railRefs.current.delete(t.id);
              }}
              className={s.hang}
              data-picked={t.id === selectedId || (drag?.moved && drag.id === t.id) || undefined}
              style={{ ["--tilt" as string]: `${((i % 3) - 1) * 1.2}deg` }}
              onPointerDown={(e) => onDown(e, t)}
              onPointerMove={onMove}
              onPointerUp={() => onUp(t)}
              onPointerCancel={() => {
                setDrag(null);
                setArmed(false);
              }}
              onClick={() => {
                if (swallowClick.current) {
                  swallowClick.current = false;
                  return;
                }
                pick(t);
              }}
            >
              <HangingFace t={t} />
            </button>
          ))}
        </div>

        {/* ── Breadcrumb + tab ── */}
        <header className={s.head}>
          <div className={s.crumb}>
            <span>Review Table</span>
            <ChevronRight size={14} />
            <span>{LANES.find((l) => l.id === lane)?.label}</span>
            {selected && (
              <>
                <ChevronRight size={14} />
                <b>#{selected.id.replace("seed-", "")}</b>
              </>
            )}
          </div>
          <div className={s.headRight}>
            <button
              className={s.iconBtn}
              aria-label="Đổi giao diện sáng / tối"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            </button>
          </div>
        </header>

        {/* ── Review Table ── */}
        <section ref={tableRef} className={s.table} data-armed={armed || undefined} data-dragging={!!drag?.moved || undefined}>
          {drag?.moved && <div className={s.dropHint}>{armed ? "Thả để đưa lên Review Table" : "Kéo vào đây để duyệt"}</div>}

          {!selected && (
            <div className={s.idle}>
              <div className={s.idleCard} />
              <p>Rút hoặc kéo một thẻ ở trên xuống đây để bắt đầu duyệt.</p>
            </div>
          )}

          {selected && (
            <div className={s.play} key={selected.id}>
              <div className={s.leftCol}>
                <div ref={deskRef} className={s.desk}>
                  <TicketCard t={selected} dead={allNo} />
                </div>
                <Progress lane={selected.lane} dead={allNo} />
              </div>

              <div className={s.zone}>
                {selected.slots && (
                  <SlotBoard
                    slots={selected.slots}
                    verdicts={v}
                    onInspect={(sl, from) => setInspect({ key: sl.key, from })}
                    onJudge={judge}
                  />
                )}
                {selected.results && <ResultBoard r={selected.results} />}
                {!selected.slots && !selected.results && <p className={s.noteBox}>{selected.note}</p>}
                {selected.slots && (
                  <button className={s.checkSql} onClick={() => setSql("open")}>
                    CHECK SQL ^
                  </button>
                )}
              </div>
            </div>
          )}
        </section>
      </main>

      {/* Soi 1 thẻ slot: tối cả màn, thẻ phóng ra giữa; bấm thẻ để lật xem SQL */}
      {inspected && inspect && (
        <InspectCard
          slot={inspected}
          from={inspect.from}
          verdict={v[inspected.key]}
          onJudge={(verdict) => judge(inspected, verdict)}
          onClose={() => setInspect(null)}
        />
      )}

      {/* CHECK SQL: thẻ to che màn hình */}
      {sqlOpen && selected && (
        <div className={s.veil} data-closing={sql === "closing" || undefined} onClick={closeSql}>
          <div
            className={s.bigCard}
            data-closing={sql === "closing" || undefined}
            onAnimationEnd={() => sql === "closing" && setSql("closed")} onClick={(e) => e.stopPropagation()} role="dialog" aria-label="SQL đầy đủ">
            <header className={s.paperTitle}>
              <span>SQL · #{selected.id.replace("seed-", "")}</span>
              <button className={s.closeBtn} onClick={closeSql} aria-label="Đóng">
                <X size={18} />
              </button>
            </header>
            <pre className={s.bigSql}>
              <SqlText sql={fullSql(selected)} />
            </pre>
          </div>
        </div>
      )}

      {/* Thẻ đang kéo: đi theo con trỏ, hiện cả mặt thẻ */}
      {dragTicket && drag && (
        <div className={s.ghost} style={{ left: drag.x - drag.offX, top: drag.y - drag.offY, width: drag.w, height: drag.h }} data-armed={armed || undefined}>
          <HangingFace t={dragTicket} />
        </div>
      )}
    </div>
  );
}

const LANE_TAG: Record<Lane, string> = {
  gate1: "GATE 1",
  gate2: "GATE 2",
  error: "LỖI",
  sent: "ĐÃ GỬI",
  refused: "TỪ CHỐI",
};

/** Mặt thẻ treo: thông tin quan trọng nằm ở ĐÁY (phần lộ ra khi treo / hover). */
function HangingFace({ t }: { t: Ticket }) {
  return (
    <span className={s.hangInner}>
      <span className={s.hangMeta}>
        {t.domain} · {t.manager} · {t.createdAt}
      </span>
      <span className={s.hangQ}>{t.question}</span>
      <span className={s.hangTitle} data-lane={t.lane}>
        <span>#{t.id.replace("seed-", "")}</span>
        {t.priority === "high" && <span className={s.hot}>▲ CAO</span>}
        <span>{LANE_TAG[t.lane]}</span>
      </span>
    </span>
  );
}

/** Thẻ đề (ticket) sau khi xuống bàn. Bấm để lật: mặt sau là lịch sử ticket. */
function TicketCard({ t, dead }: { t: Ticket; dead?: boolean }) {
  const [flip, setFlip] = useState(false);
  return (
    <button
      className={s.ticketFlip}
      data-flipped={flip || undefined}
      onClick={() => setFlip((f) => !f)}
      aria-label={flip ? "Lật về mặt trước" : "Lật xem lịch sử ticket"}
    >
      <article className={s.paper} data-dead={dead || undefined}>
        <header className={s.paperTitle}>
          <span>#{t.id.replace("seed-", "")}</span>
          <span>{LANE_TAG[t.lane]}</span>
        </header>
        <p className={s.paperQ}>“{t.question}”</p>
        <dl className={s.paperStats}>
          <div>
            <dt>Người hỏi</dt>
            <dd>{t.manager}</dd>
          </div>
          <div>
            <dt>Domain</dt>
            <dd>{t.domain}</dd>
          </div>
          <div>
            <dt>Lúc</dt>
            <dd>{t.createdAt}</dd>
          </div>
          <div>
            <dt>Ưu tiên</dt>
            <dd>{t.priority === "high" ? "▲ Cao" : "Thường"}</dd>
          </div>
        </dl>
      </article>
      <article className={`${s.paper} ${s.paperBack}`} data-dead={dead || undefined}>
        <header className={s.paperTitle}>
          <span>LỊCH SỬ</span>
          <span>#{t.id.replace("seed-", "")}</span>
        </header>
        <ol className={s.history}>
          {t.history.map((h, i) => (
            <li key={i}>
              <time>{h.at}</time>
              <span>
                <b>{h.who}</b> {h.what}
              </span>
            </li>
          ))}
        </ol>
      </article>
    </button>
  );
}

/** Tiến trình ticket dưới thẻ đề (kiểu metadata của 1 run MLflow). */
const STEPS = ["Hỏi", "Lập kế hoạch", "Gate 1", "Chạy SQL", "Gate 2", "Gửi Manager"];
const AT: Record<Lane, { i: number; state: "now" | "fail" | "done" }> = {
  gate1: { i: 2, state: "now" },
  gate2: { i: 4, state: "now" },
  error: { i: 3, state: "fail" },
  sent: { i: 5, state: "done" },
  refused: { i: 1, state: "fail" },
};
function Progress({ lane, dead }: { lane: Lane; dead?: boolean }) {
  const at = AT[lane];
  return (
    <ol className={s.progressList} data-dead={dead || undefined} aria-label="Tiến trình ticket">
      {STEPS.map((label, i) => {
        const st = i < at.i || (i === at.i && at.state === "done") ? "done" : i === at.i ? at.state : "todo";
        return (
          <li key={label} data-st={st}>
            <span className={s.dot} />
            {label}
            {st === "now" && <em>đang ở đây</em>}
            {st === "fail" && <em>dừng</em>}
          </li>
        );
      })}
    </ol>
  );
}

/** SQL tô màu nhẹ: từ khoá, chuỗi, tham số, comment. */
const SQL_TOKEN = /(--[^\n]*)|('[^']*')|(:[a-z_]+)|\b(SELECT|FROM|JOIN|ON|WHERE|AND|OR|GROUP BY|ORDER BY|HAVING|AS|SUM|COUNT|AVG|date_trunc)\b/g;
function SqlText({ sql }: { sql?: string }) {
  if (!sql) return null;
  const out: React.ReactNode[] = [];
  let last = 0;
  for (const m of sql.matchAll(SQL_TOKEN)) {
    out.push(sql.slice(last, m.index));
    const cls = m[1] ? s.tkComment : m[2] ? s.tkString : m[3] ? s.tkParam : s.tkKey;
    out.push(
      <span key={m.index} className={cls}>
        {m[0]}
      </span>,
    );
    last = (m.index ?? 0) + m[0].length;
  }
  out.push(sql.slice(last));
  return <Fragment>{out}</Fragment>;
}

function SlotBoard({
  slots,
  verdicts,
  onInspect,
  onJudge,
}: {
  slots: Slot[];
  verdicts: Record<string, Verdict>;
  onInspect: (sl: Slot, from: DOMRect) => void;
  onJudge: (sl: Slot, v: Verdict) => void;
}) {
  const missing = slots.filter((x) => x.value === null);
  const okCount = slots.filter((x) => verdicts[x.key] === "ok").length;
  const anyNo = slots.some((x) => verdicts[x.key] === "no");
  const canRun = missing.length === 0 && okCount === slots.length;
  const mode = canRun ? "go" : anyNo ? "back" : undefined;

  return (
    <>
      <div className={s.slots}>
        {slots.map((sl, i) => (
          <div key={sl.key} className={s.slotWrap} style={{ ["--i" as string]: i }}>
            {sl.value === null ? (
              <div className={s.empty}>
                <span className={s.emptyMark}>?</span>
                <b>{sl.label}</b>
                <small>{sl.hint}</small>
              </div>
            ) : (
              <button
                className={s.slot}
                data-verdict={verdicts[sl.key]}
                onClick={(e) => onInspect(sl, e.currentTarget.getBoundingClientRect())}
                aria-label={`Thẻ ${sl.label}: ${sl.value}. Bấm để soi thẻ`}
              >
                <SlotFace sl={sl} />
              </button>
            )}
            {sl.value === null ? (
              <button className={s.askBtn}>Hỏi lại Manager</button>
            ) : (
              <div className={s.judge}>
                <button aria-label="Đúng" data-on={verdicts[sl.key] === "ok" || undefined} onClick={() => onJudge(sl, "ok")}>
                  <Check size={15} />
                </button>
                <button aria-label="Sai" data-no data-on={verdicts[sl.key] === "no" || undefined} onClick={() => onJudge(sl, "no")}>
                  <X size={15} />
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      <footer className={s.bar} data-mode={mode}>
        <span className={s.progress}>
          {missing.length > 0 ? `Thiếu ${missing.length} thẻ: hỏi lại Manager trước` : `${okCount}/${slots.length} thẻ đã kiểm`}
        </span>
        <button className={s.back2} disabled={!anyNo && missing.length === 0}>
          <RotateCcw size={15} /> Trả lại Planner
        </button>
        <button className={s.run} disabled={!canRun}>
          {canRun ? <Check size={15} /> : <Lock size={15} />} Duyệt & chạy SQL
        </button>
      </footer>
    </>
  );
}

function SlotFace({ sl }: { sl: Slot }) {
  return (
    <span className={s.face}>
      <span className={s.slotTitle}>{sl.label}</span>
      <span className={s.slotValue}>{sl.value}</span>
      <span className={s.slotHint}>{sl.hint ?? " "}</span>
      <span className={s.slotFoot}>
        <span>{sl.source === "question" ? "Manager nói" : sl.source === "llm" ? "LLM tự suy" : "Mặc định"}</span>
        {sl.source === "llm" && (
          <span className={s.sigil} title="Giá trị do LLM tự suy, kiểm kỹ">
            !
          </span>
        )}
      </span>
    </span>
  );
}

/** Thẻ được soi: phóng từ chỗ cũ ra giữa màn (nền tối hẳn), bấm thẻ để lật xem SQL, ✓ / ✗ ngay tại đây. */
function InspectCard({
  slot,
  from,
  verdict,
  onJudge,
  onClose,
}: {
  slot: Slot;
  from: DOMRect;
  verdict?: Verdict;
  onJudge: (v: Verdict) => void;
  onClose: () => void;
}) {
  const [flip, setFlip] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const to = el.getBoundingClientRect();
    const dx = from.left + from.width / 2 - (to.left + to.width / 2);
    const dy = from.top + from.height / 2 - (to.top + to.height / 2);
    el.animate(
      [
        { transform: `translate(${dx}px, ${dy}px) scale(${from.width / to.width}) rotate(-8deg)` },
        { transform: "scale(1.05) rotate(1.5deg)", offset: 0.75 },
        { transform: "none" },
      ],
      { duration: 300, easing: "cubic-bezier(.05,.75,.2,1)" },
    );
  }, [from]);

  return (
    <div className={s.veil} onClick={onClose}>
      <div ref={ref} className={s.inspect} onClick={(e) => e.stopPropagation()}>
        <button
          className={s.slot}
          data-flipped={flip || undefined}
          data-verdict={verdict}
          onClick={() => setFlip((f) => !f)}
          aria-label={flip ? "Lật về mặt trước" : "Lật xem SQL"}
        >
          <SlotFace sl={slot} />
          <span className={s.back}>
            <span className={s.slotTitle}>SQL · {slot.label}</span>
            <code>
              <SqlText sql={slot.sql} />
            </code>
          </span>
        </button>
        <div className={s.judge}>
          <button aria-label="Đúng" data-on={verdict === "ok" || undefined} onClick={() => onJudge("ok")}>
            <Check size={18} />
          </button>
          <button aria-label="Sai" data-no data-on={verdict === "no" || undefined} onClick={() => onJudge("no")}>
            <X size={18} />
          </button>
        </div>
        <p className={s.inspectHint}>Bấm thẻ để lật · Esc hoặc bấm ra ngoài để đóng</p>
      </div>
    </div>
  );
}

function ResultBoard({ r }: { r: NonNullable<Ticket["results"]> }) {
  const gap = (r.reported - r.reconciled) / r.reported; // 0..1
  const tilt = Math.min(18, gap * 40);
  return (
    <>
      <div className={s.tags}>
        {r.tags.map((t, i) => (
          <div key={t.label} className={s.tagCard} style={{ ["--i" as string]: i }}>
            <span className={s.tagValue}>{t.value}</span>
            <span className={s.tagLabel}>{t.label}</span>
            {t.note && <small>{t.note}</small>}
          </div>
        ))}
      </div>
      <div className={s.scale} style={{ ["--tilt" as string]: `${tilt}deg` }} aria-label="Cân đối soát">
        <div className={s.beam}>
          <div className={s.pan}>
            <b>{r.reported.toLocaleString("vi-VN")}</b>
            <small>Nền tảng báo</small>
          </div>
          <div className={s.pan}>
            <b>{r.reconciled.toLocaleString("vi-VN")}</b>
            <small>Đơn thật</small>
          </div>
        </div>
        <div className={s.post} />
      </div>
      <p className={s.verdict}>{r.verdict}</p>
      <footer className={s.bar}>
        <span className={s.progress}>Gate 2 · kiểm số trước khi gửi Manager</span>
        <button className={s.back2}>
          <RotateCcw size={15} /> Chạy lại
        </button>
        <button className={s.run}>
          <Check size={15} /> Gửi báo cáo
        </button>
      </footer>
    </>
  );
}
