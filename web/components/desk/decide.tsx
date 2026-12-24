"use client";
/**
 * Thanh quyết định ở đáy bàn, dùng chung Gate 1 và Gate 2: Reject · Ask for changes · nút duyệt. `mode` = nút nên bấm lúc này
 * phóng to, nút kia lùi lại (/board). Bấm 2 nút đầu thì thanh đổi thành ô gõ (Gate 1 có câu mẫu). Lỗi của backend (góp ý chưa rõ, sai số…) hiện ngay trên thanh, chữ đã gõ vẫn còn.
 */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useReloadTicket } from "@/hooks/mutations";
import { ApiRequestError } from "@/lib/api-error";
import { english } from "@/lib/ask-back";
import { FEEDBACK_MAX, type DecisionAction, type TicketView } from "@/lib/contract";
import s from "./desk.module.css";

export type Asking = "revise" | "reject" | null;

/** Gửi 1 quyết định: đang gửi nút nào, lỗi gì. 409 = ticket đã đổi ở nơi khác → tải bản mới nhất. */
export function useDecide(id: string, onDecided: (v: TicketView) => void) {
  const reload = useReloadTicket(id);
  const [busy, setBusy] = useState<DecisionAction | null>(null);
  const [error, setError] = useState<{ message: string; suggestions: string[]; soft?: boolean } | null>(null);
  const run = async (action: DecisionAction, call: () => Promise<TicketView>) => {
    if (busy) return;
    setBusy(action);
    setError(null);
    try {
      onDecided(await call());
    } catch (e) {
      const api = e instanceof ApiRequestError ? e : null;
      if (api?.status === 409) await reload();
      setError({ message: english(api?.message) ?? "That didn’t go through. Try again.", suggestions: api?.body.suggestions ?? [], soft: api?.isBusy || api?.isConflict });
    } finally {
      setBusy(null);
    }
  };
  return { busy, error, clear: () => setError(null), run };
}
export type Decide = ReturnType<typeof useDecide>;

export function DecisionBar({
  asking,
  setAsking,
  mode,
  approve,
  running,
  status,
  chips = [],
  canApprove,
  decide,
  onApprove,
  onSay,
}: {
  asking: Asking;
  setAsking: (a: Asking) => void;
  mode?: "go" | "back";
  /** Chữ trên nút duyệt; bỏ trống = không duyệt được ở trạng thái này. */
  approve?: string;
  /** Chữ thay cho nút duyệt trong lúc chờ. */
  running: string;
  status?: string;
  chips?: string[];
  canApprove: boolean;
  decide: Decide;
  onApprove: () => void;
  onSay: (action: "revise" | "reject", feedback: string) => void;
}) {
  const { busy, error, clear } = decide;
  const [text, setText] = useState("");
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (asking) box.current?.focus();
  }, [asking]);
  const cancel = () => {
    setAsking(null);
    clear();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (asking && text.trim()) onSay(asking, text.trim());
  };
  const offered = asking === "revise" ? [...new Set([...(error?.suggestions ?? []), ...chips])] : [];

  return (
    <footer className={s.bar} data-mode={asking ? undefined : mode} aria-busy={!!busy}>
      {error && (
        <p className={s.error} role="alert" data-soft={error.soft || undefined}>
          {error.message}
        </p>
      )}
      {asking ? (
        <form className={s.say} onSubmit={submit} onKeyDown={(e) => e.key === "Escape" && cancel()}>
          {offered.length > 0 && (
            <div className={s.chips}>
              {offered.map((x) => (
                <button key={x} type="button" className={s.chip} disabled={!!busy} onClick={() => setText(x)}>
                  {x}
                </button>
              ))}
            </div>
          )}
          <input
            ref={box}
            value={text}
            maxLength={FEEDBACK_MAX}
            readOnly={!!busy}
            placeholder={asking === "revise" ? "What should change?" : "Why? The Manager will read this."}
            aria-label={asking === "revise" ? "What should change?" : "Reason for rejecting"}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="button" className={s.quiet} disabled={!!busy} onClick={cancel}>
            Cancel
          </button>
          <button type="submit" className={s.act} disabled={!text.trim() || !!busy}>
            {busy ? "Sending…" : asking === "revise" ? "Send" : "Reject"}
          </button>
        </form>
      ) : (
        <>
          <p className={s.status}>{status}</p>
          <button type="button" className={s.quiet} disabled={!!busy} onClick={() => setAsking("reject")}>
            Reject
          </button>
          <button type="button" className={`${s.quiet} ${s.send}`} disabled={!!busy} onClick={() => setAsking("revise")}>
            Ask for changes
          </button>
          {approve && (
            <button type="button" className={s.act} disabled={!canApprove || !!busy} onClick={onApprove}>
              {busy === "approve" ? running : approve}
            </button>
          )}
        </>
      )}
    </footer>
  );
}
