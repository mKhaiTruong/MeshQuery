"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarDays, ChevronRight, Database, Flag, Info, Inbox, Loader2, RefreshCw, SendHorizontal, Sparkles } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import type { ApiError, Grain, Priority, TicketStatus, TicketView } from "@/lib/contract";
import { QUESTION_MAX } from "@/lib/contract";
import { useTickets } from "@/hooks/tickets";
import { useClarify, useCreateTicket } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { toast } from "@/lib/toast";
import { sortMine } from "@/lib/ticket-selectors";
import { formatDateTime } from "@/lib/format";
import { ticketBadge } from "@/lib/copy";
import { Banner, Button, Card, Chip, EmptyState, Skeleton, Tooltip } from "@/components/ui";
import { TicketStatusBadge } from "@/components/shell/TicketStatusBadge";

const UC03 = "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?";

export function ManagerTicketsScreen() {
  const [draft, setDraft] = useState("");
  return (
    <div className="hero-bg flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-10 px-6 pt-12 pb-10">
        <Hero />
        <TicketForm question={draft} setQuestion={setDraft} />
        <MyTicketList onSuggest={setDraft} />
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
      <span className="inline-flex size-16 items-center justify-center rounded-2xl border border-brand-400/40 bg-gradient-to-br from-brand-50 to-brand-400/35 text-brand-600 shadow-[0_8px_24px_rgb(42_157_143/0.18)]">
        <Sparkles className="size-7" aria-hidden />
      </span>
      <p className="mt-6 text-xs font-semibold tracking-[0.15em] text-brand-700 uppercase">Trợ lý dữ liệu doanh nghiệp</p>
      <h1 className="mt-3 text-4xl leading-tight font-bold tracking-tight text-fg sm:text-5xl">
        {hello}, {user?.label ?? "bạn"}.
        <span className="block text-fg-muted">Bạn muốn tìm hiểu điều gì?</span>
      </h1>
      <p className="mt-5 max-w-xl text-[15px] leading-7 text-fg-subtle">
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

  const re = grain === "month" ? /^\d{4}-(0[1-9]|1[0-2])$/ : /^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/;
  const periodErr = period && !re.test(period) ? `Định dạng ${grain === "month" ? "YYYY-MM (vd 2026-10)" : "YYYY-Www (vd 2026-W43)"}` : null;
  const canSend = question.trim().length > 0 && !periodErr && !create.isPending;

  const submit = () => {
    setFormError(null);
    create.mutate(
      { question: question.trim(), grain, period_hint: period || null, priority },
      {
        onSuccess: () => {
          setQuestion("");
          setPeriod("");
          setPriority("normal");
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
      {/* Vòng focus của khung chỉ bật khi ô câu hỏi được focus (không bật khi focus pill / nút bên dưới). */}
      <div className="rounded-[var(--radius-lg)] border border-border bg-surface shadow-[var(--shadow-card)] has-[textarea:focus]:border-brand-600 has-[textarea:focus]:ring-2 has-[textarea:focus]:ring-brand-600/30">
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
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && canSend) submit();
          }}
          className="block w-full resize-none rounded-t-[var(--radius-lg)] bg-transparent px-5 pt-4 pb-2 text-[15px] leading-6 text-fg outline-none placeholder:text-fg-muted disabled:opacity-60"
        />
        <div className="flex flex-wrap items-center gap-2 px-4 pb-4">
          <label className={`${pill} ${pillFocus}`}>
            <Database className="size-3.5" aria-hidden />
            <span className="sr-only">Theo</span>
            <select value={grain} disabled={create.isPending} onChange={(e) => setGrain(e.target.value as Grain)} className="bg-transparent outline-none">
              <option value="month">Theo tháng</option>
              <option value="week">Theo tuần</option>
            </select>
          </label>
          <label className={`${pill} ${pillFocus} ${periodErr ? "border-danger focus-within:border-danger focus-within:ring-danger/30" : ""}`}>
            <CalendarDays className="size-3.5" aria-hidden />
            <span className="sr-only">Kỳ (tùy chọn)</span>
            <input
              value={period}
              disabled={create.isPending}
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
            disabled={create.isPending}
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
            title="Gửi ticket (Ctrl+Enter)"
            onClick={submit}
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
      <p className="mt-3 flex items-center justify-center gap-1.5 text-xs text-fg-muted">
        <Info className="size-3.5" aria-hidden />
        {create.isPending ? "Đang lập kế hoạch truy vấn…" : "Câu hỏi được Analyst duyệt 2 lần (kế hoạch truy vấn, rồi kết quả) trước khi tới bạn."}
      </p>
    </div>
  );
}

/* ───────────── Danh sách "Ticket của tôi" ───────────── */

function MyTicketList({ onSuggest }: { onSuggest(q: string): void }) {
  const q = useTickets();
  const [filter, setFilter] = useState<TicketStatus | "all">("all");
  const items = sortMine(q.data ?? []).filter((v) => filter === "all" || v.ticket.status === filter);

  return (
    <section>
      <div className="mb-3 flex items-center gap-3">
        <h2 className="text-base font-semibold">Ticket của tôi</h2>
        <div className="flex-1" />
        <Tooltip content="Danh sách tự làm mới mỗi 10 giây">
          <Button size="sm" variant="ghost" aria-label="Làm mới" onClick={() => q.refetch()} loading={q.isFetching && !q.isLoading}>
            <RefreshCw className="size-3.5" aria-hidden />
          </Button>
        </Tooltip>
        <select
          aria-label="Lọc trạng thái"
          value={filter}
          onChange={(e) => setFilter(e.target.value as TicketStatus | "all")}
          className="h-8 rounded-md border border-border bg-surface px-2 text-sm outline-none focus-visible:border-brand-600 focus-visible:ring-2 focus-visible:ring-brand-600/30"
        >
          <option value="all">Tất cả trạng thái</option>
          {(["needs_clarification", "awaiting_plan_approval", "awaiting_report_review", "published", "rejected", "unsupported", "failed"] as TicketStatus[]).map(
            (s) => (
              <option key={s} value={s}>
                {ticketBadge(s, "manager").label}
              </option>
            ),
          )}
        </select>
      </div>

      {q.isLoading ? (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      ) : q.isError ? (
        <Banner tone="danger" title="Không tải được danh sách" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState icon={<Inbox className="size-8" />} title={filter === "all" ? "Bạn chưa gửi câu hỏi nào." : "Không có ticket ở trạng thái này."}>
            {filter === "all" && (
              <button
                type="button"
                className="rounded-sm text-brand-700 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
                onClick={() => onSuggest(UC03)}
              >
                Thử: {UC03}
              </button>
            )}
          </EmptyState>
        </Card>
      ) : (
        <ul className="divide-y divide-divider overflow-hidden rounded-[var(--radius-lg)] border border-border bg-surface">
          {items.map((v) => (
            <MyTicketRow key={v.ticket.ticket_id} view={v} />
          ))}
        </ul>
      )}
    </section>
  );
}

function MyTicketRow({ view }: { view: TicketView }) {
  const t = view.ticket;
  const head = (
    <div className="flex items-center gap-3">
      <span className="min-w-0 flex-1 truncate text-sm font-medium" title={t.question}>
        {t.question}
      </span>
      <span className="shrink-0 text-xs text-fg-muted tabular-nums">{formatDateTime(t.created_at)}</span>
      <TicketStatusBadge status={t.status} role="manager" priority={t.priority} />
      {t.status === "published" && <ChevronRight className="size-4 text-fg-muted" aria-hidden />}
    </div>
  );
  return (
    <li className="animate-fade-in">
      {t.status === "published" ? (
        <Link
          href={`/tickets/${t.ticket_id}`}
          className="block px-4 py-3 hover:bg-canvas focus-visible:bg-canvas focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600"
        >
          {head}
        </Link>
      ) : (
        <div className="px-4 py-3">
          {head}
          <RowDetail view={view} />
        </div>
      )}
    </li>
  );
}

function RowDetail({ view }: { view: TicketView }) {
  const t = view.ticket;
  if (t.status === "needs_clarification" && view.error) return <ClarificationChips ticketId={t.ticket_id} message={view.error.message} choices={view.error.suggestions ?? []} />;
  if (t.status === "rejected") return <p className="mt-1 text-sm text-fg-subtle">Lý do: {t.feedback}</p>;
  if (t.status === "unsupported") return <p className="mt-1 text-sm text-fg-subtle">{view.error?.message ?? "Câu hỏi chưa được hỗ trợ."}</p>;
  if (t.status === "failed") return <p className="mt-1 text-sm text-fg-subtle">Analyst đang xử lý lỗi, bạn chưa cần làm gì.</p>;
  return null;
}

function ClarificationChips({ ticketId, message, choices }: { ticketId: string; message: string; choices: string[] }) {
  const clarify = useClarify(ticketId);
  const [picked, setPicked] = useState<string | null>(null);
  return (
    <div className="mt-2 rounded-[var(--radius-md)] border border-st-clarify/30 bg-st-clarify-soft px-3 py-2.5">
      <p className="text-sm font-medium">? {message}</p>
      <div role="group" aria-label={message} className="mt-2 flex flex-wrap gap-2">
        {choices.map((c) => (
          <Chip
            key={c}
            loading={clarify.isPending && picked === c}
            disabled={clarify.isPending && picked !== c}
            onClick={() => {
              setPicked(c);
              clarify.mutate(
                { choice: c },
                {
                  onError: (e) => {
                    if (e instanceof ApiRequestError && e.status === 409) toast("Ticket đã được cập nhật", "info");
                    else toast(e instanceof ApiRequestError ? e.message : "Đã có lỗi hệ thống", "danger");
                  },
                },
              );
            }}
          >
            {c}
          </Chip>
        ))}
      </div>
    </div>
  );
}
