"use client";
/**
 * Màn chờ trước khi vào /manager, /analyst (tải code, đợi backend, tự đăng nhập). Trước đây chỗ này không vẽ gì nên lộ nền xanh navy
 * của UI cũ, trông như app bị xoá (Khuê 2026-12-25). Nền = đúng nền của màn sắp hiện, kể cả khi đang chọn bảng màu thứ hai.
 */
import { useLayoutEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import s from "./opening.module.css";

const THEME_KEYS = { manager: "mq.manager.inverted", analyst: "mq.analyst.light" };

export function Opening({ text = "Opening…" }: { text?: string }) {
  const role = usePathname().startsWith("/analyst") ? "analyst" : "manager";
  const ref = useRef<HTMLElement>(null);
  const key = THEME_KEYS[role];
  useLayoutEffect(() => {
    if (ref.current) ref.current.dataset.second = localStorage.getItem(key) ?? "0";
  }, [key]);
  return (
    <main ref={ref} className={s.opening} data-role={role} suppressHydrationWarning>
      {/* HTML tới trước React: đặt bảng màu ngay để không nháy sáng / tối. */}
      <script dangerouslySetInnerHTML={{ __html: `try{document.currentScript.parentElement.dataset.second=localStorage.getItem("${key}")||"0"}catch(e){}` }} />
      <p className={s.name}>MeshQuery</p>
      <p role="status">{text}</p>
    </main>
  );
}
