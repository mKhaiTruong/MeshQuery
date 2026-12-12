"use client";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, CalendarDays, Check, ChevronDown, ChevronRight, ChevronsUp, CircleSlash, CornerDownLeft, Database, Flag, Inbox, ListFilter, Loader2, MessageSquareText, RefreshCw, ShieldCheck, X } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import type { ApiError, Grain, Priority, TicketStatus, TicketView } from "@/lib/contract";
import { QUESTION_MAX } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { useClarify, useCreateTicket } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import { reachedAnalyst, sortMine } from "@/lib/ticket-selectors";
import { managerNotifications, useNotifications } from "@/lib/notifications";
import { ticketBadge } from "@/lib/copy";
import { StatusIcon } from "@/components/shell/StatusSections";
import { cn } from "@/lib/cn";
import { flyTickets } from "@/lib/ticket-flight";
import { Banner, Button, EmptyState, Skeleton, Tooltip } from "@/components/ui";
import { DevPanelButton } from "@/components/shell/DevPanel";

/** Số lượt làm rõ tối đa mỗi ticket (backend `MAX_CLARIFICATIONS`): lượt sau → 409. */
const MAX_CLARIFICATIONS = 3;
const UC03 ="Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?";

/**
 * Màn "Câu hỏi mới" (/ask), giao diện v0: nền giấy, lời chào + ô hỏi căn giữa theo chiều dọc trong cột 960px
 * (lời chào thẳng mép trái ô hỏi),
 * màn thấp thì cuộn. Nút "Demo" góc trên phải mở DevPanel.
 * `?q=` điền sẵn câu hỏi (gợi ý từ màn "Ticket của tôi" khi chưa có ticket).
 */
export function ManagerAskScreen() {
  const [draft, setDraft] = useState("");
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) setDraft(q);
    // Vào màn từ nút "Câu hỏi mới" → con trỏ ở ô hỏi luôn (trước do Sidebar focus sau router.push).
    document.getElementById("question")?.focus();
  }, []);
  return (
    <div className="ask-bg flex min-h-0 flex-1 flex-col overflow-y-auto px-4 text-ink sm:px-8">
      <DevPanelButton />
      <div className="mx-auto flex w-full max-w-[1120px] flex-1 flex-col justify-center gap-10 py-10 sm:gap-12 sm:py-16">
        <section aria-label="Lời chào">
          <Hero />
        </section>
        <section aria-label="Đặt câu hỏi" className="animate-rise flex flex-col gap-3">
          <TicketForm question={draft} setQuestion={setDraft} />
        </section>
      </div>
    </div>
  );
}

/** Màn "Ticket của tôi" (/tickets): chỉ danh sách ticket, ô hỏi ở màn /ask. */
export function ManagerTicketsScreen({ focusTicketId }: { focusTicketId?: string }) {
  const router = useRouter();
  return (
    <div className="hero-bg scrollbar-none flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-[1600px] px-4 pt-10 pb-10 sm:px-6 lg:px-8">
        <MyTicketList key={focusTicketId ?? ""} focusTicketId={focusTicketId} onSuggest={(q) => router.push(`/ask?q=${encodeURIComponent(q)}`)} />
      </div>
    </div>
  );
}

function greeting(h: number) {
  return h < 11 ? "Chào buổi sáng" : h < 13 ? "Chào buổi trưa" : h < 18 ? "Chào buổi chiều" : "Chào buổi tối";
}

function Hero() {
  const { user } = useDemoUser();
  const [hello, setHello] = useState("Xin chào");
  useEffect(() => setHello(greeting(new Date().getHours())), []);
  return (
    <div className="flex flex-col gap-4">
      <p className="flex items-center gap-3 text-xs font-medium tracking-[0.2em] text-ink-muted uppercase">
        <span className="h-px w-6 bg-ink/30" aria-hidden />
        Trợ lý dữ liệu doanh nghiệp
      </p>
      <h1 className="text-[2.25rem] leading-[1.15] font-semibold tracking-[-0.03em] text-balance text-ink sm:text-[3.125rem] xl:text-[3.375rem]">
        <span className="block">
          {hello}, {user?.label ?? "bạn"}.
        </span>
        <span className="block text-ink-muted/70">Bạn muốn tìm hiểu điều gì?</span>
      </h1>
    </div>
  );
}

/* ───────────── Form gửi ticket (W 1.1) ───────────── */

function TicketForm({ question, setQuestion }: { question: string; setQuestion(v: string): void }) {
  const [grain, setGrain] = useState<Grain>("month");
  const [period, setPeriod] = useState("");
  const [priority, setPriority] = useState<Priority>("normal");
  const create = useCreateTicket();
  // 429 hết lượt AI / 422 Pydantic (câu hỏi quá dài, ký tự ẩn…): hiện cố định dưới form, giữ nguyên câu đã gõ.
  const [formError, setFormError] = useState<ApiError | null>(null);
  // Câu vừa gửi chưa đủ rõ / không hỗ trợ → câu hỏi nằm thành khung riêng ở trên, bảng hỏi lại / lý do thay chỗ phần gõ chữ.
  const [asking, setAsking] = useState<TicketView | null>(null);
  // Đã làm rõ đủ 3 lượt (409): message của backend, thay bảng chọn bằng lời nhắc tạo ticket mới.
  const [limit, setLimit] = useState<string | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current && !asking) document.getElementById("question")?.focus(); // ô nhập hiện lại
    asked.current = !!asking;
  }, [asking]);

  const locked = create.isPending || !!asking;
  const re = grain === "month" ? /^\d{4}-(0[1-9]|1[0-2])$/ : /^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/;
  const periodErr = period && !re.test(period) ? `Định dạng ${grain === "month" ? "YYYY-MM (vd 2026-10)" : "YYYY-Www (vd 2026-W43)"}` : null;
  const canSend = question.trim().length > 0 && !periodErr && !locked;

  // Ticket đã sang Analyst → ô hỏi trống. Đóng bảng thì không gọi: câu hỏi còn nguyên để sửa, gửi lại.
  const reset = () => {
    setAsking(null);
    setLimit(null);
    setQuestion("");
    setPeriod("");
    setPriority("normal");
  };

  // Hết lượt làm rõ: điền câu gốc + các câu đã trả lời vào ô hỏi để Manager sửa rồi gửi ticket mới (ticket cũ vẫn còn, không mất chữ đã gõ).
  const startOver = () => {
    if (!asking) return;
    const text = [asking.ticket.question, ...(asking.clarifications ?? [])].join("\n");
    setLimit(null);
    setAsking(null);
    setQuestion(text);
    requestAnimationFrame(() => {
      const el = document.getElementById("question") as HTMLTextAreaElement | null;
      el?.focus();
      el?.setSelectionRange(text.length, text.length);
    });
  };

  const submit = (text: string = question) => {
    setFormError(null);
    create.mutate(
      { question: text.trim(), grain, period_hint: period || null, priority },
      {
        onSuccess: (v) => {
          if (reachedAnalyst(v)) reset();
          else setAsking(v);
        },
        onError: (e) => {
          if (e instanceof ApiRequestError && (e.isRateLimited || e.isValidation)) return setFormError(e.body);
          toast(e instanceof ApiRequestError ? e.message : "Đã có lỗi hệ thống", "danger");
        },
      },
    );
  };

  // Nút / ô dạng pill viền (v0 composer-controls). Ô chọn / ô nhập nằm trong <label>: vòng focus vẽ lên cả pill.
  // Nhạt: chữ + icon xám (icon theo currentColor), viền nhạt; rê chuột / focus → đậm lên màu chữ chính.
  const pill =
    "relative inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-[13px] font-normal transition-[background-color,border-color,color] duration-150 disabled:pointer-events-none disabled:opacity-50 has-[:disabled]:pointer-events-none has-[:disabled]:opacity-50";
  // Màu chữ / viền / nền tách riêng theo trạng thái: `cn` chỉ nối chuỗi (không gộp class trùng như tailwind-merge),
  // trộn 2 class cùng thuộc tính thì bên thắng tùy thứ tự CSS → "Ưu tiên cao" đang bật / ô Kỳ lỗi có thể mất màu.
  const quiet = "border-ink-line/70 bg-surface text-ink-muted hover:border-ink/20 hover:bg-ink-soft/60 hover:text-ink focus-within:text-ink focus-within:ring-accent/40 focus-visible:text-ink";
  const pillFocus = "focus-within:ring-2"; // màu vòng nằm ở quiet / nhánh lỗi
  const btnFocus = "outline-none focus-visible:ring-2 focus-visible:ring-accent/40";
  const high = priority === "high";
  const nearLimit = question.length > QUESTION_MAX * 0.95;

  return (
    <>
      {/* Khung ô hỏi: bảng làm rõ / hết lượt / không hỗ trợ nằm ở đầu khung, câu vừa gửi hiện mờ bên dưới (thay ô gõ). */}
      <div data-tour="ask-input" className="flex flex-col rounded-2xl border border-ink-line bg-surface shadow-[0_1px_2px_rgb(24_24_27/0.04),0_8px_24px_-12px_rgb(24_24_27/0.10)] transition-[border-color,box-shadow] duration-300 ease-out-soft focus-within:border-ink/25 focus-within:shadow-[0_0_0_4px_rgb(24_24_27/0.14),0_12px_32px_-12px_rgb(24_24_27/0.16)] hover:border-ink/15">
        {asking?.ticket.status === "unsupported" ? (
          <UnsupportedNotice error={asking.error} onClose={() => setAsking(null)} />
        ) : asking && limit ? (
          <ClarifyLimit message={limit} clarifications={asking.clarifications ?? []} onStartOver={startOver} />
        ) : asking ? (
          <ClarifyChoices
            view={asking}
            onClose={() => setAsking(null)}
            onConflict={reset}
            onLimit={(message, v) => {
              setAsking(v);
              setLimit(message);
            }}
            onAnswered={(v) => {
              if (!reachedAnalyst(v)) return setAsking(v);
              toast("Đã gửi ticket", "success");
              reset();
            }}
          />
        ) : null}
        {asking ? (
          <p className="animate-question-up line-clamp-3 px-5 pt-4 pb-1 text-[15px] leading-relaxed break-words text-ink-muted sm:text-base" title={question}>
            <span className="sr-only">Câu hỏi vừa gửi: </span>
            {question}
          </p>
        ) : (
          <>
            <label htmlFor="question" className="sr-only">
              Câu hỏi cho đội Analyst
            </label>
            <textarea
              id="question"
              value={question}
              rows={2}
              maxLength={QUESTION_MAX}
              disabled={create.isPending}
              placeholder={`Ví dụ: ${UC03}`}
              aria-describedby="composer-hint"
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                // Enter gửi · Shift+Enter xuống dòng · Ctrl/Cmd+Enter cũng gửi. Đang gõ dấu tiếng Việt (IME) → Enter thuộc bộ gõ.
                if (e.key !== "Enter" || e.shiftKey || e.altKey || e.nativeEvent.isComposing || e.keyCode === 229) return;
                e.preventDefault();
                if (!e.repeat && canSend) submit(); // giữ phím Enter → chỉ gửi 1 lần
              }}
              className="animate-fade-in block max-h-64 min-h-24 w-full resize-none rounded-t-2xl bg-transparent px-5 pt-5 text-[15px] leading-relaxed font-medium text-ink outline-none [field-sizing:content] placeholder:font-normal placeholder:text-ink-muted/70 disabled:text-ink-muted sm:text-base"
            />
          </>
        )}
        <div className="flex flex-wrap items-center gap-1.5 px-3 pt-2 pb-3 sm:gap-2 sm:px-4 sm:pb-4">
          <label className={cn(pill, quiet, pillFocus, "pr-8")}>
            <Database className="size-3.5" aria-hidden />
            <span className="sr-only">Độ chi tiết</span>
            <select value={grain} disabled={locked} onChange={(e) => setGrain(e.target.value as Grain)} className="cursor-pointer appearance-none bg-transparent font-sans text-[13px] outline-none">
              <option value="month">Theo tháng</option>
              <option value="week">Theo tuần</option>
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 size-3.5" aria-hidden />
          </label>
          <label className={cn(pill, pillFocus, periodErr ? "border-ink-danger bg-surface text-ink-muted focus-within:ring-ink-danger/30" : quiet)}>
            <CalendarDays className="size-3.5" aria-hidden />
            <span>Kỳ</span>
            <span className="sr-only">(tùy chọn)</span>
            <input
              value={period}
              disabled={locked}
              onChange={(e) => setPeriod(e.target.value.trim())}
              placeholder={grain === "month" ? "2026-10" : "2026-W43"}
              aria-invalid={!!periodErr}
              aria-describedby={periodErr ? "period-error" : undefined}
              className="w-16 bg-transparent font-sans text-[13px] outline-none placeholder:text-current"
            />
          </label>
          <button
            type="button"
            aria-pressed={high}
            disabled={locked}
            onClick={() => setPriority(high ? "normal" : "high")}
            className={cn(pill, btnFocus, high ? "border-accent/30 bg-accent-soft text-accent hover:border-accent/40 hover:bg-accent-soft" : quiet)}
          >
            <Flag className={cn("size-3.5 transition-colors", high && "fill-accent")} aria-hidden />
            Ưu tiên cao
          </button>
          <div className="ml-auto flex items-center gap-3">
            {create.isPending ? (
              <span role="status" className="text-[13px] font-medium text-accent">
                Đang lập kế hoạch…
              </span>
            ) : (
              <span className={cn("font-mono text-xs tabular-nums", nearLimit ? "font-semibold text-ink-danger" : "text-ink-muted")} aria-live={nearLimit ? "polite" : "off"}>
                {question.length.toLocaleString("vi-VN")} / {QUESTION_MAX.toLocaleString("vi-VN")}
              </span>
            )}
            <button
              type="button"
              aria-label={create.isPending ? "Đang gửi ticket" : "Gửi ticket"}
              aria-busy={create.isPending}
              title="Gửi ticket (Enter)"
              onClick={() => submit()}
              disabled={!canSend}
              className={cn(
                "flex size-10 items-center justify-center rounded-xl transition-[background-color,transform,color] duration-200 ease-out-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-accent/40",
                canSend
                  ? "bg-brand-accent text-white hover:-translate-y-0.5 hover:bg-brand-accent-hover active:translate-y-0 active:scale-95"
                  : create.isPending
                    ? "bg-brand-accent/85 text-white"
                    : "cursor-not-allowed bg-ink-soft text-ink-muted/50",
              )}
            >
              {create.isPending ? <Loader2 className="size-[18px] animate-spin" aria-hidden /> : <ArrowUp className="size-[18px]" strokeWidth={2.25} aria-hidden />}
            </button>
          </div>
        </div>
      </div>
      {/* Lề trái 21px = viền 1px + lề 20px của ô gõ → thẳng chữ trong ô hỏi; mép phải thẳng mép ô. */}
      {periodErr && (
        <p id="period-error" className="pl-[21px] text-xs text-ink-danger">
          {periodErr}
        </p>
      )}
      {formError && (
        <Banner tone="danger" title={formError.code === "rate_limited" ? "Đã hết lượt gọi AI hôm nay" : "Câu hỏi chưa hợp lệ"}>
          <p>{formError.message}</p>
          <p className="text-xs text-fg-subtle">Ticket chưa được tạo. Câu hỏi bạn đã gõ vẫn được giữ nguyên.</p>
        </Banner>
      )}
      <div id="composer-hint" className="flex flex-col gap-1 pr-0 pl-[21px] text-[13px] leading-relaxed text-ink-muted sm:flex-row sm:items-center sm:justify-between sm:gap-4">
        <p className="flex items-start gap-2">
          <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          Câu hỏi được Analyst duyệt 2 lần (kế hoạch truy vấn, rồi kết quả) trước khi tới bạn.
        </p>
        {/* Chỉ cho trình đọc màn hình (ô hỏi trỏ tới khối này qua aria-describedby). */}
        <p className="sr-only">Nhấn Enter để gửi, Shift+Enter để xuống dòng.</p>
      </div>
    </>
  );
}

/* ───────────── Danh sách "Ticket của tôi" (dạng bảng) ───────────── */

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

/** Nút / ô phụ của thanh lọc (lọc, sắp xếp, làm mới, chọn ngày): nền surface, viền report-line, bo 10px. */
const fieldCls =
  "inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-report-line bg-surface px-2.5 text-[13px] text-fg-subtle transition-colors hover:bg-report-hover focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/30";
/** Khối chung như ReportBox / bảng ROAS: bo 12px, viền report-line, nền report-card, bóng nhẹ. */
const BOX =
  "rounded-xl border border-report-line bg-report-card shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_12px_rgb(24_24_27/0.05)] dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600";

function MyTicketList({ focusTicketId, onSuggest }: { focusTicketId?: string; onSuggest(q: string): void }) {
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

/** Khung bảng làm rõ / hết lượt / không hỗ trợ: đầu khung ô hỏi, nền xám xanh nhạt, kẻ dưới (v0). */
const PANEL = "animate-fade-in flex flex-col gap-4 rounded-t-2xl border-b border-ink-line bg-ink-soft/40 p-4 outline-none sm:p-5";
/** Nhãn nhỏ in hoa của bảng ("CẦN LÀM RÕ"…). */
const PANEL_EYEBROW = "flex items-center gap-2 text-[11px] font-medium tracking-[0.14em] uppercase";

/** Ô phím (số thứ tự lựa chọn, Enter, Esc…). */
function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded-md border border-ink-line bg-surface px-1 font-mono text-[10px] font-medium text-ink-muted", className)}>
      {children}
    </kbd>
  );
}

/** Nút đóng bảng (về lại ô gõ). */
function PanelClose({ busy, onClose, label = "Đóng, sửa lại câu hỏi" }: { busy?: boolean; onClose(): void; label?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title="Đóng (Esc)"
      aria-disabled={busy}
      onClick={onClose}
      className="-mt-1 -mr-1 flex size-8 shrink-0 items-center justify-center rounded-lg text-ink-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <X className="size-4" aria-hidden />
    </button>
  );
}

/** Vạch đếm lượt làm rõ: "▬▬▭ Vòng 2/3". */
function RoundMeter({ round }: { round: number }) {
  return (
    <span className="flex shrink-0 items-center gap-2 font-mono text-[11px] text-ink-muted">
      <span className="flex gap-1" aria-hidden>
        {Array.from({ length: MAX_CLARIFICATIONS }, (_, i) => (
          <span key={i} className={cn("h-1 w-4 rounded-full", i < round ? "bg-accent" : "bg-ink-line")} />
        ))}
      </span>
      Vòng {round}/{MAX_CLARIFICATIONS}
    </span>
  );
}

/** Đã làm rõ đủ lượt: message của backend + các câu đã trả lời; Enter / Esc / nút → điền sẵn vào ô hỏi để tạo ticket mới. */
function ClarifyLimit({ message, clarifications, onStartOver }: { message: string; clarifications: string[]; onStartOver(): void }) {
  const id = useId();
  return (
    <section role="alert" aria-labelledby={id} onKeyDown={(e) => e.key === "Escape" && onStartOver()} className={PANEL}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <span className={cn(PANEL_EYEBROW, "text-accent")}>
            <span className="size-1.5 rounded-full bg-accent" aria-hidden />
            Hết lượt làm rõ
          </span>
          <p id={id} className="text-base font-semibold tracking-tight break-words text-ink">
            {message}
          </p>
        </div>
        <div className="flex shrink-0 items-start gap-3">
          <RoundMeter round={MAX_CLARIFICATIONS} />
          <PanelClose onClose={onStartOver} label="Đóng, tạo ticket mới" />
        </div>
      </div>
      {clarifications.length > 0 && (
        <div className="flex flex-col gap-1.5 text-sm">
          <span className={cn(PANEL_EYEBROW, "text-ink-muted")}>Bạn đã trả lời</span>
          <ol className="flex max-h-[30vh] flex-col gap-1 overflow-y-auto">
            {clarifications.map((c, i) => (
              <li key={i} className="flex items-start gap-3 rounded-lg border border-ink-line bg-surface px-3 py-2">
                <Kbd className="mt-px">{i + 1}</Kbd>
                <span className="min-w-0 break-words text-ink">{c}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <button
          type="button"
          autoFocus
          onClick={onStartOver}
          className="inline-flex h-9 items-center rounded-lg bg-accent px-3.5 text-sm font-medium text-on-accent transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          Tạo ticket mới
        </button>
        <span className="text-xs text-ink-muted">Câu hỏi gốc và các câu đã trả lời sẽ được điền sẵn để bạn sửa rồi gửi.</span>
      </div>
      <p className="hidden items-center gap-1.5 text-xs text-ink-muted sm:flex">
        <Kbd>Enter</Kbd> hoặc <Kbd>Esc</Kbd> để tạo ticket mới
      </p>
    </section>
  );
}

/** Câu hỏi không hỗ trợ: lý do + gợi ý (nếu có), cùng chỗ và cùng kiểu với bảng hỏi lại. */
function UnsupportedNotice({ error, onClose }: { error?: ApiError | null; onClose(): void }) {
  const root = useRef<HTMLElement>(null);
  const id = useId();
  useEffect(() => root.current?.focus(), []);
  return (
    <section
      ref={root}
      tabIndex={-1}
      aria-labelledby={id}
      aria-describedby={`${id}-why`}
      onKeyDown={(e) => e.key === "Escape" && onClose()}
      className={PANEL}
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg border border-ink-danger/15 bg-surface text-ink-danger">
          <CircleSlash className="size-4" aria-hidden />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p id={id} className="text-base font-semibold tracking-tight text-ink">
            Chưa trả lời được câu hỏi này
          </p>
          <p id={`${id}-why`} className="max-h-[30vh] overflow-y-auto text-sm leading-relaxed text-pretty break-words text-ink-muted">
            {error?.message ?? "Câu hỏi nằm ngoài phạm vi hệ thống hỗ trợ."}
          </p>
          <p className="hidden items-center gap-1.5 text-xs text-ink-muted sm:flex">
            <Kbd>Esc</Kbd> để sửa lại câu hỏi
          </p>
        </div>
        <PanelClose onClose={onClose} />
      </div>
      {!!error?.suggestions?.length && (
        <div className="flex flex-col gap-2 sm:pl-11">
          <span className={cn(PANEL_EYEBROW, "text-ink-muted")}>Thử hỏi</span>
          <ul className="flex max-h-[25vh] flex-col gap-1 overflow-y-auto">
            {error.suggestions.map((s) => (
              <li key={s} className="rounded-lg border border-ink-line bg-surface px-3.5 py-2.5 text-sm break-words text-ink">
                {s}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/**
 * Hỏi lại khi câu hỏi chưa đủ rõ: mỗi gợi ý một dòng đánh số, dòng cuối tự gõ. Phím số hoặc ↑ ↓ + Enter để chọn.
 * Có `error.proposal` (contract mục 1 #19): khung "Ý bạn là…?" ở trên cùng với [Đúng] (gửi `{confirm: true}`) / [Chat thêm]
 * (focus ô tự gõ), các gợi ý nằm dưới ("Hoặc chọn gợi ý").
 * Nằm trong khung ô hỏi, thay phần gõ chữ; nút đóng hoặc Esc → về lại ô gõ.
 */
/** `picked` khi đang gửi [Đúng] (khác mọi chỉ số dòng). */
const CONFIRM = -2;

function ClarifyChoices({
  view,
  onAnswered,
  onClose,
  onConflict,
  onLimit,
}: {
  view: TicketView;
  onAnswered(v: TicketView): void;
  onClose(): void;
  /** Ticket đã được trả lời ở nơi khác. */
  onConflict(): void;
  /** Đã làm rõ đủ lượt: `message` của backend + ticket mới nhất. */
  onLimit(message: string, v: TicketView): void;
}) {
  const message = view.error?.message ?? "Bạn có thể nói rõ hơn không?";
  const choices = view.error?.suggestions ?? [];
  const proposal = view.error?.proposal ?? null;
  const clarify = useClarify(view.ticket.ticket_id);
  const [picked, setPicked] = useState(-1); // dòng đang gửi; choices.length = câu tự gõ; CONFIRM = nút [Đúng]
  const [text, setText] = useState("");
  const [inputError, setInputError] = useState<string | null>(null);
  const root = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const id = useId();
  const busy = clarify.isPending;
  const close = () => !busy && onClose(); // đang gửi câu trả lời thì không đóng

  // Câu hỏi mới → focus nút [Đúng] nếu có đề xuất, không thì dòng đầu tiên.
  useEffect(() => {
    root.current?.querySelector<HTMLElement>("[data-confirm], [data-row]")?.focus();
  }, [view]);

  // 409: ticket vẫn chờ làm rõ và đã đủ lượt → hết lượt (giữ bảng, hiện message); khác → ticket đã đổi ở nơi khác.
  const handleConflict = async (e: ApiRequestError) => {
    let fresh = view;
    try {
      fresh = await api.getTicket(view.ticket.ticket_id);
    } catch {
      /* không tải được → xét theo bản đang có */
    }
    if (fresh.ticket.status === "needs_clarification" && (fresh.clarifications?.length ?? 0) >= MAX_CLARIFICATIONS) return onLimit(e.message, fresh);
    onConflict();
    toast("Ticket đã được cập nhật", "info");
  };

  const send = (i: number) => {
    const choice = i < choices.length ? choices[i] : text.trim();
    if (!choice || busy) return;
    setPicked(i);
    setInputError(null);
    clarify.mutate(
      { choice },
      {
        // Vẫn mơ hồ → khối hiện câu hỏi + gợi ý mới.
        onSuccess: (v) => {
          setText("");
          onAnswered(v);
        },
        onError: (e) => {
          if (e instanceof ApiRequestError && e.status === 409) return void handleConflict(e);
          // 422 của câu tự gõ (rỗng / quá dài / ký tự ẩn / câu ghép quá dài) → hiện dưới ô, giữ nguyên chữ đã gõ.
          if (i === choices.length && e instanceof ApiRequestError && e.status === 422) return setInputError(e.message);
          toast(e instanceof ApiRequestError ? e.message : "Đã có lỗi hệ thống", "danger");
        },
      },
    );
  };

  // [Đúng]: xác nhận cách hiểu trong `proposal` → server dựng plan từ đề xuất đã lưu (vẫn tính 1 lượt).
  // 409 (không còn đề xuất / hết lượt) → như câu trả lời thường; 422 hay lỗi khác → toast.
  const confirm = () => {
    if (busy) return;
    setPicked(CONFIRM);
    setInputError(null);
    clarify.mutate(
      { confirm: true },
      {
        onSuccess: (v) => {
          setText("");
          onAnswered(v);
        },
        onError: (e) => {
          if (e instanceof ApiRequestError && e.status === 409) return void handleConflict(e);
          toast(e instanceof ApiRequestError ? e.message : "Đã có lỗi hệ thống", "danger");
        },
      },
    );
  };
  // [Chat thêm]: gõ câu trả lời khác ở ô tự gõ bên dưới.
  const chatMore = () => inputRef.current?.focus();

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return; // đang gõ dấu tiếng Việt
    const typing = e.target === inputRef.current;
    const rows = [...root.current!.querySelectorAll<HTMLElement>("[data-row]")];
    const at = rows.indexOf(document.activeElement as HTMLElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      rows[at < 0 ? 0 : (at + step + rows.length) % rows.length].focus();
    } else if (e.key === "Escape") {
      close();
    } else if (e.key === "Enter") {
      if (e.repeat) e.preventDefault(); // còn giữ Enter từ lúc gửi câu hỏi → không chọn nhầm
      else if (typing) {
        e.preventDefault();
        send(choices.length);
      }
    } else if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat && /^[1-9]$/.test(e.key) && Number(e.key) <= rows.length) {
      e.preventDefault(); // không gõ luôn số vào ô "Khác…"
      const i = Number(e.key) - 1;
      rows[i].focus();
      if (i < choices.length) send(i);
    }
  };

  // Dòng lựa chọn (v0): đang focus → nền trắng, viền đều 1px accent/40 cả 4 cạnh + bóng ngoài rất nhẹ (không dùng ring:
  // ring vẽ ngoài khung nên bị vùng cuộn của danh sách cắt mép trên / trái → trông lệch, dày ở mép dưới / phải).
  const row = cn(
    "group flex w-full items-center gap-3 rounded-lg border border-transparent px-3 py-2.5 text-left text-sm text-ink transition-[background-color,border-color,box-shadow] duration-150 hover:bg-surface/70",
    busy && "cursor-default",
  );
  const active =
    "outline-none focus:border-accent/40 focus:bg-surface focus:shadow-[0_1px_2px_rgb(24_24_27/0.05)] focus-within:border-accent/40 focus-within:bg-surface focus-within:shadow-[0_1px_2px_rgb(24_24_27/0.05)]";
  const badge = (i: number) => <Kbd>{busy && picked === i ? <Loader2 className="size-3 animate-spin" /> : i + 1}</Kbd>;
  const total = choices.length + 1;

  return (
    <section ref={root} tabIndex={-1} aria-labelledby={`${id}-q`} aria-describedby={`${id}-keys`} aria-busy={busy} onKeyDown={onKeyDown} className={PANEL}>
      {proposal ? (
        // Đề xuất: khung câu + 2 nút nằm trên cùng; nhãn "Cần làm rõ" + câu hỏi chỉ cho trình đọc màn hình.
        // Hiện thẳng proposal.interpretation (câu server dựng từ slot), không dùng message vì có thể là chuỗi chung.
        <div className="flex items-start gap-3 rounded-xl border border-brand-accent/30 bg-brand-accent/5 px-4 py-3.5 dark:border-brand-accent/40 dark:bg-brand-accent/10">
          <div className="flex min-w-0 flex-1 flex-col gap-3">
            <p id={`${id}-q`} className="text-base leading-relaxed font-semibold tracking-tight break-words text-ink">
              <span className="sr-only">Cần làm rõ. Mình hiểu câu hỏi như sau, đúng không? </span>
              {proposal.interpretation}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="brand" size="sm" data-confirm loading={busy && picked === CONFIRM} disabled={busy} onClick={confirm} aria-describedby={`${id}-q`}>
                {!(busy && picked === CONFIRM) && <Check className="size-3.5" aria-hidden />}
                Đúng
              </Button>
              <Button size="sm" disabled={busy} onClick={chatMore}>
                <MessageSquareText className="size-3.5" aria-hidden />
                Chat thêm
              </Button>
            </div>
          </div>
          <PanelClose busy={busy} onClose={close} />
        </div>
      ) : (
        <div className="flex items-start justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-1">
            <span className={cn(PANEL_EYEBROW, "text-accent")}>
              <span className="size-1.5 rounded-full bg-accent" aria-hidden />
              Cần làm rõ
            </span>
            <p id={`${id}-q`} className="text-base font-semibold tracking-tight break-words text-ink">
              {message}
            </p>
          </div>
          <PanelClose busy={busy} onClose={close} />
        </div>
      )}
      {proposal && choices.length > 0 && <span className={cn(PANEL_EYEBROW, "-mb-2 text-ink-muted")}>Hoặc chọn gợi ý</span>}
      {/* -m-1 p-1: chừa chỗ cho bóng ngoài của dòng đang focus, không bị vùng cuộn cắt. */}
      <ol className="-m-1 flex max-h-[45vh] flex-col gap-1 overflow-y-auto p-1">
        {choices.map((c, i) => (
          <li key={c}>
            <button type="button" data-row aria-disabled={busy} onClick={() => send(i)} className={cn(row, active)}>
              {badge(i)}
              <span className={cn("min-w-0 flex-1 break-words", proposal ? "text-ink-muted" : "font-medium")}>{c}</span>
              <CornerDownLeft className="size-3.5 shrink-0 text-ink-muted opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus:opacity-100" aria-hidden />
            </button>
          </li>
        ))}
        {/* Trả lời bằng chữ tự do ngoài các gợi ý */}
        <li>
          <label className={cn(row, active, "cursor-text py-1.5")}>
            {badge(choices.length)}
            <input
              ref={inputRef}
              data-row
              value={text}
              maxLength={QUESTION_MAX}
              readOnly={busy}
              placeholder={proposal ? "Nói rõ thêm…" : "Khác…"}
              aria-label={`Câu trả lời khác cho: ${message}`}
              aria-invalid={!!inputError}
              aria-describedby={inputError ? `${id}-err` : undefined}
              onChange={(e) => {
                setText(e.target.value);
                setInputError(null);
              }}
              className="h-8 min-w-0 flex-1 bg-transparent font-medium outline-none placeholder:font-normal placeholder:text-ink-muted"
            />
            {text.trim() && (
              <button type="button" aria-label="Gửi câu trả lời" title="Gửi (Enter)" aria-disabled={busy} onClick={() => send(choices.length)} className={cn("inline-flex size-7 shrink-0 items-center justify-center rounded-md text-accent hover:bg-accent-soft", focusRing)}>
                <CornerDownLeft className="size-3.5" aria-hidden />
              </button>
            )}
          </label>
          {inputError && (
            <p id={`${id}-err`} role="alert" className="px-3 pt-1 text-xs text-ink-danger">
              {inputError}
            </p>
          )}
        </li>
      </ol>
      {/* Phím tắt vẫn chạy, chỉ đọc cho trình đọc màn hình (không hiện). */}
      <p id={`${id}-keys`} className="sr-only">
        {proposal && "Nút Đúng để xác nhận cách hiểu, Chat thêm để gõ câu trả lời khác. "}
        Phím 1 đến {Math.min(total, 9)} để chọn nhanh, mũi tên lên xuống rồi Enter để xác nhận, Esc để sửa lại câu hỏi.
      </p>
    </section>
  );
}

