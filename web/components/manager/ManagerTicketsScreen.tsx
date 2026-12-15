"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUp, CalendarDays, ChevronDown, Database, Flag, Languages, Loader2, ShieldCheck } from "lucide-react";
import { useDemoUser } from "@/hooks/useDemoUser";
import type { ApiError, Grain, Priority, TicketView } from "@/lib/contract";
import { QUESTION_MAX } from "@/lib/contract";
import { useCreateTicket } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { toast } from "@/lib/toast";
import { reachedAnalyst } from "@/lib/ticket-selectors";
import { cn } from "@/lib/cn";
import { CURRENT_MODEL_LABEL, UNACCENTED_ACCURACY_DROP_PCT, looksUnaccented } from "@/lib/diacritics";
import { Banner } from "@/components/ui";
import { DevPanelButton } from "@/components/shell/DevPanel";
import { UC03 } from "./ticketStyles";
import { ClarifyLimit, UnsupportedNotice, ClarifyChoices } from "./ClarifyPanel";
import { MyTicketList } from "./MyTicketList";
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
        {/* Known limitation #1: câu không dấu → model đọc sai kênh / kỳ nhiều hơn. Nhắc thẳng, không chặn gửi. */}
        {!locked && looksUnaccented(question) && (
          <p role="status" className="flex items-start gap-2 font-semibold text-warning">
            <Languages className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            Câu KHÔNG DẤU làm độ chính xác giảm ~{UNACCENTED_ACCURACY_DROP_PCT}% với model hiện tại ({CURRENT_MODEL_LABEL}). Hãy gõ tiếng
            Việt có dấu để kết quả chính xác.
          </p>
        )}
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
