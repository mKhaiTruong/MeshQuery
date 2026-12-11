"use client";
import { useEffect } from "react";
import { CircleHelp } from "lucide-react";
import { driver, type DriveStep } from "driver.js";
import "driver.js/dist/driver.css";
import "./tour.css";
import { useDemoUser } from "@/hooks/useDemoUser";
import { cn } from "@/lib/cn";
import { RailTooltip } from "@/components/shell/RailTooltip";
import { MAX_TOUR_STEPS, TOUR_STEPS, tourKey, type TourRole, type TourStep } from "./tour-steps";

/** Chờ màn chính vẽ xong (danh sách, ô hỏi) rồi mới tự chạy lần đầu. */
const AUTO_DELAY = 1200;
/** Sidebar hẹp hơn mức này = đang thu gọn → bỏ các bước nằm trong sidebar. */
const COLLAPSED_MAX = 120;

let active = false;
/** Tour đang mở (để phím tắt của màn khác nhường, vd phím K của "Nghe báo cáo"). */
export const isTourOpen = () => active;

/** Phần tử đang hiện thật (có kích thước, không bị ẩn) và không nằm trong sidebar thu gọn nếu bước cần sidebar mở. */
function visibleTarget(step: TourStep): Element | null {
  const el = document.querySelector(`[data-tour="${step.target}"]`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.width === 0 || r.height === 0 || el.closest("[hidden]")) return null;
  if (step.sidebar) {
    const aside = el.closest("aside");
    if (aside && aside.getBoundingClientRect().width < COLLAPSED_MAX) return null;
  }
  return el;
}

/** Chạy tour của vai `role` với các bước đang có trên màn. Không còn bước nào → không chạy (và không đánh dấu đã xem). */
export function startTour(role: TourRole) {
  if (active) return;
  // Bước có trên màn; nhóm thay thế chỉ lấy bước đầu; bước dự phòng chỉ bù khi bước chính chưa đủ MAX_TOUR_STEPS (giữ thứ tự khai báo).
  const seen = new Set<string>();
  const found = TOUR_STEPS[role].flatMap((s) => {
    if (s.group && seen.has(s.group)) return [];
    const el = visibleTarget(s);
    if (!el) return [];
    if (s.group) seen.add(s.group);
    return [{ s, el }];
  });
  let room = MAX_TOUR_STEPS - found.filter((f) => !f.s.fallback).length;
  const steps: DriveStep[] = found
    .filter((f) => !f.s.fallback || room-- > 0)
    .slice(0, MAX_TOUR_STEPS)
    .map(({ s, el }) => ({ element: el, popover: { title: s.title, description: s.description, side: s.side, align: "start" as const } }));
  if (!steps.length) return;

  const dark = document.documentElement.classList.contains("dark");
  active = true;
  // Phím tự xử lý (tắt allowKeyboardControl của driver.js để không có ← lùi bước): Esc đóng, → bước sau / Hoàn tất.
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape") tour.destroy();
    else if (e.key === "ArrowRight") {
      if (tour.isLastStep()) tour.destroy();
      else tour.moveNext();
    } else return;
    e.preventDefault();
  };
  const tour = driver({
    steps,
    animate: true,
    smoothScroll: true,
    allowKeyboardControl: false,
    overlayColor: "#020617",
    overlayOpacity: dark ? 0.62 : 0.42,
    stagePadding: 6,
    stageRadius: 12,
    popoverClass: "mq-tour",
    showProgress: true,
    progressText: "{{current}} / {{total}}",
    // Chỉ Bỏ qua + Tiếp theo (bước cuối: Hoàn tất); không có Quay lại.
    showButtons: ["next", "close"],
    nextBtnText: "Tiếp theo",
    doneBtnText: "Hoàn tất",
    onPopoverRender: (popover, { driver: d }) => {
      popover.closeButton.setAttribute("aria-label", "Đóng hướng dẫn");
      // Nút "Bỏ qua" (trừ bước cuối, khi đó nút chính đã là "Hoàn tất").
      if (d.isLastStep()) return;
      const skip = document.createElement("button");
      skip.type = "button";
      skip.className = "driver-popover-footer-btn mq-tour-skip";
      skip.textContent = "Bỏ qua";
      skip.addEventListener("click", () => d.destroy());
      popover.footerButtons.prepend(skip);
    },
    // Hoàn tất / Bỏ qua / Esc / bấm nền đều coi là đã xem.
    onDestroyed: () => {
      active = false;
      window.removeEventListener("keydown", onKey);
      try {
        localStorage.setItem(tourKey(role), "true");
      } catch {}
    },
  });
  window.addEventListener("keydown", onKey);
  tour.drive();
}

/**
 * Nút "?" (Hướng dẫn sử dụng) ở khối user của sidebar, cạnh nút sáng/tối: bấm để chạy lại tour.
 * Lần đầu đăng nhập vào màn chính (chưa có cờ trong localStorage theo vai) → tự chạy sau khi màn vẽ xong.
 */
export function TourButton({ collapsed }: { collapsed: boolean }) {
  const { user } = useDemoUser();
  const role: TourRole | null = user?.role === "manager" || user?.role === "analyst" ? user.role : null;

  useEffect(() => {
    if (!role) return;
    try {
      if (localStorage.getItem(tourKey(role)) === "true") return;
    } catch {
      return;
    }
    const t = window.setTimeout(() => startTour(role), AUTO_DELAY);
    return () => window.clearTimeout(t);
  }, [role]);

  if (!role) return null;
  const label = "Hướng dẫn sử dụng";
  return (
    <RailTooltip enabled={collapsed} label={label}>
      <button
        type="button"
        data-tour="tour-help"
        onClick={() => startTour(role)}
        aria-label={label}
        title={collapsed ? undefined : label}
        className={cn(
          "inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-sidebar-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg",
          "outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent",
        )}
      >
        <CircleHelp className="size-4" aria-hidden />
      </button>
    </RailTooltip>
  );
}
