"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { BarChart3, CheckCircle2, Database, FileText, Mail, Rocket, ShieldCheck, Sparkles, ThumbsUp } from "lucide-react";
import { cn } from "@/lib/cn";

/** Mỗi cảnh đứng ~2 giây rồi chuyển (theo video mẫu màn login). */
export const SCENE_MS = 2200;

/**
 * Minh họa cột trái màn đăng nhập: 2 cảnh xoay vòng (laptop + thẻ nổi ↔ màn hình + thẻ nổi).
 * Chỉ trang trí → cả khối `aria-hidden`. Chuyển cảnh chỉ đổi transform + opacity:
 * phần tử vào ease-out (so le), phần tử ra ease-in (nhanh, không trễ).
 */
export function LoginIllustration({ reducedMotion }: { reducedMotion: boolean }) {
  const [scene, setScene] = useState(0);

  // Chạy ngay khi vào màn đăng nhập và lặp liên tục, không dừng (trừ khi giảm chuyển động).
  useEffect(() => {
    if (reducedMotion) return;
    const t = window.setInterval(() => setScene((s) => (s + 1) % 2), SCENE_MS);
    return () => window.clearInterval(t);
  }, [reducedMotion]);

  // Giảm chuyển động: chỉ cảnh đầu, đứng yên.
  const shown = reducedMotion ? 0 : scene;
  const { ref, scale } = useFitScale(DESIGN_W, DESIGN_H);
  return (
    // Lề 10% mỗi cạnh; không overflow-hidden ở đây để thẻ bay vào / ra qua vùng lề không bị cắt.
    <div ref={ref} aria-hidden="true" className="absolute inset-[10%] select-none">
      {/* Cảnh vẽ theo khung thiết kế cố định rồi co / giãn đều theo cột (kiểu object-contain), không bị cắt. */}
      <div
        className="absolute top-1/2 left-1/2"
        style={{ width: DESIGN_W, height: DESIGN_H, transform: `translate(-50%, -50%) scale(${scale})`, transformOrigin: "center" }}
      >
        <LaptopScene on={shown === 0} />
        <MonitorScene on={shown === 1} />
      </div>
    </div>
  );
}

/** Khung thiết kế của cảnh. */
const DESIGN_W = 512;
const DESIGN_H = 520;
/** Cho cảnh phóng to theo vùng (giữ tỉ lệ) tới 2 lần → chiếm phần lớn cột trái; bị chặn bởi chiều rộng / cao vùng. */
const MAX_SCALE = 2;

/** Tỉ lệ để khung thiết kế nằm trọn trong phần tử (object-contain), tối đa MAX_SCALE. */
function useFitScale(w: number, h: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      const { width, height } = e.contentRect;
      if (width && height) setScale(Math.min(MAX_SCALE, width / w, height / h));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [w, h]);
  return { ref, scale };
}

/* ───────────── Chuyển động ───────────── */

/**
 * Phần tử bay vào / bay ra. `from` = [dx, dy, scale] lúc ẩn: thẻ bay ra ngoài, thiết bị phóng to / thu nhỏ.
 * `delay` chỉ áp lúc vào để các thẻ xuất hiện so le sau khi cảnh cũ đã ra.
 */
function Fly({
  on,
  from,
  delay = 0,
  className,
  children,
}: {
  on: boolean;
  from: [number, number, number];
  delay?: number;
  className?: string;
  children: ReactNode;
}) {
  const [x, y, s] = from;
  const style: CSSProperties = {
    opacity: on ? 1 : 0,
    transform: on ? "translate(0px, 0px) scale(1)" : `translate(${x}px, ${y}px) scale(${s})`,
    transition: on
      ? `opacity 450ms ease-out ${300 + delay}ms, transform 600ms ease-out ${300 + delay}ms`
      : "opacity 280ms ease-in, transform 320ms ease-in",
    // Không đặt will-change: khi cảnh được scale > 1, lớp GPU giữ sẵn bị phóng to → chữ mờ lúc đứng yên.
  };
  return (
    <div className={cn("absolute", className)} style={style}>
      {children}
    </div>
  );
}

/* ───────────── Cảnh 1: laptop + thẻ nổi ───────────── */

function LaptopScene({ on }: { on: boolean }) {
  return (
    <div className="absolute inset-0">
      <Fly on={on} from={[0, 12, 0.82]} className="top-1/2 left-1/2 -mt-[150px] -ml-[165px]">
        <Laptop />
      </Fly>

      <Fly on={on} from={[-70, -50, 0.6]} delay={60} className="top-[12%] left-[10%]">
        <ApprovedCard />
      </Fly>
      <Fly on={on} from={[-90, 0, 0.6]} delay={120} className="top-[42%] left-[4%]">
        <RowCard icon={<FileText className="size-3.5 text-fg-muted" />} title="Đối soát Marketing × Sales" />
      </Fly>
      <Fly on={on} from={[70, 60, 0.6]} delay={180} className="right-[6%] bottom-[12%]">
        <RoasCard />
      </Fly>
      <Fly on={on} from={[60, -60, 0.5]} delay={90} className="top-[8%] right-[10%]">
        <AiBubble />
      </Fly>

      <Fly on={on} from={[-30, -40, 0.4]} delay={140} className="top-[14%] left-[46%]">
        <Rocket className="size-6 text-brand-600" strokeWidth={1.5} />
      </Fly>
      <Fly on={on} from={[-60, 20, 0.4]} delay={200} className="top-[64%] left-[9%]">
        <span className="inline-flex size-10 items-center justify-center rounded-full bg-brand-50 ring-1 ring-brand-400">
          <ThumbsUp className="size-5 text-primary" strokeWidth={1.5} />
        </span>
      </Fly>
      <Fly on={on} from={[60, 10, 0.4]} delay={160} className="top-[46%] right-[5%]">
        <Database className="size-9 text-st-gate1" strokeWidth={1.25} />
      </Fly>
      <Fly on={on} from={[-40, 60, 0.4]} delay={240} className="bottom-[8%] left-[18%]">
        <ClockPie size={64} />
      </Fly>
    </div>
  );
}

function Laptop() {
  return (
    <div className="flex w-[330px] flex-col items-center">
      <div className="w-[290px] rounded-t-[12px] bg-topbar p-2 pb-2.5 shadow-xl">
        <ReportScreen />
      </div>
      <div className="h-2 w-[330px] rounded-b-[6px] bg-fg-subtle" />
      {/* Bàn phím nhìn nghiêng — chỉ transform tĩnh, không animate */}
      <div className="mt-px h-[96px] w-[310px] origin-top rounded-b-[18px] bg-border p-3 shadow-lg [transform:perspective(500px)_rotateX(38deg)]">
        <div className="grid grid-cols-12 gap-1">
          {Array.from({ length: 48 }, (_, i) => (
            <span key={i} className="h-2.5 rounded-[2px] bg-fg-subtle" />
          ))}
        </div>
        <div className="mx-auto mt-2 h-7 w-24 rounded-md bg-fg-muted/30" />
      </div>
    </div>
  );
}

/** Màn báo cáo thu nhỏ: sidebar + bảng campaign có 1 dòng bị đánh cờ + nút Approve. */
function ReportScreen() {
  const rows = [70, 52, 84, 40, 64];
  return (
    <div className="flex h-[176px] gap-2 overflow-hidden rounded-[6px] bg-surface p-2">
      <div className="flex w-12 flex-col gap-1.5">
        <span className="h-2.5 rounded-sm bg-primary" />
        {Array.from({ length: 5 }, (_, i) => (
          <span key={i} className="h-1.5 rounded-sm bg-divider" />
        ))}
      </div>
      <div className="flex flex-1 flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <span className="h-2 w-20 rounded-sm bg-fg/70" />
          <span className="h-3.5 w-12 rounded-sm bg-primary" />
        </div>
        <div className="flex gap-1">
          <span className="h-1.5 w-8 rounded-sm bg-brand-400" />
          <span className="h-1.5 w-8 rounded-sm bg-divider" />
        </div>
        {rows.map((w, i) => (
          <div
            key={i}
            className={cn("flex items-center gap-1.5 rounded-sm border border-divider px-1.5 py-1", i === 2 && "border-flag/30 bg-flag-row")}
          >
            <span className={cn("size-1.5 rounded-full", i === 2 ? "bg-flag" : "bg-border")} />
            <span className="h-1.5 rounded-sm bg-fg-muted/40" style={{ width: `${w}%` }} />
            <span className="ml-auto h-1.5 w-5 rounded-sm bg-series-reported/50" />
            <span className="h-1.5 w-5 rounded-sm bg-series-reconciled/70" />
          </div>
        ))}
      </div>
    </div>
  );
}

function ApprovedCard() {
  return (
    <div className="flex w-[132px] flex-col items-center gap-1.5 rounded-[var(--radius-md)] bg-surface px-3 py-3 shadow-lg">
      <span className="inline-flex size-9 items-center justify-center rounded-full bg-success-soft">
        <CheckCircle2 className="size-5 text-success" />
      </span>
      <span className="text-[11px] font-semibold text-fg">Báo cáo đã duyệt</span>
      <span className="h-1 w-20 rounded-full bg-divider" />
      <span className="h-3.5 w-16 rounded-sm bg-primary" />
    </div>
  );
}

function RowCard({ icon, title }: { icon: ReactNode; title: string }) {
  return (
    <div className="flex items-center gap-2 rounded-[var(--radius-sm)] bg-surface px-3 py-2.5 shadow-lg">
      <span className="inline-flex size-6 items-center justify-center rounded-sm border border-border">{icon}</span>
      <span className="text-[11px] font-medium whitespace-nowrap text-fg">{title}</span>
    </div>
  );
}

function RoasCard() {
  const bars: [number, number][] = [
    [80, 64],
    [60, 52],
    [92, 38],
    [50, 46],
  ];
  return (
    <div className="w-[164px] rounded-[var(--radius-sm)] bg-surface p-3 shadow-lg">
      <div className="flex items-center gap-1.5">
        <BarChart3 className="size-3.5 text-brand-700" />
        <span className="text-[11px] font-semibold text-fg">ROAS theo campaign</span>
      </div>
      <div className="mt-2 flex h-12 items-end gap-2">
        {bars.map(([a, b], i) => (
          // h-full: thiếu thì cột không có chiều cao → height % của thanh tính ra 0, biểu đồ trống.
          <div key={i} className="flex h-full flex-1 items-end gap-0.5">
            <span className="flex-1 rounded-t-[2px] bg-series-reported/60" style={{ height: `${a}%` }} />
            <span className="flex-1 rounded-t-[2px] bg-series-reconciled" style={{ height: `${b}%` }} />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Thay "bàn tay" trong video: vòng tròn AI có quầng lệch phía sau. */
function AiBubble() {
  return (
    <div className="relative size-24">
      <span className="absolute inset-0 translate-x-2 translate-y-1 rounded-full bg-st-gate2-soft" />
      <span className="absolute inset-0 inline-flex items-center justify-center rounded-full border border-fg bg-surface">
        <Sparkles className="size-9 text-brand-600" strokeWidth={1.5} />
      </span>
    </div>
  );
}

function ClockPie({ size }: { size: number }) {
  return (
    <span
      className="relative inline-block rounded-full border border-fg"
      style={{
        width: size,
        height: size,
        background: "conic-gradient(var(--color-brand-400) 0 38%, var(--color-surface) 0)",
      }}
    >
      <span className="absolute top-1/2 left-1/2 h-px w-[34%] origin-left -rotate-[30deg] bg-fg" />
      <span className="absolute top-1/2 left-1/2 h-px w-[24%] origin-left rotate-[160deg] bg-fg" />
    </span>
  );
}

/* ───────────── Cảnh 2: màn hình + thẻ nổi ───────────── */

function MonitorScene({ on }: { on: boolean }) {
  return (
    <div className="absolute inset-0">
      <Fly on={on} from={[0, -10, 1.12]} className="top-[14%] left-1/2 -ml-[205px]">
        <Monitor />
      </Fly>

      <Fly on={on} from={[-80, 0, 0.6]} delay={80} className="top-[67%] left-[4%]">
        <DomainCard
          label="Marketing"
          tone="marketing"
          rows={[
            ["Chi phí QC", "400.000.000 VND"],
            ["Số campaign", "12"],
          ]}
        />
      </Fly>
      <Fly on={on} from={[80, 0, 0.6]} delay={140} className="top-[70%] right-[4%]">
        <DomainCard
          label="Sales"
          tone="sales"
          rows={[
            ["Doanh thu", "1.020.000.000 VND"],
            ["ROAS", "2,55"],
          ]}
        />
      </Fly>
      <Fly on={on} from={[-50, -40, 0.4]} delay={120} className="top-[7%] left-[14%]">
        <Mail className="size-8 text-domain-marketing" strokeWidth={1.25} />
      </Fly>
      <Fly on={on} from={[0, -50, 0.4]} delay={60} className="top-[5%] left-[46%]">
        <ClockPie size={40} />
      </Fly>
      <Fly on={on} from={[50, -40, 0.4]} delay={200} className="top-[7%] right-[14%]">
        <ShieldCheck className="size-8 text-brand-700" strokeWidth={1.25} />
      </Fly>
      <Fly on={on} from={[50, 30, 0.4]} delay={220} className="right-[18%] bottom-[8%]">
        <FileText className="size-8 text-primary" strokeWidth={1.25} />
      </Fly>
      <Fly on={on} from={[-50, 40, 0.4]} delay={180} className="bottom-[6%] left-[16%]">
        <span className="relative block size-14">
          <span className="absolute inset-0 -translate-x-1 translate-y-1 rounded-full bg-st-gate2-soft" />
          <span className="absolute inset-0 inline-flex items-center justify-center rounded-full border border-fg bg-surface">
            <BarChart3 className="size-6 text-brand-600" strokeWidth={1.5} />
          </span>
        </span>
      </Fly>
    </div>
  );
}

function Monitor() {
  const bars: [number, number][] = [
    [70, 58],
    [45, 40],
    [88, 34],
    [60, 55],
    [76, 62],
  ];
  return (
    <div className="flex w-[410px] flex-col items-center">
      <div className="w-full rounded-[10px] border border-border bg-surface p-2 shadow-xl">
        <div className="flex h-[272px] gap-2 overflow-hidden rounded-[6px] bg-canvas p-2">
          <div className="flex w-16 flex-col gap-2 rounded-sm bg-topbar p-2">
            <span className="h-2 rounded-sm bg-brand-400" />
            {Array.from({ length: 5 }, (_, i) => (
              <span key={i} className="h-1.5 rounded-sm bg-topbar-muted/50" />
            ))}
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            {/* 3 ô chỉ số: nhãn nhỏ + 1 con số (cùng bộ số với thẻ Marketing / Sales) */}
            <div className="flex gap-1.5">
              {KPI_TILES.map((k) => (
                <span key={k.label} className={cn("flex flex-1 flex-col rounded-sm px-2 py-1.5", k.bg)}>
                  <span className="text-[10px] leading-tight text-fg-subtle">{k.label}</span>
                  <span className={cn("text-[14px] leading-tight font-semibold tabular-nums", k.fg)}>{k.value}</span>
                </span>
              ))}
            </div>
            {/* Biểu đồ cột Marketing / Sales theo tháng: chú thích + nhãn trục dưới */}
            <div className="flex min-h-0 flex-1 flex-col rounded-sm bg-surface px-2 pt-1.5 pb-1">
              <div className="flex items-center justify-end gap-2 text-[10px] leading-none text-fg-subtle">
                <span className="inline-flex items-center gap-1">
                  <span className="size-1.5 rounded-[1px] bg-domain-marketing/70" />
                  Marketing
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-1.5 rounded-[1px] bg-domain-sales" />
                  Sales
                </span>
              </div>
              <div className="mt-1 flex min-h-0 flex-1 items-end gap-2 border-b border-border">
                {bars.map(([a, b], i) => (
                  <div key={i} className="flex h-full flex-1 items-end gap-0.5">
                    <span className="flex-1 rounded-t-[2px] bg-domain-marketing/70" style={{ height: `${a}%` }} />
                    <span className="flex-1 rounded-t-[2px] bg-domain-sales" style={{ height: `${b}%` }} />
                  </div>
                ))}
              </div>
              <div className="mt-0.5 flex gap-2 text-[10px] leading-none text-fg-subtle">
                {MONTHS.map((m) => (
                  <span key={m} className="flex-1 text-center">
                    {m}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
      <div className="h-9 w-16 bg-border" />
      <div className="h-2 w-36 rounded-full bg-border shadow-md" />
    </div>
  );
}

/** Bộ số minh họa dùng chung cho cảnh 2: ROAS 2,55 = 1,02 tỷ doanh thu / 400tr chi phí. */
const KPI_TILES = [
  { label: "ROAS", value: "2,55", bg: "bg-st-gate1-soft", fg: "text-st-gate1" },
  { label: "Chi phí", value: "400tr", bg: "bg-st-gate2-soft", fg: "text-st-gate2" },
  { label: "Doanh thu", value: "1,02 tỷ", bg: "bg-st-published-soft", fg: "text-st-published" },
];
const MONTHS = ["T8", "T9", "T10", "T11", "T12"];

function DomainCard({ label, tone, rows }: { label: string; tone: "marketing" | "sales"; rows: [string, string][] }) {
  return (
    <div className="w-[178px] rounded-[var(--radius-sm)] bg-surface p-2.5 shadow-lg">
      <span
        className={cn(
          "inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold",
          tone === "marketing" ? "bg-domain-marketing-soft text-domain-marketing" : "bg-domain-sales-soft text-domain-sales",
        )}
      >
        {label}
      </span>
      <div className="mt-1.5 space-y-0.5">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-2 text-[10px] leading-snug">
            <span className="text-fg-muted">{k}</span>
            <span className="font-semibold whitespace-nowrap text-fg tabular-nums">{v}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
