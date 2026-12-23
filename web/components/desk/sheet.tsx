"use client";
/** Tờ giấy phủ lên bàn để đọc SQL / bảng thô / sửa lời. Bấm ra ngoài hoặc Esc để cất. */
import { useEffect, type ReactNode } from "react";
import s from "./desk.module.css";

export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className={s.scrim} onClick={onClose}>
      <div className={s.sheet} role="dialog" aria-modal aria-label={title} onClick={(e) => e.stopPropagation()}>
        <header className={s.sheetHead}>
          <h2>{title}</h2>
          <button type="button" className={s.quiet} onClick={onClose}>
            Close
          </button>
        </header>
        <div className={s.sheetBody}>{children}</div>
      </div>
    </div>
  );
}
