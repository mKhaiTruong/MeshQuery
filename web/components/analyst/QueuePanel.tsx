"use client";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Check, ChevronDown, ChevronsUp, ListFilter, Lock, RefreshCw, Search, X } from "lucide-react";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useForbidden } from "@/lib/forbidden";
import { normalizeVi } from "@/lib/format";
import { reachedAnalyst } from "@/lib/ticket-selectors";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui";
import { TicketBlockBody, blockClass, useTicketTip } from "@/components/shell/SidebarTicket";
import { RailGroups } from "@/components/shell/RailGroup";
import { RailTooltip } from "@/components/shell/RailTooltip";
import { QueueSearch } from "./QueueSearch";
import { STATUS_COLORS, STATUS_DOT } from "@/lib/status-colors";
import type { Tone } from "@/lib/copy";

/** Nhóm trạng thái của hàng đợi (theo `ticket.status`): chấm màu ở menu / nút lọc / icon nhóm lúc thu gọn, chip trên dòng phụ của ticket. */
type Group = "gate1" | "gate2" | "failed" | "sent" | "rejected";
type Filter = "all" | Group;
/**
 * Nhóm trạng thái của hàng đợi, theo thứ tự hiện. Màu chung với sidebar Manager (lib/status-colors.ts):
 * `dot`: chấm nhóm (menu lọc, nút lọc, icon nhóm lúc thu gọn) · `chip`: chip nhỏ trên dòng ticket.
 */
const GROUP_DEFS: { id: Group; label: string; status: TicketStatus; tone: Tone }[] = [
  { id: "gate1", label: "Gate 1", status: "awaiting_plan_approval", tone: "gate1" },
  { id: "gate2", label: "Gate 2", status: "awaiting_report_review", tone: "gate2" },
  { id: "failed", label: "Lỗi", status: "failed", tone: "failed" },
  { id: "sent", label: "Đã gửi", status: "published", tone: "published" },
  { id: "rejected", label: "Từ chối", status: "rejected", tone: "closed" },
];
const GROUPS = GROUP_DEFS.map((g) => ({
  ...g,
  dot: STATUS_DOT[g.tone],
  chip: STATUS_COLORS[g.tone].pill,
}));
const FILTER_IDS: Filter[] = ["all", ...GROUPS.map((g) => g.id)];
const LS = "queue_filter";

const groupOf = (v: TicketView) => GROUPS.find((g) => g.status === v.ticket.status);
const inFilter = (v: TicketView, f: Filter) => f === "all" || groupOf(v)?.id === f;
/** Trong nhóm: mới nhất lên đầu (updated_at, thiếu thì created_at; bằng nhau → id giảm dần). */
const time = (v: TicketView) => Date.parse(v.ticket.updated_at || v.ticket.created_at) || 0;
const newestFirst = (xs: TicketView[]) => [...xs].sort((a, b) => time(b) - time(a) || b.ticket.ticket_id.localeCompare(a.ticket.ticket_id));
/** Chia nhóm theo GROUPS (thứ tự cố định); trạng thái ngoài các nhóm → nhóm "Khác" cuối cùng. */
function groupItems(xs: TicketView[]) {
  const out = GROUPS.map((g) => ({ id: g.id as string, label: g.label, dot: g.dot, items: newestFirst(xs.filter((v) => groupOf(v)?.id === g.id)) }));
  out.push({ id: "other", label: "Khác", dot: STATUS_DOT.closed, items: newestFirst(xs.filter((v) => !groupOf(v))) });
  return out.filter((g) => g.items.length > 0);
}
/** Vòng focus vẽ vào trong (phần tử nằm trong vùng cuộn). */
const FOCUS_IN = "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent";

/** Đích đặc biệt của `onOpen` / `scrollTo` (khác id nhóm): bấm icon kính lúp / icon lọc ở cột thu gọn. */
const RAIL_SEARCH = "__search";
const RAIL_FILTER = "__filter";
const RAIL_TOOL = "relative flex size-10 items-center justify-center rounded-lg text-sidebar-muted transition-[background-color,transform] duration-200 ease-out-soft hover:bg-sidebar-hover hover:text-sidebar-fg active:scale-95 outline-none";

/**
 * Sidebar Analyst thu gọn, theo thứ tự bản mở rộng: kính lúp (ô tìm) · lọc (menu "Tất cả ticket", có chấm khi đang lọc) ·
 * vạch ngăn · mỗi nhóm có ticket 1 ô icon (chấm màu, tooltip "Tên · số").
 * Bấm → `onOpen(đích)`: mở rộng rồi focus ô tìm / mở menu lọc / cuộn tới nhóm.
 */
export function QueueRail({ onOpen, onExpand }: { onOpen(group: string): void; onExpand(): void }) {
  const q = useTickets();
  const path = usePathname();
  const activeId = path.split("/")[2];
  const groups = groupItems((q.data ?? []).filter(reachedAnalyst));
  // Bộ lọc đang lưu (cùng key với bản mở rộng) → chấm trên icon lọc.
  const [filter, setFilter] = useState<Filter>("all");
  useEffect(() => {
    try {
      const v = localStorage.getItem(LS) as Filter | null;
      if (v && FILTER_IDS.includes(v)) setFilter(v);
    } catch {}
  }, []);
  const filterDot = filter !== "all" ? GROUPS.find((g) => g.id === filter)?.dot : undefined;
  const filterLabel = filter === "all" ? "Lọc ticket" : `Lọc ticket · đang lọc ${GROUPS.find((g) => g.id === filter)?.label ?? filter}`;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Bấm vùng trống quanh 2 icon → mở rộng (như vùng trống của cột). */}
      <ul className="flex shrink-0 cursor-pointer flex-col items-center gap-1 px-3 pt-5 pb-5" onClick={(e) => e.target === e.currentTarget && onExpand()}>
        <li>
          <RailTooltip enabled label="Tìm ticket">
            <button type="button" aria-label="Tìm ticket" onClick={() => onOpen(RAIL_SEARCH)} className={cn(RAIL_TOOL, FOCUS_IN)}>
              <Search className="size-4" aria-hidden />
            </button>
          </RailTooltip>
        </li>
        <li>
          <RailTooltip enabled label={filterLabel}>
            <button type="button" aria-label={filterLabel} onClick={() => onOpen(RAIL_FILTER)} className={cn(RAIL_TOOL, FOCUS_IN)}>
              <ListFilter className="size-4" aria-hidden />
              {filterDot && <span className={cn("absolute top-2 right-2 size-1.5 rounded-full ring-2 ring-sidebar", filterDot)} aria-hidden />}
            </button>
          </RailTooltip>
        </li>
      </ul>
      {/* Vạch ngăn với các icon nhóm (cùng kiểu vạch giữa các nhóm). */}
      {groups.length > 0 && <span className="mx-auto h-px w-4 shrink-0 bg-sidebar-line" aria-hidden />}
      <RailGroups
        onExpand={onExpand}
        groups={groups.map((g) => ({
          key: g.id,
          label: g.label,
          count: g.items.length,
          dot: g.dot,
          current: g.items.some((v) => v.ticket.ticket_id === activeId),
          onClick: () => onOpen(g.id),
        }))}
      />
    </div>
  );
}

/** Hàng đợi Analyst trong sidebar: tìm kiếm + làm mới · tiêu đề kiêm menu lọc · ticket theo nhóm. Mọi phần thẳng lề 16px hai bên. */
export function QueuePanel({ scrollTo, onScrolled }: { scrollTo?: string | null; onScrolled?(): void } = {}) {
  const q = useTickets();
  const { user } = useDemoUser();
  const forbidden = useForbidden(user?.id);
  const path = usePathname();
  const activeId = path.split("/")[2];
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  // Mở từ icon nhóm ở cột thu gọn: bỏ qua bộ lọc đã lưu nếu nó che mất nhóm đích.
  const initialTarget = useRef(scrollTo);
  const searchInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try {
      const v = localStorage.getItem(LS) as Filter | null;
      const target = initialTarget.current;
      // Icon kính lúp / lọc không đổi bộ lọc; icon nhóm → bỏ lọc nếu che nhóm đích.
      if (target && target !== RAIL_SEARCH && target !== RAIL_FILTER && v !== target) localStorage.setItem(LS, "all");
      else if (v && FILTER_IDS.includes(v)) setFilter(v);
    } catch {}
  }, []);
  const pick = (f: Filter) => {
    setFilter(f);
    try {
      localStorage.setItem(LS, f);
    } catch {}
  };

  const all = (q.data ?? []).filter(reachedAnalyst);
  const term = normalizeVi(search.trim());
  // Tìm theo câu hỏi + mã người gửi (bỏ dấu, không phân biệt hoa thường), phía client.
  const matches = (v: TicketView) => !term || normalizeVi(`${v.ticket.question} ${v.ticket.created_by}`).includes(term);
  // Chia nhóm theo trạng thái như "Gần đây" của Manager; lọc thì chỉ còn nhóm tương ứng.
  const grouped = groupItems(all.filter((v) => inFilter(v, filter) && matches(v)));
  const items = grouped.flatMap((g) => g.items);
  const listId = useId();
  // Vừa bấm icon nhóm ở cột thu gọn → cuộn tới nhóm + nháy nhẹ tiêu đề (danh sách đã có dữ liệu).
  const [flash, setFlash] = useState<string | null>(null);
  useEffect(() => {
    // Icon kính lúp: focus ô tìm. Icon lọc: menu đã mở sẵn khi mount (defaultOpen của FilterMenu).
    if (scrollTo === RAIL_SEARCH || scrollTo === RAIL_FILTER) {
      if (scrollTo === RAIL_SEARCH) searchInput.current?.focus();
      onScrolled?.();
      return;
    }
    if (!scrollTo || !q.data) return;
    const head = document.getElementById(`${listId}-${scrollTo}`);
    // Nhóm đích bị lọc / tìm kiếm che → bỏ lọc, chờ render lại rồi mới cuộn.
    if (!head && (filter !== "all" || search)) {
      setFilter("all");
      setSearch("");
      try {
        localStorage.setItem(LS, "all");
      } catch {}
      return;
    }
    head?.closest("[role=group]")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    // Tiêu đề nhóm chỉ còn cho trình đọc màn hình → nháy nền cả khối nhóm.
    setFlash(scrollTo);
    onScrolled?.();
  }, [scrollTo, q.data, listId, onScrolled, filter, search]);
  useEffect(() => {
    if (!flash) return;
    const t = window.setTimeout(() => setFlash(null), 1200);
    return () => window.clearTimeout(t);
  }, [flash]);
  // Đang lọc 1 nhóm mà không có ticket khớp, nhưng nhóm khác có → gợi ý xem tất cả.
  const elsewhere = filter !== "all" && items.length === 0 && all.some(matches);
  const count = (f: Filter) => all.filter((v) => inFilter(v, f)).length;
  // Chỉ nhóm đang có ticket (nhóm đang chọn vẫn hiện dù về 0).
  const present = (g: Group) => count(g) > 0 || filter === g;
  const { tipProps, onScroll, tip } = useTicketTip(items, "analyst");

  return (
    <div data-tour="queue-list" className="flex min-h-0 flex-1 flex-col">
      <div className="px-4">
        {/* Tìm kiếm (gợi ý tức thì theo câu hỏi), nút xoá / làm mới nằm trong ô */}
        <QueueSearch
          value={search}
          onChange={setSearch}
          tickets={all}
          dotOf={(v) => groupOf(v)?.dot ?? STATUS_DOT.closed}
          inputRef={searchInput}
          trailing={
            <>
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
            </>
          }
        />

        {/* Tiêu đề danh sách kiêm menu lọc theo trạng thái */}
        <FilterMenu
          defaultOpen={initialTarget.current === RAIL_FILTER}
          value={filter}
          groups={GROUPS.filter((g) => present(g.id))}
          count={(f) => (q.data ? count(f) : "–")}
          onPick={pick}
        />
        <p className="sr-only" aria-live="polite">
          {q.data && `Đang hiện ${items.length} ticket`}
        </p>
      </div>

      <div onScroll={onScroll} className="scrollbar-sidebar mt-5 min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]">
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
              <p className="py-3 text-xs text-sidebar-muted">
                Không có ticket nào khớp trong nhóm này.{" "}
                <button type="button" onClick={() => pick("all")} className="font-medium text-sidebar-accent underline-offset-2 hover:underline">
                  Xem tất cả
                </button>
              </p>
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
            <div className="flex flex-col gap-3">
              {grouped.map((g, i) => (
                <div
                  key={g.id}
                  role="group"
                  aria-labelledby={`${listId}-${g.id}`}
                  className={cn(
                    "relative rounded-xl transition-colors duration-500",
                    // Kẻ ngăn giữa 2 nhóm: giữa khe gap-3 (6px mỗi bên; dòng ticket có sẵn py-2) → cân trên / dưới; theo lề danh sách.
                    i > 0 && "before:pointer-events-none before:absolute before:inset-x-0 before:-top-1.5 before:h-px before:bg-[#D6E2F0] dark:before:bg-white/10",
                    // Vừa bấm icon nhóm lúc thu gọn → nháy nhẹ nền khối nhóm.
                    flash === g.id && "bg-sidebar-hover",
                  )}
                >
                  {/* Tiêu đề nhóm không hiện (chip trên dòng ticket đã nói trạng thái); giữ cho trình đọc màn hình + làm đích cuộn. */}
                  <h3 id={`${listId}-${g.id}`} className="sr-only">
                    {g.label}
                  </h3>
                  <ul className="flex flex-col gap-0.5">
                    {g.items.map((v) => (
                      <QueueRow
                        key={v.ticket.ticket_id}
                        view={v}
                        active={v.ticket.ticket_id === activeId}
                        locked={forbidden.includes(v.ticket.ticket_id)}
                        tipProps={tipProps(v.ticket.ticket_id)}
                      />
                    ))}
                  </ul>
                </div>
              ))}
            </div>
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

/**
 * Tiêu đề danh sách kiêm menu lọc (kiểu menu "Gần đây" của Manager): "Tất cả ticket" hoặc tên nhóm đang lọc + số, ChevronDown bên phải.
 * Menu: Tất cả + các nhóm đang có ticket, chấm màu · tên · số · ✓. Mở → focus mục đang chọn; ↑ ↓ Home End để chuyển, Enter / Space chọn,
 * Esc / Tab / bấm ra ngoài để đóng.
 */
function FilterMenu({
  defaultOpen = false,
  value,
  groups,
  count,
  onPick,
}: {
  /** Mở sẵn khi mount (bấm icon lọc ở cột thu gọn → sidebar mở rộng kèm menu). */
  defaultOpen?: boolean;
  value: Filter;
  groups: (typeof GROUPS)[number][];
  count(f: Filter): number | string;
  onPick(f: Filter): void;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const label = (f: Filter) => (f === "all" ? "Tất cả ticket" : (GROUPS.find((g) => g.id === f)?.label ?? f));
  const options: { id: Filter; label: string; dot?: string }[] = [{ id: "all", label: "Tất cả" }, ...groups.map((g) => ({ id: g.id, label: g.label, dot: g.dot }))];

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLElement>("[role=menu] [aria-checked=true]")?.focus();
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const close = () => {
    trigger.current?.focus();
    setOpen(false);
  };
  const onMenuKey = (e: KeyboardEvent) => {
    if (e.key === "Tab") return setOpen(false);
    const xs = [...(root.current?.querySelectorAll<HTMLElement>("[role=menuitemradio]") ?? [])];
    const at = xs.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: (at + 1) % xs.length, ArrowUp: (at - 1 + xs.length) % xs.length, Home: 0, End: xs.length - 1 }[e.key];
    if (e.key !== "Escape" && to === undefined) return;
    e.preventDefault();
    if (to === undefined) close();
    else xs[to]?.focus();
  };

  return (
    <div ref={root} className="relative mt-6">
      <button
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={`${label(value)}, ${count(value)} ticket. Lọc theo trạng thái`}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
          e.preventDefault();
          setOpen(true);
        }}
        className={cn(
          "-mx-2 flex h-8 w-[calc(100%+1rem)] items-center gap-2 rounded-lg px-2 text-left transition-colors hover:bg-sidebar-hover aria-expanded:bg-sidebar-hover",
          FOCUS_IN,
        )}
      >
        <ListFilter className="size-4 shrink-0 text-sidebar-accent" aria-hidden />
        {/* Đang lọc 1 nhóm: chấm màu của nhóm trước tên (như "Gần đây" của Manager); "Tất cả" thì không có chấm. */}
        {value !== "all" && <span className={cn("size-2 shrink-0 rounded-full", GROUPS.find((g) => g.id === value)?.dot)} aria-hidden />}
        <span className="min-w-0 truncate text-sm font-semibold text-sidebar-fg">{label(value)}</span>
        <span className="shrink-0 text-xs text-sidebar-muted tabular-nums">{count(value)}</span>
        <ChevronDown
          className={cn("ml-auto size-4 shrink-0 text-sidebar-muted transition-transform duration-200 motion-reduce:transition-none", open && "rotate-180")}
          aria-hidden
        />
      </button>
      {open && (
        <div
          id={id}
          role="menu"
          aria-label="Lọc theo trạng thái"
          onKeyDown={onMenuKey}
          className="animate-fade-in absolute inset-x-0 top-full z-30 mt-1.5 flex flex-col gap-0.5 rounded-xl border border-sidebar-line bg-sidebar-card p-1.5 text-sm text-sidebar-fg shadow-[0_12px_32px_-8px_rgb(24_24_27/0.18)]"
        >
          {options.map((o) => {
            const on = value === o.id;
            return (
              <button
                key={o.id}
                type="button"
                role="menuitemradio"
                aria-checked={on}
                tabIndex={-1}
                onClick={() => {
                  onPick(o.id);
                  close();
                }}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left transition-colors duration-150 hover:bg-sidebar-hover focus-visible:bg-sidebar-hover",
                  on && "font-medium",
                  FOCUS_IN,
                )}
              >
                <span className={cn("size-1.5 shrink-0 rounded-full", o.dot)} aria-hidden />
                <span className="min-w-0 flex-1 truncate">{o.label}</span>
                <span className="text-[11px] text-sidebar-muted tabular-nums">{count(o.id)}</span>
                <Check className={cn("size-3.5 shrink-0 text-accent", !on && "invisible")} aria-hidden />
              </button>
            );
          })}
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
  const group = groupOf(view);
  return (
    <li>
      <Link
        href={`/queue/${t.ticket_id}`}
        aria-current={active ? "page" : undefined}
        {...tipProps}
        className={cn("block py-2", blockClass(active))}
      >
        <TicketBlockBody
          ticket={t}
          current={active}
          label={group?.label ?? t.status}
          chipClass={group?.chip}
          icons={
            <>
              {t.priority === "high" && (
                <span title="Ưu tiên cao" className="shrink-0 self-center text-sidebar-accent">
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
    </li>
  );
}
