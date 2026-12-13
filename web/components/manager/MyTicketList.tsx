"use client";

import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, CalendarDays, Check, ChevronDown, ChevronRight, ChevronsUp, Inbox, ListFilter, Loader2, RefreshCw } from "lucide-react";
import type { TicketStatus, TicketView } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { reachedAnalyst, sortMine } from "@/lib/ticket-selectors";
import { managerNotifications, useNotifications } from "@/lib/notifications";
import { ticketBadge } from "@/lib/copy";
import { StatusIcon } from "@/components/shell/StatusSections";
import { cn } from "@/lib/cn";
import { flyTickets } from "@/lib/ticket-flight";
import { Banner, Button, EmptyState, Skeleton, Tooltip } from "@/components/ui";
import { BOX, UC03, fieldCls, focusRing } from "./ticketStyles";

type TimeRange = "all" | "today" | "7d" | "30d" | "month" | "custom";
const TIME_OPTIONS: [TimeRange, string][] = [
  ["all", "Tất cả thời gian"],
  ["today", "Hôm nay"],
  ["7d", "7 ngày qua"],
  ["30d", "30 ngày qua"],
  ["month", "Tháng này"],
  ["custom", "Tuỳ chọn khoảng ngày"],
];
const STATUS_OPTIONS: TicketStatus[] = [
  "awaiting_plan_approval", // "Chờ duyệt": gồm cả awaiting_report_review
  "published",
  "rejected",
  "failed",
];
const DAY_MS = 86_400_000;

/** Lọc theo thời gian tạo ticket (giờ máy người dùng). `from` / `to` dạng YYYY-MM-DD, tính trọn ngày. */
function inTimeRange(iso: string, range: TimeRange, from: string, to: string) {
  if (range === "all") return true;
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return true;
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  switch (range) {
    case "today":
      return t >= startToday;
    case "7d":
      return t >= now.getTime() - 7 * DAY_MS;
    case "30d":
      return t >= now.getTime() - 30 * DAY_MS;
    case "month":
      return t >= new Date(now.getFullYear(), now.getMonth(), 1).getTime();
    case "custom":
      if (from && t < new Date(`${from}T00:00:00`).getTime()) return false;
      if (to && t >= new Date(`${to}T00:00:00`).getTime() + DAY_MS) return false;
      return true;
  }
}

const pad2 = (n: number) => String(n).padStart(2, "0");
/** "09:12 · 21/11" */
function formatRowTime(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())} · ${pad2(d.getDate())}/${pad2(d.getMonth() + 1)}`;
}


export function MyTicketList({ focusTicketId, onSuggest }: { focusTicketId?: string; onSuggest(q: string): void }) {
  const q = useTickets();
  const [status, setStatus] = useState<TicketStatus | "all">("all");
  const [range, setRange] = useState<TimeRange>("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [newestFirst, setNewestFirst] = useState(true);

  const all = (q.data ?? []).filter(reachedAnalyst);
  const sorted = sortMine(all); // mới nhất trước
  if (!newestFirst) sorted.reverse();
  const items = sorted.filter((v) => (status === "all" || ticketBadge(v.ticket.status, "manager").label === ticketBadge(status, "manager").label) && inTimeRange(v.ticket.created_at, range, from, to));
  const focusTicket = items.find((item) => item.ticket.ticket_id === focusTicketId);
  const focusNotes = useMemo(() => focusTicket ? managerNotifications([focusTicket]) : [], [focusTicket]);
  useNotifications("manager", focusNotes, focusTicketId);
  const visibleTicketId = focusTicket?.ticket.ticket_id;
  useEffect(() => {
    if (!visibleTicketId) return;
    const row = document.getElementById(`ticket-${visibleTicketId}`);
    row?.scrollIntoView({ block: "center", inline: "nearest" });
    row?.focus({ preventScroll: true });
  }, [visibleTicketId]);
  const filtered = status !== "all" || range !== "all";
  const clearFilters = () => {
    setStatus("all");
    setRange("all");
    setFrom("");
    setTo("");
  };
  // Vào từ "Ticket của tôi" ở sidebar: ticket "Gần đây" bay vào các dòng bên dưới.
  useLayoutEffect(flyTickets, []);
  const toggleSort = () => setNewestFirst((v) => !v);
  const SortIcon = newestFirst ? ArrowDown : ArrowUp;

  return (
    <section>
      {/* Đầu trang: tiêu đề + số ticket · dòng phụ bên phải */}
      <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-1">
        <div className="flex items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-tight text-fg">Ticket của tôi</h1>
          {q.data && (
            <span className="rounded-full bg-brand-50 px-2 py-0.5 text-xs font-semibold text-brand-700 tabular-nums">
              {all.length}
              <span className="sr-only"> ticket</span>
            </span>
          )}
        </div>
        <p className="text-sm text-fg-subtle">Theo dõi câu hỏi Q&amp;A gửi giữa Manager và Analyst</p>
      </header>

      {/* Thanh lọc */}
      <div className={cn("mb-4 flex flex-wrap items-center gap-2 p-3", BOX)}>
        <FilterDropdown<TimeRange>
          label="Thời gian tạo"
          icon={<CalendarDays className="size-3.5" aria-hidden />}
          value={range}
          onChange={setRange}
          options={TIME_OPTIONS.map(([value, text]) => ({ value, text }))}
        />
        {range === "custom" && (
          <>
            <label className={fieldCls}>
              <span>Từ</span>
              <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className="bg-transparent text-fg outline-none" />
            </label>
            <label className={fieldCls}>
              <span>Đến</span>
              <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className="bg-transparent text-fg outline-none" />
            </label>
          </>
        )}
        <FilterDropdown<TicketStatus | "all">
          label="Lọc trạng thái"
          icon={<ListFilter className="size-3.5" aria-hidden />}
          value={status}
          onChange={setStatus}
          options={[
            { value: "all", text: "Tất cả trạng thái" },
            ...STATUS_OPTIONS.map((s) => ({ value: s, text: ticketBadge(s, "manager").label })),
          ]}
          // Lựa chọn trạng thái = đúng badge trong bảng; "Tất cả trạng thái" là chữ thường.
          renderOption={(o) => (o.value === "all" ? o.text : <StatusPill status={o.value} />)}
        />
        <div className="flex-1" />
        <button type="button" onClick={toggleSort} className={cn(fieldCls, focusRing)}>
          <SortIcon className="size-3.5" aria-hidden />
          {newestFirst ? "Mới nhất trước" : "Cũ nhất trước"}
        </button>
        <Tooltip content="Danh sách tự làm mới mỗi 10 giây">
          <button
            type="button"
            aria-label="Làm mới"
            aria-busy={(q.isFetching && !q.isLoading) || undefined}
            disabled={q.isFetching && !q.isLoading}
            onClick={() => q.refetch()}
            className={cn(fieldCls, "w-9 justify-center px-0 disabled:opacity-60", focusRing)}
          >
            {q.isFetching && !q.isLoading ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <RefreshCw className="size-3.5" aria-hidden />}
          </button>
        </Tooltip>
      </div>

      {/* Bảng */}
      {q.isError ? (
        <Banner tone="danger" title="Không tải được danh sách" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      ) : (
        <div className={cn("overflow-hidden", BOX)}>
          {q.isLoading ? (
            <div className="space-y-2 p-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : items.length === 0 ? (
            filtered ? (
              <EmptyState icon={<Inbox className="size-8" />} title="Không có ticket khớp bộ lọc.">
                <Button size="sm" variant="secondary" onClick={clearFilters}>
                  Xoá bộ lọc
                </Button>
              </EmptyState>
            ) : (
              <EmptyState icon={<Inbox className="size-8" />} title="Bạn chưa gửi câu hỏi nào.">
                <button type="button" className={cn("rounded-sm text-brand-700 underline", focusRing)} onClick={() => onSuggest(UC03)}>
                  Thử: {UC03}
                </button>
              </EmptyState>
            )
          ) : (
            // Bảng hẹp → cuộn ngang trong thẻ, không vỡ bố cục trang.
            <div className="scrollbar-subtle overflow-x-auto">
              <table className="w-full min-w-[940px] table-fixed text-sm">
                <thead className="border-b border-report-divider bg-report-sub text-left text-xs text-report-muted dark:text-report-label">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">
                      Câu hỏi / Ticket
                    </th>
                    <th scope="col" className="w-36 px-3 py-2.5 font-medium">
                      Trạng thái
                    </th>
                    {/* Ghi chú giãn theo bề rộng bảng (cùng cột Câu hỏi chiếm phần còn lại). */}
                    <th scope="col" className="w-[24%] px-3 py-2.5 font-medium">
                      Ghi chú
                    </th>
                    <th scope="col" className="w-32 px-3 py-2.5 font-medium">
                      Người tiếp nhận
                    </th>
                    <th scope="col" className="w-20 px-3 py-2.5 font-medium">
                      Ưu tiên
                    </th>
                    <th scope="col" aria-sort={newestFirst ? "descending" : "ascending"} className="w-32 px-3 py-2.5 font-medium">
                      <button type="button" onClick={toggleSort} className={cn("inline-flex items-center gap-1 rounded-sm hover:text-fg", focusRing)}>
                        Thời gian
                        <SortIcon className="size-3" aria-hidden />
                        <span className="sr-only">{newestFirst ? "(mới nhất trước, bấm để đổi)" : "(cũ nhất trước, bấm để đổi)"}</span>
                      </button>
                    </th>
                    <th scope="col" className="w-10 py-2.5 pr-4">
                      <span className="sr-only">Mở</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-report-divider">
                  {items.map((v) => (
                    <MyTicketRow key={v.ticket.ticket_id} view={v} focused={v.ticket.ticket_id === visibleTicketId} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function MyTicketRow({ view, focused }: { view: TicketView; focused: boolean }) {
  const router = useRouter();
  const t = view.ticket;
  // Điều hướng giữ như cũ: chỉ ticket đã công bố có trang chi tiết.
  const href = t.status === "published" ? `/tickets/${t.ticket_id}` : null;
  const note = rowNote(view);
  const analyst = t.assigned_analyst || view.published_report?.approved_by;
  return (
    <tr
      id={`ticket-${t.ticket_id}`}
      tabIndex={focused ? -1 : undefined}
      // Cả hàng bấm được; bỏ qua khi bấm vào link / nút bên trong (link câu hỏi, chip chọn kỳ).
      onClick={href ? (e) => !(e.target as HTMLElement).closest("a,button") && router.push(href) : undefined}
      className={cn("h-14 transition-colors", focused ? "bg-accent-soft outline-none" : "hover:bg-report-hover", href && "cursor-pointer")}
    >
      <td className="px-4 py-3">
        {href ? (
          <Link href={href} title={t.question} className={cn("line-clamp-3 rounded-sm font-medium break-words text-fg", focusRing)}>
            {t.question}
          </Link>
        ) : (
          <p title={t.question} className="line-clamp-3 font-medium break-words text-fg">
            {t.question}
          </p>
        )}
      </td>
      <td className="px-3 py-3">
        <StatusPill status={t.status} />
      </td>
      <td className="px-3 py-3 text-[13px] leading-5 break-words text-fg-subtle">{note ?? <Dash label="Không có" />}</td>
      <td className={cn("px-3 py-3 text-[13px] break-words", analyst ? "text-fg" : "text-fg-muted")}>{analyst ?? "Chưa có"}</td>
      <td className="px-3 py-3">
        {t.priority === "high" ? (
          <span className="inline-flex items-center gap-1 align-middle text-xs font-medium whitespace-nowrap text-[#D70015] dark:text-[#FCA5A5]">
            <ChevronsUp className="size-3.5" aria-hidden />
            Cao
          </span>
        ) : (
          <Dash label="Thường" />
        )}
      </td>
      <td className="px-3 py-3 font-mono text-[13px] whitespace-nowrap text-fg-subtle">
        <time dateTime={t.created_at}>{formatRowTime(t.created_at)}</time>
      </td>
      <td className="py-3 pr-4 text-right">{href && <ChevronRight className="ml-auto size-4 text-fg-muted" aria-hidden />}</td>
    </tr>
  );
}

/** Ô trống trong bảng. */
function Dash({ label }: { label: string }) {
  return (
    <span className="text-fg-muted">
      <span aria-hidden>—</span>
      <span className="sr-only">{label}</span>
    </span>
  );
}

/**
 * Trạng thái kiểu dòng "Trạng thái" ở sidebar: icon nhóm (StatusIcon, màu theo tone, nét 2.4) + nhãn chữ trung tính medium,
 * không chip — dùng chung cho bảng và dropdown lọc. Icon / màu: lib/status-colors.ts.
 */
function StatusPill({ status }: { status: TicketStatus }) {
  const b = ticketBadge(status, "manager");
  return (
    <span className="inline-flex items-center gap-1.5 align-middle text-type-ui font-medium whitespace-nowrap text-ink">
      <StatusIcon tone={b.tone} className="size-3.5" strokeWidth={2.4} />
      {b.label}
    </span>
  );
}

type DropdownOption<T extends string> = { value: T; text: string };

/**
 * Dropdown lọc tự làm (thay <select> gốc để chỉnh được giao diện): listbox thẻ trắng dưới nút.
 * Bàn phím: ↑/↓ (Home/End) di chuyển, Enter/Space chọn, Esc đóng và trả focus về nút; Tab / bấm ra ngoài thì đóng.
 */
function FilterDropdown<T extends string>({
  label,
  icon,
  value,
  options,
  onChange,
  renderOption,
}: {
  label: string;
  icon: ReactNode;
  value: T;
  options: DropdownOption<T>[];
  onChange(v: T): void;
  renderOption?(o: DropdownOption<T>): ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const id = useId();
  const selectedIdx = Math.max(0, options.findIndex((o) => o.value === value));

  // Bấm ra ngoài → đóng.
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  // Mở → focus vào listbox; lựa chọn đang trỏ luôn trong tầm nhìn.
  useEffect(() => {
    if (open) list.current?.focus();
  }, [open]);
  useEffect(() => {
    if (open) document.getElementById(`${id}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, id]);

  const openList = () => {
    setActive(selectedIdx);
    setOpen(true);
  };
  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) btn.current?.focus();
  };
  const choose = (i: number) => {
    onChange(options[i].value);
    close(true);
  };

  const onListKeyDown = (e: KeyboardEvent<HTMLUListElement>) => {
    const last = options.length - 1;
    const keys: Record<string, () => void> = {
      ArrowDown: () => setActive((i) => Math.min(last, i + 1)),
      ArrowUp: () => setActive((i) => Math.max(0, i - 1)),
      Home: () => setActive(0),
      End: () => setActive(last),
      Enter: () => choose(active),
      " ": () => choose(active),
      Escape: () => close(true),
    };
    if (e.key === "Tab") return close(false);
    const fn = keys[e.key];
    if (!fn) return;
    e.preventDefault();
    fn();
  };

  return (
    <div ref={root} className="relative">
      <button
        ref={btn}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => (open ? close(false) : openList())}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            openList();
          }
        }}
        className={fieldCls}
      >
        {icon}
        <span className="sr-only">{label}: </span>
        <span className="text-fg">{options[selectedIdx]?.text}</span>
        <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <ul
          ref={list}
          id={id}
          role="listbox"
          tabIndex={-1}
          aria-label={label}
          aria-activedescendant={`${id}-${active}`}
          onKeyDown={onListKeyDown}
          className="absolute top-full left-0 z-30 mt-1 max-h-80 min-w-full overflow-y-auto rounded-[var(--radius-md)] border border-border bg-surface p-1 shadow-md outline-none"
        >
          {options.map((o, i) => {
            const selected = i === selectedIdx;
            return (
              <li
                key={o.value}
                id={`${id}-${i}`}
                role="option"
                aria-selected={selected}
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(i)}
                className={cn(
                  "flex cursor-pointer items-center gap-3 rounded-[var(--radius-sm)] px-2.5 py-1.5 text-[13px] whitespace-nowrap text-fg",
                  i === active && "bg-canvas",
                )}
              >
                <span className="flex-1">{renderOption ? renderOption(o) : o.text}</span>
                <Check className={cn("size-3.5 shrink-0 text-brand-600", !selected && "invisible")} aria-hidden />
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** Nội dung cột "Ghi chú". */
function rowNote({ ticket: t }: TicketView) {
  if (t.status === "rejected" && t.feedback) return `Lý do: ${t.feedback}`;
  if (t.status === "failed") return "Analyst đang xử lý lỗi, bạn chưa cần làm gì.";
  return null;
}

