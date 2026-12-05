"use client";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Check, CheckCircle2, ChevronDown, ChevronsUp, ClipboardList, Clock, Database, FileText, List, Lock, RefreshCw, Search, TableProperties, X } from "lucide-react";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useForbidden } from "@/lib/forbidden";
import { TONE_CLASS, ticketBadge, type Tone } from "@/lib/copy";
import { normalizeVi } from "@/lib/format";
import { reachedAnalyst, screenFor, sortSidebar } from "@/lib/ticket-selectors";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui";
import { ALL_PART, DASHBOARD_PART, HEADING, ListTitle, TicketBlockBody, TicketParts, blockClass, useTicketTip, type TicketPart } from "@/components/shell/SidebarTicket";

/** "pending" = không chọn chip nào: mọi ticket đang chờ Analyst (Gate 1 + Gate 2 + Lỗi). "sent" / "all" = chọn ở menu. */
type QueueTab = "pending" | "gate1" | "gate2" | "failed" | "sent" | "all";
const TAB_STATUSES: Record<Exclude<QueueTab, "all">, TicketStatus[]> = {
  pending: ["awaiting_plan_approval", "awaiting_report_review", "failed"],
  gate1: ["awaiting_plan_approval"],
  gate2: ["awaiting_report_review"],
  failed: ["failed"],
  sent: ["published"],
};
/** Chip chưa chọn dùng màu nhãn (TONE_CLASS) + viền nhạt; `on` = đang chọn: nền đặc cùng màu. */
const CHIPS: { id: QueueTab; label: string; tone: Tone; on: string }[] = [
  { id: "gate1", label: "Gate 1", tone: "gate1", on: "border-transparent bg-st-gate1 text-sidebar" },
  { id: "gate2", label: "Gate 2", tone: "gate2", on: "border-transparent bg-st-gate2 text-sidebar" },
  { id: "failed", label: "Lỗi", tone: "failed", on: "border-transparent bg-st-failed text-sidebar" },
];
const TAB_IDS: QueueTab[] = ["pending", "gate1", "gate2", "failed", "sent", "all"];
const LS = "queue_tab";

/** Nhãn trạng thái ngắn ở dòng phụ của ticket. */
const ROW_LABEL: Record<Exclude<TicketStatus, "needs_clarification" | "unsupported">, string> = {
  awaiting_plan_approval: "Gate 1",
  awaiting_report_review: "Gate 2",
  failed: "Lỗi",
  published: "Đã gửi",
  rejected: "Từ chối",
};

const inTab = (v: TicketView, tab: QueueTab) => tab === "all" || TAB_STATUSES[tab].includes(v.ticket.status);

/** Hàng đợi Analyst trong sidebar: tìm kiếm + làm mới · tiêu đề đếm · chip lọc · khối ticket. Mọi phần thẳng lề 16px hai bên. */
export function QueuePanel() {
  const q = useTickets();
  const { user } = useDemoUser();
  const forbidden = useForbidden(user?.id);
  const path = usePathname();
  const activeId = path.split("/")[2];
  const [tab, setTab] = useState<QueueTab>("pending");
  const [search, setSearch] = useState("");

  useEffect(() => {
    try {
      const v = localStorage.getItem(LS) as QueueTab | null;
      if (v && TAB_IDS.includes(v)) setTab(v);
    } catch {}
  }, []);
  const pick = (t: QueueTab) => {
    setTab(t);
    try {
      localStorage.setItem(LS, t);
    } catch {}
  };

  const all = (q.data ?? []).filter(reachedAnalyst);
  const term = normalizeVi(search.trim());
  // Tìm theo câu hỏi + mã người gửi (bỏ dấu, không phân biệt hoa thường), phía client.
  const matches = (v: TicketView) => !term || normalizeVi(`${v.ticket.question} ${v.ticket.created_by}`).includes(term);
  const items = sortSidebar(all.filter((v) => inTab(v, tab) && matches(v)));
  // Mục đang chọn không có ticket khớp → mục khác trong menu có ticket khớp (nếu có).
  const elsewhere = term && items.length === 0 ? SCOPES.find((o) => o.id !== tab && all.some((v) => inTab(v, o.id) && matches(v))) : undefined;
  const scope: Scope = tab === "sent" || tab === "all" ? tab : "pending";
  const count = (t: QueueTab) => all.filter((v) => inTab(v, t)).length;
  const { tipProps, onScroll, tip } = useTicketTip(items, "analyst");

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="px-4">
        {/* Tìm kiếm, nút làm mới nằm trong ô */}
        <div className="flex h-9 items-center rounded-full border border-sidebar-line bg-sidebar-card pr-[3px] text-sidebar-muted hover:border-sidebar-line-strong focus-within:ring-1 focus-within:ring-sidebar-accent">
          <label className="flex h-full min-w-0 flex-1 items-center gap-2 pl-[11px]">
            <Search className="size-3.5 shrink-0" aria-hidden />
            <span className="sr-only">Tìm ticket hoặc người gửi</span>
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setSearch("")}
              placeholder="Tìm ticket…"
              title="Tìm ticket hoặc người gửi"
              className="min-w-0 flex-1 bg-transparent text-[13px] text-sidebar-fg outline-none placeholder:text-sidebar-muted [&::-webkit-search-cancel-button]:hidden"
            />
          </label>
          {search && (
            <button type="button" aria-label="Xoá tìm kiếm" onClick={() => setSearch("")} className={ICON_BTN}>
              <X className="size-3.5" aria-hidden />
            </button>
          )}
          <button
            type="button"
            aria-label="Làm mới hàng đợi"
            title="Làm mới (tự làm mới mỗi 10 giây)"
            onClick={() => q.refetch()}
            disabled={q.isFetching}
            className={ICON_BTN}
          >
            <RefreshCw className={cn("size-3.5", q.isFetching && !q.isLoading && "animate-spin")} aria-hidden />
          </button>
        </div>

        {/* Tiêu đề danh sách = nút mở menu chọn danh sách */}
        <ScopeMenu
          value={scope}
          counts={q.data ? { pending: count("pending"), sent: count("sent"), all: count("all") } : { pending: "–", sent: "–", all: "–" }}
          onPick={pick}
        />
        <p className="sr-only" aria-live="polite">
          {q.data && `Đang hiện ${items.length} ticket`}
        </p>

        {/* Chip lọc: bấm để lọc, bấm lại để bỏ lọc; không áp dụng cho "Đã duyệt & gửi" */}
        {scope !== "sent" && (
          <div role="group" aria-label="Lọc hàng đợi" className="sidebar-tones mt-1 flex flex-wrap gap-1">
            {CHIPS.map((c) => {
              const on = tab === c.id;
              return (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => pick(on ? "pending" : c.id)}
                  className={cn(
                    // Cao 20px; after: nới vùng bấm thành 24px.
                    "relative h-5 rounded-full border px-[7px] text-xs leading-none after:absolute after:inset-x-0 after:-inset-y-[3px] font-medium whitespace-nowrap tabular-nums transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-sidebar-accent",
                    on ? c.on : cn("border-current/30 hover:border-current", TONE_CLASS[c.tone]),
                  )}
                >
                  {c.label} · {q.data ? count(c.id) : "–"}
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div onScroll={onScroll} className="scrollbar-sidebar mt-2 min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]">
        {/* Phải 10px + rãnh thanh cuộn 6px (luôn chừa sẵn) = 16px, thẳng mép ô tìm kiếm */}
        <div className="pr-2.5 pb-5 pl-4">
          {q.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-14 w-full bg-sidebar-line!" />
              ))}
            </div>
          ) : q.isError ? (
            <p className="py-3 text-xs text-sidebar-muted">
              Không tải được hàng đợi.{" "}
              <button type="button" onClick={() => q.refetch()} className="text-sidebar-accent underline">
                Thử lại
              </button>
            </p>
          ) : items.length === 0 ? (
            elsewhere ? (
              <p className="py-3 text-xs text-sidebar-muted">Không có ticket nào khớp ở mục này. Chọn “{elsewhere.label}” ở tiêu đề phía trên để xem.</p>
            ) : term ? (
              <div className="py-6 text-center">
                <p className="text-xs text-sidebar-muted">Không tìm thấy ticket</p>
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="mt-2 rounded-[var(--radius-sm)] border border-sidebar-line-strong px-2.5 py-1 text-xs text-sidebar-fg hover:bg-sidebar-card focus-visible:outline-2 focus-visible:outline-sidebar-accent"
                >
                  Xoá tìm kiếm
                </button>
              </div>
            ) : (
              <p className="py-3 text-xs text-sidebar-muted">Không có ticket</p>
            )
          ) : (
            <ul className="space-y-2">
              {items.map((v) => (
                <QueueRow
                  key={v.ticket.ticket_id}
                  view={v}
                  active={v.ticket.ticket_id === activeId}
                  locked={forbidden.includes(v.ticket.ticket_id)}
                  tipProps={tipProps(v.ticket.ticket_id)}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
      {tip}
    </div>
  );
}

/** Nút icon trong ô tìm kiếm. */
const ICON_BTN =
  "inline-flex size-7 shrink-0 items-center justify-center rounded-full hover:bg-sidebar hover:text-sidebar-fg focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent disabled:opacity-60";

const SCOPES = [
  { id: "pending", label: "Ticket đang chờ", icon: Clock },
  { id: "sent", label: "Đã duyệt & gửi", icon: CheckCircle2 },
  { id: "all", label: "Tất cả ticket", icon: List },
] as const;
type Scope = (typeof SCOPES)[number]["id"];

/**
 * Tiêu đề danh sách kiêm menu chọn danh sách. Mở → focus mục đang chọn; ↑ ↓ Home End để chuyển, Enter chọn,
 * Esc / bấm ra ngoài để đóng.
 */
function ScopeMenu({ value, counts, onPick }: { value: Scope; counts: Record<Scope, ReactNode>; onPick(s: Scope): void }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = () => [...(root.current?.querySelectorAll<HTMLElement>("[role=menuitemradio]") ?? [])];

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLElement>("[aria-checked=true]")?.focus();
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const close = () => {
    trigger.current?.focus();
    setOpen(false);
  };
  const onMenuKey = (e: KeyboardEvent) => {
    if (e.key === "Tab") return close(); // focus về nút rồi Tab đi tiếp như thường
    const xs = items();
    const at = xs.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: (at + 1) % xs.length, ArrowUp: (at - 1 + xs.length) % xs.length, Home: 0, End: xs.length - 1 }[e.key];
    if (e.key !== "Escape" && to === undefined) return;
    e.preventDefault();
    if (to === undefined) close();
    else xs[to]?.focus();
  };

  const title = (o: (typeof SCOPES)[number]) => (
    <ListTitle icon={<o.icon className="size-3.5 shrink-0 text-sidebar-accent" aria-hidden />} label={o.label} count={counts[o.id]} />
  );

  return (
    <div ref={root} className="relative mt-3">
      <button
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
          e.preventDefault();
          setOpen(true);
        }}
        className={cn(
          HEADING,
          "w-fit! max-w-full rounded-[var(--radius-sm)] text-sidebar-muted hover:text-sidebar-fg focus-visible:outline-2 focus-visible:outline-sidebar-accent aria-expanded:text-sidebar-fg",
        )}
      >
        {title(SCOPES.find((o) => o.id === value)!)}
        <ChevronDown className={cn("size-4 shrink-0 transition-transform motion-reduce:transition-none", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div
          id={id}
          role="menu"
          aria-label="Chọn danh sách ticket"
          onKeyDown={onMenuKey}
          className="absolute inset-x-0 top-full z-30 space-y-0.5 rounded-[var(--radius-md)] border border-sidebar-line-strong bg-sidebar-card p-1 shadow-xl"
        >
          {SCOPES.map((o) => (
            <button
              key={o.id}
              type="button"
              role="menuitemradio"
              aria-checked={value === o.id}
              tabIndex={-1}
              onClick={() => {
                onPick(o.id);
                close();
              }}
              className="flex h-8 w-full items-center gap-2 rounded-[var(--radius-sm)] px-2 text-left hover:bg-sidebar focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent aria-checked:bg-sidebar-hover"
            >
              {title(o)}
              {value === o.id && <Check className="ml-auto size-3.5 shrink-0 text-sidebar-accent" aria-hidden />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function QueueRow({
  view,
  active,
  locked,
  tipProps,
}: {
  view: TicketView;
  active: boolean;
  locked: boolean;
  tipProps: ReturnType<ReturnType<typeof useTicketTip>["tipProps"]>;
}) {
  const t = view.ticket;
  const screen = screenFor("analyst", view);
  return (
    <li>
      <Link
        href={`/queue/${t.ticket_id}`}
        aria-current={active ? "page" : undefined}
        {...tipProps}
        className={cn("block py-[7px]", blockClass(active))}
      >
        <TicketBlockBody
          ticket={t}
          label={ROW_LABEL[t.status as keyof typeof ROW_LABEL]}
          tone={ticketBadge(t.status, "analyst").tone}
          icons={
            <>
              {t.priority === "high" && (
                <span title="Ưu tiên cao" className="shrink-0 self-center text-danger">
                  <ChevronsUp className="size-3.5" aria-hidden />
                  <span className="sr-only">Ưu tiên cao</span>
                </span>
              )}
              {locked && (
                <span title="Bạn chưa được cấp đủ domain cho ticket này" className="shrink-0 self-center">
                  <Lock className="size-3" aria-label="Không có quyền" />
                </span>
              )}
            </>
          }
        />
      </Link>
      {/* key: sang Gate khác thì về phần đầu tiên ("Kế hoạch" / "Báo cáo"). */}
      {active && !locked && (screen === "A1" || screen === "A2") && <TicketParts key={screen} ticketId={t.ticket_id} parts={PARTS[screen]} initial={PARTS[screen][0].id} />}
    </li>
  );
}

/** A1 = Gate 1 và ticket lỗi, A2 = Gate 2. */
const PARTS: Record<"A1" | "A2", TicketPart[]> = {
  A1: [{ id: "plan", label: "Kế hoạch", icon: ClipboardList }, { id: "queries", label: "Truy vấn", icon: Database }, ALL_PART],
  A2: [{ id: "report", label: "Báo cáo", icon: FileText }, { id: "evidence", label: "Đối chiếu", icon: TableProperties }, DASHBOARD_PART, ALL_PART],
};
