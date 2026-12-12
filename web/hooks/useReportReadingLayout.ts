import { useLayoutEffect, useState, type RefObject } from "react";

type ReadingLayout = "normal" | "compact" | "footer-hidden";
type Bounds = { top: number; bottom: number };

export function nextReadingLayout(layout: ReadingLayout, chartBottom: number, viewportBottom: number, hasFooter: boolean): ReadingLayout {
  if (chartBottom <= viewportBottom) return layout;
  if (layout === "normal") return "compact";
  if (layout === "compact" && hasFooter) return "footer-hidden";
  return layout;
}

export function readingScrollDelta(viewport: Bounds, charts: Bounds, primary: Bounds, sentence?: Bounds): number {
  const height = viewport.bottom - viewport.top;
  if (height <= 0) return 0;

  const target = charts.bottom - charts.top <= height ? charts : primary;
  const together = sentence && { top: Math.min(target.top, sentence.top), bottom: Math.max(target.bottom, sentence.bottom) };
  const visible = together && together.bottom - together.top <= height ? together : target;
  if (visible.bottom - visible.top > height || visible.top < viewport.top) return visible.top - viewport.top;
  return Math.max(0, visible.bottom - viewport.bottom);
}

export function useReportReadingLayout({
  reading, focusedCharts, sentence, scroller, dashboard, footer,
}: {
  reading: boolean;
  focusedCharts: string;
  sentence: number;
  scroller: RefObject<HTMLElement | null>;
  dashboard: RefObject<HTMLDivElement | null>;
  footer: RefObject<HTMLDivElement | null>;
}) {
  const [layout, setLayout] = useState<ReadingLayout>("normal");

  useLayoutEffect(() => {
    if (!reading) {
      setLayout("normal");
      return;
    }
    const scroll = scroller.current;
    const group = dashboard.current;
    if (!focusedCharts || !scroll || !group) return;

    const panels = Array.from(group.querySelectorAll<HTMLElement>("[data-dash-focus]"));
    if (!panels.length) return;
    const primary = panels.findIndex((panel) => panel.hasAttribute("data-dash-primary"));
    const activeSentence = scroll.querySelector('[aria-labelledby="report-summary"] [aria-current="true"]');

    const measure = () => {
      const footerBox = footer.current;
      // Chờ chân trang trượt xong để cuộn theo vùng hiển thị đã mở rộng.
      if (layout === "footer-hidden" && (footerBox?.offsetHeight ?? 0) > 1) return;

      const top = scroll.getBoundingClientRect().top + scroll.clientTop;
      const viewport = { top: top + 8, bottom: top + scroll.clientHeight - (footerBox && layout !== "footer-hidden" ? 32 : 8) };
      if (viewport.bottom <= viewport.top) return;
      const bounds = panels.map((panel) => panel.getBoundingClientRect());
      const charts = { top: Math.min(...bounds.map((box) => box.top)), bottom: Math.max(...bounds.map((box) => box.bottom)) };
      const next = nextReadingLayout(layout, charts.bottom, viewport.bottom, !!footerBox);
      if (next !== layout) {
        setLayout(next);
        return;
      }

      const delta = readingScrollDelta(viewport, charts, bounds[Math.max(0, primary)], activeSentence?.getBoundingClientRect());
      if (Math.abs(delta) >= 1) scroll.scrollTop += delta;
    };

    measure();
    let frame = 0;
    const observer = new ResizeObserver(() => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        measure();
      });
    });
    for (const element of [scroll, group, ...panels]) observer.observe(element);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [reading, focusedCharts, sentence, layout, scroller, dashboard, footer]);

  return { compact: reading && layout !== "normal", footerHidden: reading && layout === "footer-hidden" };
}
