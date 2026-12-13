"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { ArrowDown, ArrowUp, Check, CircleSlash, CornerDownLeft, Loader2, MessageSquareText, X } from "lucide-react";
import type { ApiError, TicketView } from "@/lib/contract";
import { QUESTION_MAX } from "@/lib/contract";
import { useClarify } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui";
import { MAX_CLARIFICATIONS, focusRing } from "./ticketStyles";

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
export function ClarifyLimit({ message, clarifications, onStartOver }: { message: string; clarifications: string[]; onStartOver(): void }) {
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
export function UnsupportedNotice({ error, onClose }: { error?: ApiError | null; onClose(): void }) {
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

export function ClarifyChoices({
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

