"use client";
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, CalendarDays, Check, ChevronDown, ChevronRight, ChevronsUp, Database, Flag, Info, Inbox, ListFilter, Loader2, RefreshCw, SendHorizontal, Sparkles, X } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useBottomBarHeight } from "@/hooks/useBottomBarHeight";
import type { ApiError, Grain, Priority, TicketStatus, TicketView } from "@/lib/contract";
import { QUESTION_MAX } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { useClarify, useCreateTicket } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import { reachedAnalyst, sortMine } from "@/lib/ticket-selectors";
import { TONE_CLASS, ticketBadge } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { flyTickets } from "@/lib/ticket-flight";
import { Banner, Button, EmptyState, Skeleton, Tooltip } from "@/components/ui";

/** Khoảng tối đa giữa 2 lần Enter để tính là "Enter 2 lần" → gửi. */
const DOUBLE_ENTER_MS = 500;
/** Số lượt làm rõ tối đa mỗi ticket (backend `MAX_CLARIFICATIONS`): lượt sau → 409. */
const MAX_CLARIFICATIONS = 3;
const UC03 ="Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?";

/**
 * Màn "Câu hỏi mới" (/ask): vừa khít chiều cao, không cuộn trang. Ô hỏi ở đáy (cách mép 16px), lời chào căn giữa phần
 * trống phía trên; màn thấp thì lời chào co lại / bị cắt (min-h-0) chứ ô hỏi luôn nằm trọn (shrink-0).
 * `?q=` điền sẵn câu hỏi (gợi ý từ màn "Ticket của tôi" khi chưa có ticket).
 */
export function ManagerAskScreen() {
  const [draft, setDraft] = useState("");
  const formRef = useBottomBarHeight<HTMLDivElement>();
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) setDraft(q);
    // Vào màn từ nút "Câu hỏi mới" → con trỏ ở ô hỏi luôn (trước do Sidebar focus sau router.push).
    document.getElementById("question")?.focus();
  }, []);
  return (
    <div className="hero-bg flex min-h-0 flex-1 flex-col overflow-hidden px-6 pt-6">
      <div className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col gap-8 [@media(max-height:680px)]:gap-5">
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="my-auto shrink-0">
            <Hero />
          </div>
        </div>
        <div ref={formRef} className="shrink-0 pb-4">
          <TicketForm question={draft} setQuestion={setDraft} />
        </div>
      </div>
    </div>
  );
}

/** Màn "Ticket của tôi" (/tickets): chỉ danh sách ticket, ô hỏi ở màn /ask. */
export function ManagerTicketsScreen() {
  const router = useRouter();
  return (
    <div className="hero-bg scrollbar-none flex-1 overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 pt-10 pb-10">
        <MyTicketList onSuggest={(q) => router.push(`/ask?q=${encodeURIComponent(q)}`)} />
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
    <div className="flex flex-col items-center text-center">
      <span className="inline-flex size-16 items-center justify-center rounded-2xl [@media(max-height:760px)]:hidden border border-brand-400/40 bg-gradient-to-br from-brand-50 to-brand-400/35 text-brand-600 shadow-[0_8px_24px_rgb(42_157_143/0.18)]">
        <Sparkles className="size-7" aria-hidden />
      </span>
      <p className="mt-6 text-xs font-semibold tracking-[0.15em] text-brand-700 uppercase">Trợ lý dữ liệu doanh nghiệp</p>
      <h1 className="mt-3 text-4xl leading-tight font-bold tracking-tight text-fg sm:text-5xl">
        {hello}, {user?.label ?? "bạn"}.
        <span className="block text-fg-muted">Bạn muốn tìm hiểu điều gì?</span>
      </h1>
      <p className="mt-5 max-w-xl text-[15px] leading-7 text-fg-subtle [@media(max-height:680px)]:hidden">
        Đặt câu hỏi bằng ngôn ngữ tự nhiên. Đội Analyst duyệt kế hoạch truy vấn và kết quả trước khi câu trả lời tới bạn.
      </p>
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
  // Enter 2 lần liên tiếp để gửi (issue UI): lần Enter trước + vị trí con trỏ ngay sau dấu xuống dòng nó thêm.
  const lastEnter = useRef<{ at: number; caret: number } | null>(null);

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

  // `text`: Enter 2 lần gửi câu đã bỏ dòng trống vừa thêm (state `question` chưa kịp cập nhật).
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

  const pill = "inline-flex h-9 items-center gap-1.5 rounded-[var(--radius-md)] border border-border bg-canvas px-2.5 text-[13px] text-fg-subtle";
  // Ô chọn / ô nhập nằm trong <label> dạng pill: vòng focus vẽ lên cả pill (control bên trong để outline-none).
  const pillFocus = "focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/30";
  const btnFocus = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600";

  return (
    <div>
      {asking && (
        <div className="animate-question-up mb-3 rounded-[var(--radius-lg)] border border-border bg-surface px-5 py-3 shadow-[var(--shadow-card)]">
          <p className="line-clamp-3 text-[15px] leading-6 break-words text-fg" title={question}>
            <span className="sr-only">Câu hỏi vừa gửi: </span>
            {question}
          </p>
        </div>
      )}
      {/* Vòng focus của khung chỉ bật khi ô câu hỏi được focus (không bật khi focus pill / nút bên dưới). */}
      <div className="rounded-[var(--radius-lg)] border border-border bg-surface shadow-[var(--shadow-card)] has-[textarea:focus]:border-brand-600 has-[textarea:focus]:ring-2 has-[textarea:focus]:ring-brand-600/30">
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
        ) : (
          <>
            <label htmlFor="question" className="sr-only">
              Câu hỏi cho đội Analyst
            </label>
            <textarea
              id="question"
              value={question}
              rows={3}
              maxLength={QUESTION_MAX}
              disabled={create.isPending}
              placeholder={`Ví dụ: ${UC03}`}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                // Đang gõ dấu tiếng Việt (IME) → Enter thuộc bộ gõ, không tính.
                if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                if (e.key !== "Enter" || e.shiftKey || e.altKey || e.repeat) {
                  lastEnter.current = null; // phím khác / giữ phím → không còn là "Enter 2 lần liên tiếp"
                  return;
                }
                if (e.ctrlKey || e.metaKey) {
                  lastEnter.current = null;
                  if (canSend) submit();
                  return;
                }
                const el = e.currentTarget;
                const prev = lastEnter.current;
                const now = Date.now();
                // Lần 2 trong 500ms, con trỏ vẫn ngay sau dấu xuống dòng của lần 1 → bỏ dòng đó rồi gửi.
                if (prev && now - prev.at <= DOUBLE_ENTER_MS && el.selectionStart === prev.caret && el.value[prev.caret - 1] === "\n") {
                  const text = el.value.slice(0, prev.caret - 1) + el.value.slice(prev.caret);
                  if (text.trim() && !periodErr && !create.isPending) {
                    e.preventDefault();
                    lastEnter.current = null;
                    setQuestion(text);
                    submit(text);
                    return;
                  }
                }
                // Enter 1 lần: để trình duyệt xuống dòng như thường; nhớ vị trí con trỏ sau dấu xuống dòng.
                lastEnter.current = { at: now, caret: el.selectionStart + 1 };
              }}
              className="animate-fade-in block w-full resize-none rounded-t-[var(--radius-lg)] bg-transparent px-5 pt-4 pb-2 text-[15px] leading-6 text-fg outline-none placeholder:text-fg-muted disabled:opacity-60"
            />
          </>
        )}
        <div className={cn("flex flex-wrap items-center gap-2 px-4 pb-4", asking && "opacity-60")}>
          <label className={`${pill} ${pillFocus}`}>
            <Database className="size-3.5" aria-hidden />
            <span className="sr-only">Theo</span>
            <select value={grain} disabled={locked} onChange={(e) => setGrain(e.target.value as Grain)} className="bg-transparent outline-none">
              <option value="month">Theo tháng</option>
              <option value="week">Theo tuần</option>
            </select>
          </label>
          <label className={`${pill} ${pillFocus} ${periodErr ? "border-danger focus-within:border-danger focus-within:ring-danger/30" : ""}`}>
            <CalendarDays className="size-3.5" aria-hidden />
            <span className="sr-only">Kỳ (tùy chọn)</span>
            <input
              value={period}
              disabled={locked}
              onChange={(e) => setPeriod(e.target.value.trim())}
              placeholder={grain === "month" ? "Kỳ: 2026-10" : "Kỳ: 2026-W43"}
              aria-invalid={!!periodErr}
              aria-describedby={periodErr ? "period-error" : undefined}
              className="w-24 bg-transparent outline-none placeholder:text-fg-muted"
            />
          </label>
          <button
            type="button"
            aria-pressed={priority === "high"}
            disabled={locked}
            onClick={() => setPriority(priority === "high" ? "normal" : "high")}
            className={`${pill} ${btnFocus} ${priority === "high" ? "border-danger/40 bg-danger-soft text-danger" : "hover:bg-divider"}`}
          >
            <Flag className="size-3.5" aria-hidden />
            Ưu tiên cao
          </button>
          <div className="flex-1" />
          <span className="text-xs text-fg-muted tabular-nums">
            {question.length} / {QUESTION_MAX}
          </span>
          <button
            type="button"
            aria-label="Gửi ticket"
            title="Gửi ticket (Enter 2 lần hoặc Ctrl+Enter)"
            onClick={() => submit()}
            disabled={!canSend}
            className={`inline-flex size-10 items-center justify-center rounded-[var(--radius-md)] bg-primary text-primary-fg hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-40 ${btnFocus}`}
          >
            {create.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <SendHorizontal className="size-4" aria-hidden />}
          </button>
        </div>
      </div>
      {periodErr && (
        <p id="period-error" className="mt-2 text-xs text-danger">
          {periodErr}
        </p>
      )}
      {formError && (
        <div className="mt-3">
          <Banner tone="danger" title={formError.code === "rate_limited" ? "Đã hết lượt gọi AI hôm nay" : "Câu hỏi chưa hợp lệ"}>
            <p>{formError.message}</p>
            <p className="text-xs text-fg-subtle">Ticket chưa được tạo. Câu hỏi bạn đã gõ vẫn được giữ nguyên.</p>
          </Banner>
        </div>
      )}
      <p className="mt-4 flex items-center justify-center gap-1.5 text-xs text-fg-muted">
        <Info className="size-3.5" aria-hidden />
        {asking?.ticket.status === "unsupported" ? "Esc để sửa lại câu hỏi" : asking && limit ? "Enter hoặc Esc để tạo ticket mới" : asking ? "Phím số hoặc ↑ ↓ + Enter để chọn · Esc để sửa lại câu hỏi" : create.isPending ? "Đang lập kế hoạch truy vấn…" : "Câu hỏi được Analyst duyệt 2 lần (kế hoạch truy vấn, rồi kết quả) trước khi tới bạn."}
      </p>
    </div>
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

const fieldCls =
  "inline-flex h-9 items-center gap-1.5 rounded-[var(--radius-md)] border border-border bg-canvas px-2.5 text-[13px] text-fg-subtle focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/30";
const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600";

function MyTicketList({ onSuggest }: { onSuggest(q: string): void }) {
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
      <div className="mb-4 flex flex-wrap items-center gap-2 rounded-[var(--radius-lg)] border border-border bg-surface p-3 shadow-[var(--shadow-card)]">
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
        <button type="button" onClick={toggleSort} className={cn(fieldCls, "hover:bg-divider", focusRing)}>
          <SortIcon className="size-3.5" aria-hidden />
          {newestFirst ? "Mới nhất trước" : "Cũ nhất trước"}
        </button>
        <Tooltip content="Danh sách tự làm mới mỗi 10 giây">
          <Button size="sm" variant="ghost" aria-label="Làm mới" onClick={() => q.refetch()} loading={q.isFetching && !q.isLoading}>
            <RefreshCw className="size-3.5" aria-hidden />
          </Button>
        </Tooltip>
      </div>

      {/* Bảng */}
      {q.isError ? (
        <Banner tone="danger" title="Không tải được danh sách" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      ) : (
        <div className="overflow-hidden rounded-[var(--radius-lg)] border border-border bg-surface shadow-[var(--shadow-card)]">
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
                <thead className="border-b border-slate-300 bg-canvas text-left text-xs text-fg-subtle">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">
                      Câu hỏi / Ticket
                    </th>
                    <th scope="col" className="w-36 px-3 py-2.5 font-medium">
                      Trạng thái
                    </th>
                    <th scope="col" className="w-52 px-3 py-2.5 font-medium">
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
                <tbody className="divide-y divide-slate-300">
                  {items.map((v) => (
                    <MyTicketRow key={v.ticket.ticket_id} view={v} />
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

function MyTicketRow({ view }: { view: TicketView }) {
  const router = useRouter();
  const t = view.ticket;
  // Điều hướng giữ như cũ: chỉ ticket đã công bố có trang chi tiết.
  const href = t.status === "published" ? `/tickets/${t.ticket_id}` : null;
  const note = rowNote(view);
  const analyst = t.assigned_analyst || view.published_report?.approved_by;
  return (
    <tr
      id={`ticket-${t.ticket_id}`}
      // Cả hàng bấm được; bỏ qua khi bấm vào link / nút bên trong (link câu hỏi, chip chọn kỳ).
      onClick={href ? (e) => !(e.target as HTMLElement).closest("a,button") && router.push(href) : undefined}
      className={cn("animate-fade-in transition-colors hover:bg-canvas", href && "cursor-pointer")}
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
          <span className="inline-flex items-center gap-1 align-middle text-xs font-medium whitespace-nowrap text-danger">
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

/** Badge trạng thái (nền nhạt + chữ màu) — dùng chung cho bảng và dropdown lọc. */
function StatusPill({ status }: { status: TicketStatus }) {
  const b = ticketBadge(status, "manager");
  return (
    <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 align-middle text-xs font-medium whitespace-nowrap", TONE_CLASS[b.tone])}>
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
        className={cn(fieldCls, "hover:bg-divider")}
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

/** Hàng đầu của bảng nằm trong khung ô hỏi: tiêu đề + nút đóng. */
function PanelHead({ id, title, busy, onClose }: { id: string; title: string; busy?: boolean; onClose(): void }) {
  return (
    <div className="flex items-start gap-3 px-3 pt-1 pb-2">
      <p id={id} className="min-w-0 flex-1 text-[15px] leading-6 font-semibold break-words text-fg">
        {title}
      </p>
      <button
        type="button"
        aria-label="Đóng, sửa lại câu hỏi"
        title="Đóng (Esc)"
        aria-disabled={busy}
        onClick={onClose}
        className={cn("-mr-1 inline-flex size-7 shrink-0 items-center justify-center rounded-[var(--radius-sm)] text-fg-muted hover:bg-divider hover:text-fg", focusRing)}
      >
        <X className="size-4" aria-hidden />
      </button>
    </div>
  );
}

/** Đã làm rõ đủ lượt: message của backend + các câu đã trả lời; Enter / Esc / nút → điền sẵn vào ô hỏi để tạo ticket mới. */
function ClarifyLimit({ message, clarifications, onStartOver }: { message: string; clarifications: string[]; onStartOver(): void }) {
  const id = useId();
  return (
    <section
      role="alert"
      aria-labelledby={id}
      onKeyDown={(e) => e.key === "Escape" && onStartOver()}
      className="animate-fade-in px-2 py-3 outline-none"
    >
      <PanelHead id={id} title={message} onClose={onStartOver} />
      <div className="space-y-3 px-3 pb-1 text-sm leading-6 text-fg-subtle">
        {clarifications.length > 0 && (
          <div>
            <p>Bạn đã trả lời:</p>
            <ol className="max-h-[30vh] list-decimal overflow-y-auto pl-5 break-words text-fg">
              {clarifications.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ol>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Button autoFocus variant="primary" size="sm" onClick={onStartOver}>
            Tạo ticket mới
          </Button>
          <span className="text-xs">Câu hỏi gốc và các câu đã trả lời sẽ được điền sẵn để bạn sửa rồi gửi.</span>
        </div>
      </div>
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
      className="animate-fade-in px-2 py-3 outline-none"
    >
      <PanelHead id={id} title="Chưa trả lời được câu hỏi này" onClose={onClose} />
      <div id={`${id}-why`} className="max-h-[45vh] space-y-2 overflow-y-auto px-3 pb-2 text-sm leading-6 break-words text-fg-subtle">
        <p>{error?.message ?? "Câu hỏi nằm ngoài phạm vi hệ thống hỗ trợ."}</p>
        {!!error?.suggestions?.length && (
          <ul className="list-disc space-y-0.5 pl-5">
            {error.suggestions.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/**
 * Hỏi lại khi câu hỏi chưa đủ rõ: mỗi gợi ý một dòng đánh số, dòng cuối tự gõ. Phím số hoặc ↑ ↓ + Enter để chọn.
 * Nằm trong khung ô hỏi, thay phần gõ chữ; nút đóng hoặc Esc → về lại ô gõ.
 */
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
  const clarify = useClarify(view.ticket.ticket_id);
  const [picked, setPicked] = useState(-1); // dòng đang gửi; choices.length = câu tự gõ
  const [text, setText] = useState("");
  const [inputError, setInputError] = useState<string | null>(null);
  const root = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const id = useId();
  const busy = clarify.isPending;
  const close = () => !busy && onClose(); // đang gửi câu trả lời thì không đóng

  // Câu hỏi mới → focus dòng đầu tiên.
  useEffect(() => {
    root.current?.querySelector<HTMLElement>("[data-row]")?.focus();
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

  const row = cn(
    "group flex w-full items-center gap-3 rounded-[var(--radius-sm)] px-3 py-2 text-left text-sm text-fg transition-colors hover:bg-brand-50 focus-within:bg-brand-50",
    busy && "cursor-default",
  );
  const badge = (i: number) => (
    <span
      className="inline-flex size-6 shrink-0 items-center justify-center rounded-[var(--radius-sm)] bg-divider text-xs font-semibold text-fg-subtle group-focus-within:bg-brand-700 group-focus-within:text-white group-hover:bg-brand-700 group-hover:text-white group-focus:bg-brand-700 group-focus:text-white"
      aria-hidden
    >
      {busy && picked === i ? <Loader2 className="size-3.5 animate-spin" /> : i + 1}
    </span>
  );

  return (
    <section
      ref={root}
      tabIndex={-1}
      aria-labelledby={`${id}-q`}
      aria-busy={busy}
      onKeyDown={onKeyDown}
      className="animate-fade-in px-2 py-3 outline-none"
    >
      <PanelHead id={`${id}-q`} title={message} busy={busy} onClose={close} />
      <ol className="max-h-[45vh] space-y-0.5 overflow-y-auto">
        {choices.map((c, i) => (
          <li key={c}>
            <button type="button" data-row aria-disabled={busy} onClick={() => send(i)} className={cn(row, "focus:bg-brand-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600")}>
              {badge(i)}
              <span className="min-w-0 break-words">{c}</span>
            </button>
          </li>
        ))}
        {/* Trả lời bằng chữ tự do ngoài các gợi ý */}
        <li>
          <label className={cn(row, "cursor-text focus-within:outline-2 focus-within:-outline-offset-2 focus-within:outline-brand-600")}>
            {badge(choices.length)}
            <input
              ref={inputRef}
              data-row
              value={text}
              maxLength={QUESTION_MAX}
              readOnly={busy}
              placeholder="Khác…"
              aria-label={`Câu trả lời khác cho: ${message}`}
              aria-invalid={!!inputError}
              aria-describedby={inputError ? `${id}-err` : undefined}
              onChange={(e) => {
                setText(e.target.value);
                setInputError(null);
              }}
              className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-fg-subtle"
            />
            {text.trim() && (
              <button type="button" aria-label="Gửi câu trả lời" title="Gửi (Enter)" aria-disabled={busy} onClick={() => send(choices.length)} className={cn("inline-flex size-5 shrink-0 items-center justify-center rounded-sm text-brand-700 hover:text-fg", focusRing)}>
                <SendHorizontal className="size-4" aria-hidden />
              </button>
            )}
          </label>
          {inputError && (
            <p id={`${id}-err`} role="alert" className="px-3 pt-1 text-xs text-danger">
              {inputError}
            </p>
          )}
        </li>
      </ol>
    </section>
  );
}
