"use client";
/** Phần khung của /manager: Invert Color và đồng hồ thu nhỏ đầu cột trái (/analyst luôn tối, không đồng hồ). */
import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { waveSwap } from "./wave";

const INVERT_KEY = "mq.manager.inverted";
const OPEN_CLOCK_PX = 0.96 * 220; // 96% của cột OPEN (orbit.module.css: flex-basis 220px)

/** Invert Color: bảng màu tối cho cả 2 khung; nhớ trong localStorage (đọc sau mount → khỏi lệch hydrate).
 *  Đổi màu = làn sóng từ góc trái dưới (chỗ nút) lên phải trên (wave.ts). */
export function useInvert(): [boolean, () => void] {
  const reduced = useReducedMotion();
  const [inverted, setInverted] = useState(false);
  useEffect(() => setInverted(localStorage.getItem(INVERT_KEY) === "1"), []);
  const toggle = () => {
    const next = !inverted;
    localStorage.setItem(INVERT_KEY, next ? "1" : "0");
    waveSwap(() => setInverted(next), reduced);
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
