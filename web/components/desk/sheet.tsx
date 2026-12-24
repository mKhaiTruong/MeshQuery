"use client";
/** Màn che + tờ giấy lớn trượt từ dưới lên (/board "CHECK SQL ^"): SQL, bảng thô, sửa lời. Bấm ra ngoài hoặc Esc thì cất. */
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import s from "./desk.module.css";

export const CLOSE_MS = 260; // = veilOut / sheetOut trong desk.module.css

export function Veil({ label, onClose, onClosing, children }: { label: string; onClose: () => void; onClosing?: () => void; children: ReactNode | ((close: () => void) => ReactNode) }) {
  const reduced = useReducedMotion();
  const [closing, setClosing] = useState(false);
  const latest = useRef({ onClose, onClosing });
  latest.current = { onClose, onClosing };
  const close = useCallback(() => {
    if (reduced) return latest.current.onClose();
    setClosing(true);
  }, [reduced]);
  useEffect(() => {
    if (!closing) return;
    latest.current.onClosing?.();
    const t = setTimeout(() => latest.current.onClose(), CLOSE_MS);
    return () => clearTimeout(t);
  }, [closing]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close]);
  // Vào <main> của bàn: phủ được cả rèm thẻ mà vẫn còn biến màu.
  return createPortal(
    <div className={s.veil} data-closing={closing || undefined} role="dialog" aria-modal aria-label={label} onClick={(e) => e.target === e.currentTarget && close()}>
      {typeof children === "function" ? children(close) : children}
    </div>,
    document.querySelector("main") ?? document.body,
  );
}

export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <Veil label={title} onClose={onClose}>
      {(close) => (
        <div className={s.sheet}>
          <header className={s.sheetHead}>
            <h2>{title}</h2>
            <button type="button" aria-label="Close" onClick={close}>
              <X size={20} />
            </button>
          </header>
          <div className={s.sheetBody}>{children}</div>
        </div>
      )}
    </Veil>
  );
}

/** SQL tô màu nhẹ: chú thích, chuỗi, tham số, từ khoá. Có `values` thì ghi giá trị thật ngay sau tham số. */
const TOKEN =
  /(--[^\n]*)|('[^']*')|((?<!:):[a-z_]+)|\b(SELECT|FROM|LEFT JOIN|JOIN|ON|WHERE|AND|OR|GROUP BY|ORDER BY|HAVING|LIMIT|AS|CASE|WHEN|THEN|ELSE|END|IS|IN|NOT|NULL|ANY|ALL|CAST|COALESCE|INTERVAL|SUM|COUNT|AVG)\b/g;
const KIND = ["", "comment", "string", "param", "key"];
export function SqlText({ sql, values = {} }: { sql: string; values?: Record<string, string> }) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of sql.matchAll(TOKEN)) {
    out.push(sql.slice(last, m.index));
    out.push(
      <span key={m.index} data-tk={KIND[m.findIndex((x, i) => i > 0 && x !== undefined)]}>
        {m[0]}
      </span>,
    );
    if (values[m[0]]) out.push(<i key={`v${m.index}`}>{values[m[0]]}</i>);
    last = m.index + m[0].length;
  }
  out.push(sql.slice(last));
  return <Fragment>{out}</Fragment>;
}
