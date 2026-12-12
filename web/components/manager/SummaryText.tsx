"use client";
import { Fragment, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { ReportReader } from "@/hooks/useReportReader";
import { cn } from "@/lib/cn";
import { formatSummaryMoney } from "@/lib/format";

/**
 * Đoạn "Lời diễn giải" chia theo câu của bộ đọc: tô câu đang đọc, bấm một câu để nghe từ câu đó.
 *
 * Tìm các câu trong văn bản gốc để giữ căn chỉnh với bộ đọc. Chỉ định dạng số tiền khi hiển thị.
 *
 * - Tô câu `reader.index` khi đang đọc / tạm dừng / đang tạo giọng (nền mềm bo góc bằng box-shadow: không đổi kích thước chữ,
 *   không xô dòng); `aria-current="true"`. Rảnh → không tô, trông như cũ.
 * - Câu đang đọc ra khỏi màn hình → cuộn tới (block "nearest"; "smooth", hoặc "auto" khi giảm chuyển động). Chỉ khi index đổi.
 * - Bấm / Enter / Space trên một câu → reader.play(câu đó). Bấm câu đang đọc: không làm gì. Chỉ khi đọc được (reader.ready).
 *   Bàn phím: roving tabindex — cả đoạn chỉ 1 điểm dừng Tab (câu đang đọc, hoặc câu đầu khi rảnh); mũi tên ←/→/↑/↓, Home/End
 *   chuyển giữa các câu.
 */
export function SummaryText({ text, reader, className, followActive = true }: {
  text: string;
  reader: ReportReader;
  className?: string;
  followActive?: boolean;
}) {
  const { summarySentences: sentences, index, status, ready } = reader;

  /** [chữ giữa, câu, chữ giữa, câu, …, chữ cuối]; null khi không ghép được. */
  const pieces = useMemo(() => {
    const out: { gap: string; sentence: string }[] = [];
    let cursor = 0;
    for (const s of sentences) {
      const at = text.indexOf(s, cursor);
      if (at < 0) return null;
      out.push({ gap: text.slice(cursor, at), sentence: s });
      cursor = at + s.length;
    }
    return { out, tail: text.slice(cursor) };
  }, [text, sentences]);

  const active = status !== "idle" && index >= 0 && index < sentences.length ? index : -1;
  const refs = useRef<(HTMLSpanElement | null)[]>([]);
  /** Câu đang giữ điểm dừng Tab khi người dùng di chuyển bằng mũi tên; null → theo câu đang đọc. */
  const [focusIdx, setFocusIdx] = useState<number | null>(null);
  const roving = focusIdx ?? Math.max(0, active);

  // Cuộn tới câu đang đọc khi nó ra khỏi màn hình (chỉ khi index đổi, không cuộn lúc tạm dừng / tiếp).
  useEffect(() => {
    if (active < 0 || !followActive) return;
    const el = refs.current[active];
    if (!el) return;
    const r = el.getBoundingClientRect();
    if (r.top >= 0 && r.bottom <= window.innerHeight) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [active, followActive]);

  if (!pieces) return <p className={className}>{formatSummaryMoney(text)}</p>;

  const interactive = ready && sentences.length > 0;
  const start = (i: number) => {
    if (i === active) return; // câu đang đọc: không làm gì
    reader.play(i);
  };
  const move = (to: number) => {
    const i = Math.min(sentences.length - 1, Math.max(0, to));
    setFocusIdx(i);
    refs.current[i]?.focus();
  };
  const onKey = (i: number) => (e: KeyboardEvent<HTMLSpanElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      start(i);
    } else if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      e.preventDefault();
      move(i + 1);
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      e.preventDefault();
      move(i - 1);
    } else if (e.key === "Home") {
      e.preventDefault();
      move(0);
    } else if (e.key === "End") {
      e.preventDefault();
      move(sentences.length - 1);
    }
  };

  return (
    <p
      className={className}
      // Rời cả đoạn → điểm dừng Tab quay về theo câu đang đọc.
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setFocusIdx(null)}
    >
      {pieces.out.map(({ gap, sentence }, i) => (
        <Fragment key={i}>
          {formatSummaryMoney(gap)}
          <span
            ref={(el) => {
              refs.current[i] = el;
            }}
            aria-current={i === active ? "true" : undefined}
            {...(interactive && {
              role: "button",
              tabIndex: i === roving ? 0 : -1,
              onClick: () => start(i),
              onKeyDown: onKey(i),
            })}
            className={cn(
              // Nền bằng box-shadow + box-decoration-clone: không đổi bề rộng chữ, câu xuống dòng vẫn tô liền từng dòng.
              "rounded-sm box-decoration-clone",
              i === active && "bg-report-line shadow-[0_0_0_2px_var(--color-report-line)]",
              interactive && "cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-report-title",
              interactive && i !== active && "hover:bg-report-chip hover:shadow-[0_0_0_2px_var(--color-report-chip)]",
            )}
          >
            {formatSummaryMoney(sentence)}
          </span>
        </Fragment>
      ))}
      {formatSummaryMoney(pieces.tail)}
    </p>
  );
}
