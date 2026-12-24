"use client";
/** Phần khung dùng chung: đổi bảng màu (/manager: Invert Color, /analyst: Light / Dark) và đồng hồ thu nhỏ đầu cột trái của /manager. */
import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { waveSwap } from "./wave";

const INVERT_KEY = "mq.manager.inverted";
const OPEN_CLOCK_PX = 0.96 * 220; // 96% của cột OPEN (orbit.module.css: flex-basis 220px)

/** Bật / tắt bảng màu thứ hai của trang; nhớ trong localStorage theo `key` (đọc sau mount → khỏi lệch hydrate).
 *  Đổi màu = làn sóng từ góc trái dưới (chỗ nút) lên phải trên (wave.ts); `fire(next)` = true thì mép sóng là lửa. */
export function useInvert(key = INVERT_KEY, fire?: (next: boolean) => boolean): [boolean, () => void] {
  const reduced = useReducedMotion();
  const [inverted, setInverted] = useState(false);
  useEffect(() => setInverted(localStorage.getItem(key) === "1"), [key]);
  const toggle = () => {
    const next = !inverted;
    localStorage.setItem(key, next ? "1" : "0");
    waveSwap(() => setInverted(next), reduced, fire?.(next));
  };
  return [inverted, toggle];
}

/** Đồng hồ thu nhỏ khi OPEN bằng transform (không đổi layout, xem .clockWrap): tỉ lệ = bề rộng cột OPEN / bề rộng thật. */
export function useClockFit() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const fit = () => el.style.setProperty("--clock-open-scale", (OPEN_CLOCK_PX / el.offsetWidth).toFixed(4));
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);
  return ref;
}
