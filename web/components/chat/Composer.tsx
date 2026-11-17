"use client";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Database, Lock, Send } from "lucide-react";
import { DOMAINS, type DomainId, type User } from "@/lib/contract";
import { cn } from "@/lib/cn";
import type { DomainChoice } from "@/hooks/useDomainSelection";

const ALL_DOMAINS = Object.keys(DOMAINS) as DomainId[];

export function DomainSelect({ user, value, onChange }: { user: User; value: DomainChoice; onChange(v: DomainChoice): void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const label = value === "all" ? "Tất cả nguồn được cấp" : DOMAINS[value].label;
  const Item = ({ v, text, disabled, hint }: { v: DomainChoice; text: string; disabled?: boolean; hint?: string }) => (
    <button
      type="button"
      role="option"
      aria-selected={value === v}
      aria-disabled={disabled}
      title={hint}
      onClick={() => {
        if (disabled) return;
        onChange(v);
        setOpen(false);
      }}
      className={cn(
        "flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm",
        disabled ? "cursor-not-allowed text-fg-muted" : "text-fg hover:bg-canvas",
      )}
    >
      {disabled ? <Lock className="size-3.5" aria-hidden /> : <Check className={cn("size-3.5 text-brand-600", value !== v && "invisible")} aria-hidden />}
      <span className="flex-1">{text}</span>
      {disabled && <span className="text-[11px]">chưa được cấp</span>}
    </button>
  );

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex h-8 items-center gap-2 rounded-[var(--radius-md)] bg-canvas px-3 text-xs font-medium text-fg-subtle hover:bg-divider"
      >
        <Database className="size-3.5" aria-hidden />
        {label}
        <ChevronDown className="size-3.5" aria-hidden />
      </button>
      {open && (
        <div role="listbox" className="absolute bottom-full left-0 z-30 mb-2 w-72 rounded-[var(--radius-lg)] border border-border bg-surface p-1.5 shadow-[var(--shadow-card)]">
          <Item v="all" text="Tất cả nguồn được cấp" />
          {ALL_DOMAINS.map((d) => {
            const allowed = user.allowed_domains.includes(d);
            return (
              <Item key={d} v={d} text={DOMAINS[d].label} disabled={!allowed} hint={allowed ? undefined : "Bạn chưa được cấp quyền domain này"} />
            );
          })}
        </div>
      )}
    </div>
  );
}

export function Composer({
  variant,
  user,
  domainChoice,
  onDomainChange,
  locked,
  lockHint,
  onSend,
}: {
  variant: "hero" | "docked";
  user: User;
  domainChoice: DomainChoice;
  onDomainChange(v: DomainChoice): void;
  locked: boolean;
  lockHint?: string;
  onSend(message: string): void;
}) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const canSend = !locked && text.trim().length > 0 && text.length <= 5000;

  const submit = () => {
    if (!canSend) return;
    onSend(text.trim());
    setText("");
  };

  useEffect(() => {
    if (!locked) ref.current?.focus();
  }, [locked]);

  return (
    <div
      className={cn(
        "rounded-[var(--radius-lg)] border bg-surface shadow-[var(--shadow-card)] transition-colors",
        locked ? "border-border bg-canvas" : "border-border focus-within:border-brand-400",
      )}
    >
      <textarea
        ref={ref}
        value={text}
        disabled={locked}
        rows={variant === "hero" ? 2 : 1}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder={locked ? lockHint : variant === "hero" ? "Ví dụ: So sánh doanh thu bán ô tô và gọi xe trong quý II…" : "Hỏi tiếp…"}
        aria-label="Câu hỏi"
        className="block w-full resize-none bg-transparent px-5 pt-4 pb-2 text-sm text-fg outline-none placeholder:text-fg-muted disabled:cursor-not-allowed"
      />
      <div className="flex items-center justify-between px-4 pb-3">
        <DomainSelect user={user} value={domainChoice} onChange={onDomainChange} />
        <button
          type="button"
          onClick={submit}
          disabled={!canSend}
          aria-label="Gửi câu hỏi"
          className="grid size-9 place-items-center rounded-[var(--radius-md)] bg-primary text-white transition-opacity disabled:opacity-30"
        >
          <Send className="size-4" />
        </button>
      </div>
    </div>
  );
}
