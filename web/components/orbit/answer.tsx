"use client";
/**
 * Trả lời khi app hỏi lại (ticket "Waiting for you"), dùng ở trang ticket (ticket.tsx, mở từ History) và trong chat (dưới câu hỏi lại).
 * Bấm 1 gợi ý, hoặc tự gõ. App đề xuất cách hiểu ("Ý bạn là…?") → có thêm nút Yes. Câu app hỏi do nơi gọi hiện.
 * Trả lời xong: useClarify ghi ticket mới vào cache → nơi gọi tự đổi trạng thái; vẫn chưa rõ → app hỏi tiếp, gợi ý mới.
 */
import { useState, type FormEvent } from "react";
import { ArrowUp } from "lucide-react";
import { MAX_CLARIFICATIONS } from "@/components/manager/ticketStyles";
import { useClarify } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { askBack, english, weekDates } from "@/lib/ask-back";
import { FEEDBACK_MAX, type ClarificationAnswer, type TicketView } from "@/lib/contract";
import s from "./answer.module.css";

export function Answer({ view }: { view: TicketView }) {
  const clarify = useClarify(view.ticket.ticket_id);
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string | null>(null); // nút đang gửi
  const [error, setError] = useState<{ text: string; soft?: boolean } | null>(null);
  const busy = clarify.isPending;
  const answered = view.clarifications?.length ?? 0;
  const left = MAX_CLARIFICATIONS - answered;
  const { ask, chips } = askBack(view.error);
  const buttons = chips.length > 0 || !!view.error?.proposal;

  const send = (body: ClarificationAnswer, label: string) => {
    if (busy) return;
    setPicked(label);
    setError(null);
    clarify
      .mutateAsync(body)
      .then(() => setText(""))
      .catch((e: unknown) => {
        const api = e instanceof ApiRequestError ? e : null;
        setError({ text: english(api?.message) ?? "Your answer didn’t go through. Try again.", soft: api?.isBusy });
      })
      .finally(() => setPicked(null));
  };
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const choice = text.trim();
    if (choice) send({ choice }, "");
  };

  if (left <= 0) return <p className={s.note}>No answers left for this one. Ask it again as a new question.</p>;
  return (
    <div className={s.answer} aria-busy={busy}>
      <div className={s.row}>
        {view.error?.proposal && (
          <button type="button" className={s.pill} data-main data-picked={picked === "Yes"} disabled={busy} onClick={() => send({ confirm: true }, "Yes")}>
            Yes
          </button>
        )}
        {chips.map((x) => (
          <button key={x} type="button" className={s.pill} data-picked={picked === x} disabled={busy} onClick={() => send({ choice: x }, x)}>
            {x}
            {weekDates(x) && <span className={s.days}> {weekDates(x)}</span>}
          </button>
        ))}
        <form className={s.own} onSubmit={onSubmit}>
          <input
            value={text}
            maxLength={FEEDBACK_MAX}
            readOnly={busy}
            placeholder={buttons ? "Something else…" : "Your answer…"}
            aria-label={`Your answer to: ${ask ?? view.ticket.question}`}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" aria-label="Send answer" disabled={!text.trim() || busy}>
            <ArrowUp size={16} strokeWidth={2.4} />
          </button>
        </form>
      </div>
      {error ? (
        <p className={s.note} role="alert" data-error={!error.soft || undefined}>
          {error.text}
        </p>
      ) : (
        answered > 0 && <p className={s.note}>{left === 1 ? "Last answer before this question closes." : `${left} answers left.`}</p>
      )}
    </div>
  );
}
