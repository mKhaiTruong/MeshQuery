"use client";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { SlidersHorizontal, Wrench, X } from "lucide-react";
import { forceNextScenario, getForcedScenario } from "@/lib/api";
import { toast } from "@/lib/toast";

const SCENARIOS = [
  "uc03-happy",
  "variant-min-order",
  "compare-period",
  "compare-period-single",
  "metric-query",
  "metric-rank",
  "metric-filter",
  "metric-trend",
  "clarify",
  "unsupported",
  "write-not-allowed",
  "too-broad",
  "source-error",
  "grain-error",
  "number-check-failed",
];

const OPEN_EVENT = "devpanel:open";
/** Màn có nút "Demo" riêng ở góc trên phải (thay nút nổi hình cờ lê ở góc dưới). */
const HAS_DEMO_BUTTON = (path: string) => path.startsWith("/ask");

/**
 * Nút viền "Demo" ở góc trên phải màn /ask (giao diện v0): mở DevPanel hiện có. Chỉ khi NEXT_PUBLIC_USE_MOCK=1, như DevPanel.
 */
export function DevPanelButton() {
  if (process.env.NEXT_PUBLIC_USE_MOCK === "0") return null;
  return (
    <button
      type="button"
      aria-label="Mở Dev panel (demo)"
      onClick={() => window.dispatchEvent(new Event(OPEN_EVENT))}
      className="fixed top-4 right-4 z-20 flex h-9 items-center gap-2 rounded-lg border border-ink-line bg-surface px-3 text-xs font-medium text-ink-muted transition-colors hover:border-ink/20 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent lg:top-6 lg:right-6"
    >
      <SlidersHorizontal className="size-3.5" aria-hidden />
      <span className="hidden sm:inline">Demo</span>
    </button>
  );
}

/** Chỉ khi NEXT_PUBLIC_USE_MOCK=1. Ép kịch bản, giả lập 409, reset seed. */
export function DevPanel() {
  const [open, setOpen] = useState(false);
  const [forced, setForced] = useState<string | null>(getForcedScenario());
  // Cờ nằm trong module engine của tab này; panel unmount (đóng) thì hiển thị lại "tắt" dù engine vẫn bật → hỏi lại engine.
  const [rateLimited, setRateLimited] = useState(false);
  useEffect(() => {
    void import("@/lib/mock/engine").then(({ engine }) => setRateLimited(engine.devIsRateLimited()));
  }, [open]);
  const qc = useQueryClient();
  const path = usePathname();
  const ticketId = path.match(/^\/(?:queue|tickets)\/([^/]+)/)?.[1];
  const demoButton = HAS_DEMO_BUTTON(path);
  // Nút "Demo" (DevPanelButton) mở panel qua sự kiện window.
  useEffect(() => {
    const onOpen = () => setOpen(true);
    window.addEventListener(OPEN_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_EVENT, onOpen);
  }, []);
  // Màn Gate có thanh hành động dính đáy (GateActionBar đặt --gate-bar-h) → nằm phía trên thanh, không che nút nào.
  const bottom = "bottom-[calc(var(--gate-bar-h,0px)+1rem)]";
  // Panel mở cao ~23rem (chừa 28rem): màn thấp thì hạ xuống để không tràn khỏi mép trên.
  const panelBottom = "bottom-[max(1rem,min(calc(var(--gate-bar-h,0px)+1rem),calc(100dvh-28rem)))]";

  if (!open)
    return demoButton ? null : (
      <button
        type="button"
        aria-label="Mở Dev panel"
        onClick={() => setOpen(true)}
        className={`fixed right-4 ${bottom} z-[80] inline-flex size-10 items-center justify-center rounded-full bg-topbar text-topbar-fg shadow-lg hover:bg-primary`}
      >
        <Wrench className="size-4" aria-hidden />
      </button>
    );

  return (
    <div className={`fixed ${demoButton ? "top-16 right-4 lg:top-[4.5rem] lg:right-6" : `right-4 ${panelBottom}`} z-[80] w-80 rounded-[var(--radius-lg)] border border-border bg-surface p-4 text-sm shadow-xl`}>
      <div className="mb-3 flex items-center justify-between">
        <div className="font-semibold">Dev panel (mock)</div>
        <button type="button" aria-label="Đóng" onClick={() => setOpen(false)} className="text-fg-muted hover:text-fg">
          <X className="size-4" />
        </button>
      </div>

      <label className="block text-xs font-medium text-fg-subtle" htmlFor="dev-scn">
        Ép kịch bản cho ticket kế tiếp
      </label>
      <select
        id="dev-scn"
        className="mt-1 w-full rounded-md border border-border bg-surface px-2 py-1.5"
        value={forced ?? ""}
        onChange={(e) => {
          const v = e.target.value || null;
          forceNextScenario(v);
          setForced(v);
        }}
      >
        <option value="">(tự chọn theo từ khóa)</option>
        {SCENARIOS.map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </select>

      <div className="mt-3 space-y-2">
        <button
          type="button"
          disabled={!ticketId}
          onClick={async () => {
            const { engine } = await import("@/lib/mock/engine");
            if (ticketId && engine.devBumpRevision(ticketId)) toast("Đã giả lập Analyst khác revise — bấm quyết định sẽ gặp 409");
            else toast("Ticket này chưa có plan", "danger");
          }}
          className="w-full rounded-md border border-border px-3 py-1.5 text-left hover:bg-canvas disabled:opacity-50"
        >
          Giả lập Analyst khác vừa revise (→ 409)
        </button>
        <button
          type="button"
          aria-pressed={rateLimited}
          onClick={async () => {
            const { engine } = await import("@/lib/mock/engine");
            const on = engine.devToggleRateLimited();
            setRateLimited(on);
            toast(on ? "Đã giả lập hết lượt gọi AI — tạo ticket / clarification / revise sẽ gặp 429" : "Đã tắt giả lập 429");
          }}
          className={`w-full rounded-md border px-3 py-1.5 text-left hover:bg-canvas ${rateLimited ? "border-danger text-danger" : "border-border"}`}
        >
          {rateLimited ? "Tắt giả lập hết lượt AI (429)" : "Giả lập hết lượt gọi AI hôm nay (→ 429)"}
        </button>
        <button
          type="button"
          onClick={async () => {
            const { resetStore } = await import("@/lib/mock/engine");
            resetStore();
            await qc.invalidateQueries();
            toast("Đã reset 8 ticket seed", "success");
          }}
          className="w-full rounded-md border border-border px-3 py-1.5 text-left hover:bg-canvas"
        >
          Reset seed
        </button>
      </div>
      <p className="mt-3 text-xs text-fg-muted">
        Từ khóa: <code>[demo] source</code>, <code>[demo] grain</code>, <code>[demo] number</code>, &quot;500k&quot;, &quot;so với tháng 9&quot;, &quot;dạo này&quot;, &quot;từ đầu năm&quot;, &quot;xóa&quot;.
        Mock lưu trong bộ nhớ trình duyệt: mỗi tab có store riêng.
      </p>
    </div>
  );
}
