"use client";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { useRouter } from "next/navigation";
import { Search } from "lucide-react";
import type { TicketView } from "@/lib/contract";
import { formatDateTime, normalizeVi } from "@/lib/format";
import { cn } from "@/lib/cn";

/** Chuỗi đã bỏ dấu + chỉ số ký tự gốc của từng ký tự → tô đậm đúng đoạn trong câu gốc (có dấu). */
function fold(s: string) {
  let norm = "";
  const at: number[] = [];
  for (let i = 0; i < s.length; i++) {
    for (const ch of normalizeVi(s[i])) {
      norm += ch;
      at.push(i);
    }
  }
  return { norm, at };
}

type Hit = { view: TicketView; rank: number; start: number; end: number };

const time = (v: TicketView) => Date.parse(v.ticket.updated_at || v.ticket.created_at) || 0;

/**
 * Gợi ý theo câu hỏi: khớp ở đầu câu → đầu một từ → giữa từ; cùng hạng thì mới nhất trước.
 * So khớp không phân biệt hoa thường / dấu (normalizeVi).
 */
function suggest(tickets: TicketView[], query: string): Hit[] {
  const term = normalizeVi(query.trim());
  if (!term) return [];
  const hits: Hit[] = [];
  for (const view of tickets) {
    const q = view.ticket.question;
    const { norm, at } = fold(q);
    const pos = norm.indexOf(term);
    if (pos < 0) continue;
    const rank = pos === 0 ? 0 : /[\s(“"'.,:;/-]/.test(norm[pos - 1]) ? 1 : 2;
    hits.push({ view, rank, start: at[pos], end: at[pos + term.length - 1] + 1 });
  }
  return hits.sort((a, b) => a.rank - b.rank || time(b.view) - time(a.view));
}

/**
 * Ô "Tìm ticket…" của hàng đợi Analyst kèm dropdown gợi ý tức thì (combobox + listbox).
 * Gõ → gợi ý ngay; ↑/↓ chọn, Enter mở, Esc đóng (Esc lần nữa xoá ô); bấm gợi ý → mở ticket, xoá ô tìm.
 * Danh sách nhóm bên dưới vẫn lọc theo `value` như cũ (nơi gọi lo). `trailing`: nút xoá / làm mới trong ô.
 */
export function QueueSearch({
  value,
  onChange,
  tickets,
  dotOf,
  trailing,
  inputRef,
}: {
  value: string;
  onChange(v: string): void;
  tickets: TicketView[];
  /** Class chấm màu trạng thái của ticket (STATUS_DOT theo nhóm). */
  dotOf(v: TicketView): string | undefined;
  trailing?: ReactNode;
  /** Ô nhập, để nơi gọi focus (vd bấm icon kính lúp ở sidebar thu gọn). */
  inputRef?: Ref<HTMLInputElement>;
}) {
  const router = useRouter();
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const hits = useMemo(() => suggest(tickets, value), [tickets, value]);
  const show = open && value.trim() !== "";
  const optionId = (i: number) => `${id}-opt-${i}`;

  // Bấm ra ngoài → đóng.
  useEffect(() => {
    if (!show) return;
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [show]);
  // Dòng đang chọn luôn nằm trong vùng cuộn.
  useEffect(() => {
    if (show) document.getElementById(optionId(active))?.scrollIntoView({ block: "nearest" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, show]);

  const pick = (h: Hit) => {
    setOpen(false);
    onChange("");
    router.push(`/queue/${h.view.ticket.ticket_id}`);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      if (show) setOpen(false);
      else onChange("");
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!show) return setOpen(true);
      if (!hits.length) return;
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((a) => (a + step + hits.length) % hits.length);
      return;
    }
    if (e.key === "Enter" && show && hits[active]) {
      e.preventDefault();
      pick(hits[active]);
    }
  };

  return (
    <div ref={root} className="relative">
      <div className="flex h-9 items-center rounded-full border border-sidebar-line bg-sidebar-card pr-[3px] text-sidebar-muted focus-within:ring-1 focus-within:ring-sidebar-accent hover:border-sidebar-line-strong dark:border-white/15 dark:bg-transparent">
        <label className="flex h-full min-w-0 flex-1 items-center gap-2 pl-[11px]">
          <Search className="size-3.5 shrink-0" aria-hidden />
          <span className="sr-only">Tìm ticket hoặc người gửi</span>
          <input
            ref={inputRef}
            type="search"
            role="combobox"
            aria-expanded={show}
            aria-controls={show ? `${id}-list` : undefined}
            aria-autocomplete="list"
            aria-activedescendant={show && hits[active] ? optionId(active) : undefined}
            value={value}
            onChange={(e) => {
              onChange(e.target.value);
              setActive(0);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onKeyDown={onKeyDown}
            placeholder="Tìm ticket…"
            title="Tìm ticket hoặc người gửi"
            autoComplete="off"
            className="min-w-0 flex-1 bg-transparent text-[13px] text-sidebar-fg outline-none placeholder:text-sidebar-muted [&::-webkit-search-cancel-button]:hidden"
          />
        </label>
        {trailing}
      </div>

      {show && (
        <div className="animate-fade-in absolute inset-x-0 top-full z-40 mt-1.5 rounded-xl border border-sidebar-line bg-sidebar-card p-1.5 text-sidebar-fg shadow-[0_12px_32px_-8px_rgb(24_24_27/0.18)]">
          {hits.length ? (
            // ~8 dòng (36px) rồi cuộn.
            <ul id={`${id}-list`} role="listbox" aria-label="Gợi ý ticket" className="scrollbar-sidebar flex max-h-[18.5rem] flex-col gap-0.5 overflow-y-auto">
              {hits.map((h, i) => {
                const t = h.view.ticket;
                const q = t.question;
                const [hm, date] = formatDateTime(t.created_at).split(" ");
                return (
                  <li
                    key={t.ticket_id}
                    id={optionId(i)}
                    role="option"
                    aria-selected={i === active}
                    // Giữ focus ở ô tìm khi bấm.
                    onMouseDown={(e) => e.preventDefault()}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => pick(h)}
                    className={cn(
                      "flex h-9 shrink-0 cursor-pointer items-center gap-2 rounded-lg px-2 text-[13px] transition-colors",
                      i === active ? "bg-sidebar-hover" : "hover:bg-sidebar-hover",
                    )}
                  >
                    <span className={cn("size-2 shrink-0 rounded-full", dotOf(h.view))} aria-hidden />
                    <span className="text-fade min-w-0 flex-1 text-sidebar-muted">
                      {q.slice(0, h.start)}
                      <strong className="font-semibold text-sidebar-fg">{q.slice(h.start, h.end)}</strong>
                      {q.slice(h.end)}
                    </span>
                    <span className="shrink-0 text-[11px] text-sidebar-muted tabular-nums">
                      {hm}
                      {date && <span className="mx-1 opacity-60">·</span>}
                      {date}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p role="status" className="px-2 py-2 text-[13px] text-sidebar-muted">
              Không tìm thấy ticket
            </p>
          )}
        </div>
      )}
    </div>
  );
}
