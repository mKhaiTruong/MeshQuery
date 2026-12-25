"use client";
/**
 * UI Analyst (route /analyst): cách chơi của /board (Inscryption), dữ liệu + luật duyệt thật. Bỏ đồng hồ để khác Manager nhưng cùng
 * tinh thần: simple, aesthetic, hình chỉ như hình xăm nhỏ (Khuê 2026-12-24). 2 theme: tối = đá đen + 1 mạch vàng, sáng = mặt đầm
 * (scene.tsx), nút đổi ở đáy cột trái.
 * Trái = các hàng chờ, tự thu gọn. Trên = ticket treo như rèm (rail.tsx). Giữa = bàn: kéo thả hoặc bấm 1 ticket thì thẻ phóng
 * xuống, rồi chia thẻ kế hoạch (Gate 1, plan.tsx) hoặc các card báo cáo (Gate 2, report.tsx).
 */
import { useCallback, useRef, useState } from "react";
import { LogOut } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { usePlan, useTicket, useTickets } from "@/hooks/tickets";
import { USE_MOCK } from "@/lib/api";
import { AUTO_LOGIN } from "@/lib/auth-token";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { planCards } from "@/lib/plan-cards";
import { sortSidebar } from "@/lib/ticket-selectors";
import { useInvert } from "@/components/orbit/shell";
import { useDecide } from "./decide";
import { Finished } from "./finished";
import { PlanTable, type Marks } from "./plan";
import { Rail } from "./rail";
import { ReportTable } from "./report";
import { Scene } from "./scene";
import { Swept } from "./slot";
import { Progress, TicketCard } from "./ticket-card";
import s from "./desk.module.css";
import motifs from "./motifs.module.css";

/** Hàng chờ. "Stuck" (chạy lỗi) chỉ hiện khi có ticket. */
const LANES = ["gate1", "gate2", "stuck", "done"] as const;
type Lane = (typeof LANES)[number];
const LANE: Record<Lane, { label: string; short: string; empty: string }> = {
  gate1: { label: "Gate 1", short: "G1", empty: "No plans to check." },
  gate2: { label: "Gate 2", short: "G2", empty: "No reports to check." },
  stuck: { label: "Stuck", short: "!", empty: "Nothing is stuck." },
  done: { label: "Done", short: "✓", empty: "Nothing finished yet." },
};
/** Ticket còn chờ Manager trả lời hoặc ngoài phạm vi không thuộc việc của Analyst → không có hàng. */
const LANE_OF: Partial<Record<TicketStatus, Lane>> = {
  awaiting_plan_approval: "gate1",
  awaiting_report_review: "gate2",
  failed: "stuck",
  published: "done",
  rejected: "done",
};
const NO_MARKS: Marks = { verdicts: {}, read: [] };

/** Ticket đang trên bàn + chỗ nó bay xuống từ đó (null = từ mép trên). */
type Picked = { id: string; from: DOMRect | null };
/** Đang kéo 1 ticket: chưa tới bàn / đã ở trên bàn. */
export type Aim = "drag" | "armed" | null;

export function AnalystDesk() {
  const { data, isLoading } = useTickets();
  const [lane, setLane] = useState<Lane>("gate1");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [aim, setAim] = useState<Aim>(null);
  /** ✓ / ✗ từng thẻ, nhớ theo ticket + bản kế hoạch: đổi ticket rồi quay lại vẫn còn, kế hoạch mới thì chấm lại từ đầu. */
  const [marks, setMarks] = useState<Record<string, Marks>>({});
  const table = useRef<HTMLDivElement>(null);
  const [light, flipTheme] = useInvert("mq.analyst.light");
  const { switchUser } = useDemoUser();

  const all = data ?? [];
  const inLane = (l: Lane) => all.filter((v) => LANE_OF[v.ticket.status] === l);
  const hanging = lane === "done" ? inLane(lane).sort((a, b) => b.ticket.updated_at.localeCompare(a.ticket.updated_at)) : sortSidebar(inLane(lane));
  const onTable = all.find((v) => v.ticket.ticket_id === picked?.id);
  const next = [...sortSidebar(inLane("gate1")), ...sortSidebar(inLane("gate2"))].find((v) => v.ticket.ticket_id !== picked?.id);
  /** Quyết định xong: hàng chờ đi theo ticket, ticket ở lại trên bàn. */
  const follow = useCallback((v: TicketView) => setLane(LANE_OF[v.ticket.status] ?? "done"), []);

  return (
    <main className={`${s.root} ${motifs.motifs}`} data-light={light || undefined}>
      <aside className={s.side}>
        <span className={s.logo} aria-hidden />
        <nav className={s.nav} aria-label="Queues">
          {LANES.filter((l) => l !== "stuck" || lane === l || inLane(l).length > 0).map((l) => (
            <button
              key={l}
              type="button"
              className={s.lane}
              aria-current={lane === l ? "page" : undefined}
              aria-label={`${LANE[l].label} · ${inLane(l).length}`}
              onClick={() => {
                setLane(l);
                setPicked(null);
              }}
            >
              <span className={s.short}>{LANE[l].short}</span>
              <span className={s.long}>{LANE[l].label}</span>
              <span className={s.count}>{inLane(l).length}</span>
            </button>
          ))}
        </nav>
        <div className={`${s.nav} ${s.foot}`}>
          <button type="button" className={`${s.lane} ${s.theme}`} aria-label={light ? "Dark theme" : "Light theme"} onClick={flipTheme}>
            <span className={s.long}>{light ? "Dark" : "Light"}</span>
          </button>
          {!USE_MOCK && !AUTO_LOGIN && (
            <button type="button" className={s.lane} aria-label="Log out" onClick={() => switchUser(null)}>
              <span className={s.short}>
                <LogOut size={17} aria-hidden />
              </span>
              <span className={s.long}>Log out</span>
            </button>
          )}
        </div>
      </aside>

      <section className={s.room} aria-label="Review table">
        <Scene light={light} />
        <Rail key={lane} label={LANE[lane].label} views={hanging} picked={picked?.id} table={table} onAim={setAim} onPick={(id, from) => setPicked({ id, from })} />
        <div ref={table} className={s.table} data-aim={aim ?? undefined}>
          {aim && <p className={s.drop}>{aim === "armed" ? "Let go to put it on the table" : "Drag it onto the table"}</p>}
          {picked && onTable ? (
            <OnTable
              key={picked.id}
              listed={onTable}
              from={picked.from}
              marks={marks}
              onMark={(key, m) => setMarks((old) => ({ ...old, [key]: m }))}
              onDecided={follow}
              onNext={next && (() => (setLane(LANE_OF[next.ticket.status]!), setPicked({ id: next.ticket.ticket_id, from: null })))}
            />
          ) : (
            <div className={s.idle}>
              <span className={s.spot} aria-hidden />
              <p>{isLoading ? "…" : hanging.length ? "Pull a ticket down to start." : LANE[lane].empty}</p>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

/** 1 ticket trên bàn: trái = thẻ ticket + tiến trình, phải = phần việc theo trạng thái. */
function OnTable({
  listed,
  from,
  marks,
  onMark,
  onDecided,
  onNext,
}: {
  listed: TicketView;
  from: DOMRect | null;
  marks: Record<string, Marks>;
  onMark: (key: string, m: Marks) => void;
  onDecided: (v: TicketView) => void;
  onNext?: () => void;
}) {
  const id = listed.ticket.ticket_id;
  const v = useTicket(id).data ?? listed; // bản trong danh sách đủ để thẻ bay xuống ngay, không chờ tải
  const { status } = v.ticket;
  const [doneAtStart] = useState(status === "published");
  const [ran, setRan] = useState<DOMRect[]>([]); // chỗ các thẻ nằm lúc bấm chạy
  const planning = status === "awaiting_plan_approval" || status === "failed";
  const planQ = usePlan(id, planning);
  const plan = planning ? planQ.data : undefined;
  const decide = useDecide(id, onDecided);

  const key = `${id}:${plan?.revision ?? 0}`;
  const mine = marks[key] ?? NO_MARKS;
  const dead = status === "rejected" || (!!plan && planCards(plan).every((c) => mine.verdicts[c.key] === "no"));

  return (
    <div className={s.play}>
      <div className={s.left}>
        <TicketCard view={v} revision={plan?.revision} from={from} dead={dead} sealed={status === "published"} />
        <Progress status={status} sending={decide.busy === "approve"} dead={dead} />
      </div>
      <div className={s.zone}>
        {planning ? (
          plan ? (
            <PlanTable key={plan.revision} view={v} plan={plan} marks={mine} onMark={(m) => onMark(key, m)} onRun={setRan} decide={decide} />
          ) : (
            <p className={s.note}>{planQ.isError ? (planQ.error instanceof Error && planQ.error.message) || "The plan didn’t load." : "…"}</p>
          )
        ) : status === "awaiting_report_review" ? (
          v.draft_report ? (
            <>
              {/* Khoá theo lời, không theo revision: bỏ 1 nhận định cũng lên revision mới mà lời đang sửa phải còn. */}
              <ReportTable key={`${v.draft_report.report_id}-${v.draft_report.summary_text}`} view={v} draft={v.draft_report} decide={decide} />
              <Swept rects={ran} />
            </>
          ) : (
            <p className={s.note}>You don’t have access to every source in this report.</p>
          )
        ) : (
          <Finished view={v} deal={doneAtStart} onNext={onNext} />
        )}
      </div>
    </div>
  );
}
