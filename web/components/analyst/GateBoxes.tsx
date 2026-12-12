"use client";
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { CheckCircle2, ChevronDown, Circle, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { LIFT } from "@/components/report/Dashboard";
import { SplitHandle, useGateLayout } from "./SplitHandle";

/* Khung bảng dùng chung cho Gate 1, Gate 2 và ticket lỗi: 2 cột, mỗi cột nhiều bảng riêng, kéo giãn được các khe. */

/** Mỗi bảng là một khối riêng. */
export const BOX = "gate-box overflow-hidden rounded-[8px] border border-zinc-400 bg-surface dark:border-white/15";
/** Khối kiểu màn kết quả Manager (ReportBox): thẻ trắng bo 12px, viền + bóng LIFT. Gate 1 dùng. */
export const REPORT_BOX = cn("gate-box overflow-hidden bg-report-card", LIFT);

/**
 * Bảng khi cột đủ cao (`tall`): mọi bảng nằm trọn trong cột, cuộn bên trong, hàng tiêu đề đứng yên; thu gọn → chỉ còn hàng tiêu đề.
 * Chiều cao bảng thứ i lấy từ biến của cột: --b{i} (tỉ lệ), --s{i} (mức co), --basis (xem ratioBoxes / autoBoxes).
 */
export const FIT_BOX =
  "tall:flex tall:flex-none! tall:flex-col tall:has-[h2>button[aria-expanded=true]]:min-h-20 tall:has-[h2>button[aria-expanded=true]]:flex-[var(--grow)_var(--shrink)_var(--basis,0px)]!";
export const fitStyle = (i: number) => ({ "--box": i, "--grow": `var(--b${i}, 1)`, "--shrink": `var(--s${i}, 1)` }) as CSSProperties;

/** Bảng thu gọn nằm ở đáy cột phải: mũi tên né sang trái nút nổi Dev panel. */
export const CLEAR_FAB_HEADER = "tall:[:has(h2>button[aria-expanded=true])~&:not(:has(h2>button[aria-expanded=true]))_h2>button]:pr-14";

/** Chia chiều cao cột theo tỉ lệ → biến CSS mà FIT_BOX đọc. */
export const ratioBoxes = (weights: number[]) => Object.fromEntries(weights.map((w, i) => [`--b${i}`, w])) as CSSProperties;
/** Bảng cao theo nội dung; `grow` chia phần trống, `shrink` chia phần phải co khi thiếu chỗ. */
export const autoBoxes = (grow: number[], shrink: number[]) =>
  ({ ...ratioBoxes(grow), ...Object.fromEntries(shrink.map((s, i) => [`--s${i}`, s])), "--basis": "auto" }) as CSSProperties;

/** Pill nhỏ vừa thanh tiêu đề 25px. */
export const BOX_PILL = "inline-flex items-center gap-1 rounded-full px-2 text-[11px] leading-[17px] font-medium whitespace-nowrap";
/** Như BOX_PILL nhưng bo 6px: nhãn metadata thuần (pill tròn chỉ dành cho trạng thái). */
export const BOX_TAG = "inline-flex items-center gap-1 rounded-md px-2 text-[11px] leading-[17px] font-medium whitespace-nowrap";

/** Cỡ chữ bảng số trong bảng của màn Gate. */
export const TABLE_TEXT = "[&_table]:text-[13px] [&_table]:leading-5 [&_thead_th]:text-[11px] [&_thead_th]:leading-4";

/** Nút lọc trên thanh tiêu đề bảng ROAS. */
export function FlagFilter({ on, onToggle }: { on: boolean; onToggle(): void }) {
  const Icon = on ? CheckCircle2 : Circle;
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onToggle}
      className={cn(
        BOX_PILL,
        "border leading-[15px]! transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-primary",
        on ? "border-primary bg-primary text-white" : "border-primary/50 bg-surface text-primary hover:bg-canvas",
      )}
    >
      <Icon className="size-3" aria-hidden />
      Chỉ campaign bị cờ
    </button>
  );
}

/**
 * Hàng tiêu đề bấm để thu gọn / mở. `icon` = tiêu đề bảng riêng. `action` = nút riêng trên hàng (bấm không thu gọn),
 * ẩn khi thu gọn; khi có `action` thì vùng bấm thu gọn là lớp phủ cả hàng, nút nằm trên lớp đó.
 */
export function FoldRow({
  open,
  onToggle,
  controls,
  icon: Icon,
  className,
  iconClassName,
  chevronClassName,
  right,
  action,
  children,
}: {
  open: boolean;
  onToggle(): void;
  controls: string;
  icon?: LucideIcon;
  className?: string;
  /** Thay cỡ / màu mặc định của icon tiêu đề. */
  iconClassName?: string;
  /** Thay cỡ / màu mặc định của mũi tên. */
  chevronClassName?: string;
  right?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  const Heading = Icon ? "h2" : "h3";
  const toggle = { type: "button" as const, "aria-expanded": open, "aria-controls": controls, onClick: onToggle };
  const row = "flex w-full items-center gap-3 px-4 text-left text-[13px] leading-5";
  const lead = (
    <>
      {Icon && <Icon className={cn("shrink-0", iconClassName ?? "-mr-1 size-[15px]")} aria-hidden />}
      {children}
    </>
  );
  const end = (
    <span className="ml-auto flex shrink-0 items-center gap-3">
      {right}
      {action && open && <span className="relative flex">{action}</span>}
      <ChevronDown
        className={cn(
          chevronClassName ?? cn(Icon ? "size-[15px]" : "size-4", "text-fg-subtle"),
          "pointer-events-none transition-transform duration-200 motion-reduce:transition-none",
          open && "rotate-180",
        )}
        aria-hidden
      />
    </span>
  );
  if (action)
    return (
      <div className={cn(row, "relative", className)}>
        <Heading className="min-w-0">
          <button
            {...toggle}
            className="flex w-full items-center gap-3 text-left outline-none after:absolute after:inset-0 focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-brand-600"
          >
            {lead}
          </button>
        </Heading>
        {end}
      </div>
    );
  return (
    <Heading>
      <button {...toggle} className={cn(row, "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600", className)}>
        {lead}
        {end}
      </button>
    </Heading>
  );
}

const TONE = {
  blue: "bg-report-line text-primary hover:bg-report-line",
  teal: "bg-report-chip text-report-summary-fg hover:bg-report-line",
  red: "bg-danger-soft text-danger hover:brightness-[0.98]",
};

/**
 * Một bảng: thanh tiêu đề 25px (icon · tên · mũi tên) + nội dung. Thân chỉ bị ẩn khi thu gọn → giữ trạng thái bên trong.
 * `look="report"`: kiểu ReportBox của màn Manager (thẻ trắng LIFT, header trắng, icon accent, tiêu đề 15px navy); thu gọn / kéo giãn như cũ.
 */
export function GateBox({
  title,
  icon,
  index = 0,
  tone = "blue",
  look = "gate",
  aside,
  right,
  action,
  defaultOpen = true,
  view = "",
  hidden,
  className,
  reopen,
  fold,
  onOpen,
  clearFab,
  bodyClassName = "px-4 pt-2.5 pb-3",
  children,
}: {
  title: string;
  icon: LucideIcon;
  /** Thứ tự trong cột. */
  index?: number;
  tone?: keyof typeof TONE;
  look?: "gate" | "report";
  aside?: ReactNode;
  right?: ReactNode | ((open: boolean) => ReactNode);
  action?: ReactNode;
  defaultOpen?: boolean;
  /** Phần đang xem: mỗi phần nhớ riêng bảng đang mở hay thu gọn. */
  view?: string;
  /** Ẩn cả bảng, giữ trạng thái bên trong. */
  hidden?: boolean;
  className?: string;
  /** Chuyển sang true → tự mở lại (vd có lỗi cần thấy bên trong). */
  reopen?: boolean;
  /** true → tự thu gọn; về false → mở lại (vd tab Báo cáo: đang xem nguồn gốc bảng thô). Không truyền → không ảnh hưởng. */
  fold?: boolean;
  onOpen?(): void;
  /** Bảng ở cột phải: bảng cuối chừa chỗ cho nút nổi Dev panel. */
  clearFab?: boolean;
  bodyClassName?: string;
  children: ReactNode;
}) {
  const [opens, setOpens] = useState<Record<string, boolean>>({});
  const open = opens[view] ?? defaultOpen;
  const id = useId();
  useEffect(() => {
    if (reopen) setOpens((o) => ({ ...o, [view]: true }));
  }, [reopen, view]);
  // Chỉ phản ứng khi `fold` đổi (không ép mở lại lúc mount / đổi tab → giữ thu gọn tay của người dùng).
  const prevFold = useRef(fold);
  useEffect(() => {
    if (fold === undefined || fold === prevFold.current) return;
    prevFold.current = fold;
    setOpens((o) => ({ ...o, [view]: !fold }));
  }, [fold, view]);
  const report = look === "report";
  return (
    <section hidden={hidden} className={cn(report ? REPORT_BOX : BOX, FIT_BOX, className, clearFab && cn("tall:pb-0! tall:last:[&>div:last-child]:pb-12!", CLEAR_FAB_HEADER))} style={fitStyle(index)}>
      <FoldRow
        open={open}
        onToggle={() => {
          if (!open) onOpen?.();
          setOpens({ ...opens, [view]: !open });
        }}
        controls={id}
        icon={icon}
        className={
          report ? cn("h-11 shrink-0 bg-report-card hover:bg-report-hover", open && "border-b border-report-divider") : cn("h-[25px] shrink-0", TONE[tone])
        }
        iconClassName={report ? "size-[18px] text-report-body" : undefined}
        chevronClassName={report ? "size-4 text-report-faint" : undefined}
        right={typeof right === "function" ? right(open) : right}
        action={action}
      >
        <span className={cn("shrink-0 font-semibold", report && "text-[15px] text-accent-strong")}>{title}</span>
        {aside}
      </FoldRow>
      <div
        id={id}
        hidden={!open}
        className={cn("scrollbar-subtle min-h-0 text-[13px] leading-5 tall:overflow-y-auto", report ? "text-report-title" : "text-fg", bodyClassName)}
      >
        {children}
      </div>
    </section>
  );
}

/**
 * Cột bảng: tự cuộn khi thiếu chỗ, bảng cuối kéo tới đáy. Thanh cuộn (4px) nằm trong khe bên phải cột:
 * 4px chừa sẵn + 1px đệm = 5px lề âm → bảng không bị hẹp lại hay bị đè. Con trực tiếp là 1 div `contents` bọc các bảng.
 */
const COLUMN =
  "scrollbar-subtle flex min-w-0 flex-col gap-4 [&>div>*]:shrink-0 [&>div>:last-child]:grow @min-[900px]:-mr-[5px] @min-[900px]:min-h-0 @min-[900px]:overflow-y-auto @min-[900px]:pr-px @min-[900px]:[scrollbar-gutter:stable] [&::-webkit-scrollbar]:w-1!";

/** Cột đủ cao thì các bảng nằm trọn trong cột (biến thể `tall` của FIT_BOX); không có class này thì cột cuộn. */
const FIT_COLUMN = "@min-[900px]:[container-type:size]";

/**
 * Cột trái hiện một mình: bảng đầu hết bề ngang, các bảng sau xếp 2 cột cao bằng nhau. Bảng cao vừa nội dung (không có FIT_COLUMN
 * → không kéo giãn); bảng thu gọn chỉ còn hàng tiêu đề.
 */
const SPREAD_COLUMN =
  "@min-[900px]:grid @min-[900px]:auto-rows-max @min-[900px]:grid-cols-2 @min-[900px]:content-start @min-[900px]:[&>div>:first-child]:col-span-2 @min-[900px]:[&>div>:not(:has(h2>button[aria-expanded=true]))]:self-start";

/** Cột phải nằm dưới cột trái: bảng cao vừa nội dung; `pair` (đúng 2 bảng) → đủ rộng thì cạnh nhau, cao bằng nhau. */
const BELOW_COLUMN =
  "@min-[900px]:grid @min-[900px]:auto-rows-max @min-[900px]:content-start @min-[900px]:pb-12 @min-[900px]:[&>div>:not(:has(h2>button[aria-expanded=true]))]:self-start";
const PAIR_COLUMN = "@min-[1100px]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]";

/** Phần thân cuộn bằng một thanh duy nhất. Chừa sẵn 6px thanh cuộn trong lề phải → có cuộn hay không thì bề ngang vẫn vậy. */
export const SCROLL_BODY =
  "scrollbar-subtle relative shrink-0 grow @min-[900px]:min-h-0 @min-[900px]:flex-1 @min-[900px]:overflow-y-auto @min-[900px]:pr-[calc(var(--gate-x)-6px)] @min-[900px]:[scrollbar-gutter:stable]";

/** Thanh kéo sau bảng thứ `index` của cột. */
type Divider = (index: number, label: string) => ReactNode;

/** 2 cột bảng nằm giữa thanh tiêu đề ticket và thanh hành động. Kích thước đã kéo lưu riêng theo `layoutKey`. */
export function GateColumns({
  layoutKey,
  columnsLabel,
  left,
  leftDefault,
  right,
  rightDefault,
  fitRight,
  only,
  stacked,
  hidden,
  roomy,
  className,
}: {
  layoutKey: string;
  /** Nhãn thanh kéo giữa 2 cột. */
  columnsLabel: string;
  left(divider: Divider): ReactNode;
  leftDefault: CSSProperties;
  right(divider: Divider): ReactNode;
  rightDefault: CSSProperties;
  /** false: cột phải có quá nhiều bảng → cột cuộn. */
  fitRight: boolean;
  /** Chỉ hiện 1 cột, hết bề ngang. Cột kia chỉ bị ẩn → giữ trạng thái bên trong. */
  only?: "left" | "right";
  /** Cột trái ở trên, cột phải ở dưới và tự cuộn; "pair" = cột phải có đúng 2 bảng. */
  stacked?: boolean | "pair";
  /** Ẩn cả 2 cột, giữ trạng thái bên trong. */
  hidden?: boolean;
  /** Khe giữa 2 cột (hoặc cột trên – cột dưới) 24px thay vì 16px (Gate 2, kiểu màn kết quả Manager). */
  roomy?: boolean;
  className?: string;
}) {
  const { layout, handle } = useGateLayout(layoutKey);
  const split = !only && !stacked;
  return (
    // min-h: nhiều banner trên màn thấp thì các bảng không bị bóp quá nhỏ (phần ngoài cuộn)
    <div
      hidden={hidden}
      className={cn(
        "grid flex-1 px-(--gate-x) pt-1.5 pb-3",
        // roomy: chỉ nới khe giữa 2 cột / cột trên – cột dưới; khe trong cột giữ 16px vì thanh kéo (SplitHandle) nằm đúng khe 16px.
        roomy ? "gap-6" : "gap-4",
        stacked && !only ? "content-start @min-[900px]:grid-rows-[auto_minmax(200px,1fr)]" : "@min-[900px]:min-h-60 @min-[900px]:grid-rows-[minmax(0,1fr)]",
        split && "@min-[900px]:gap-x-(--column-gap) @min-[900px]:grid-cols-[minmax(260px,var(--left,34fr))_minmax(260px,var(--right,66fr))]",
        className,
      )}
      style={layout.columns && ({ "--left": `${layout.columns[0]}fr`, "--right": `${layout.columns[1]}fr` } as CSSProperties)}
    >
      <div hidden={only === "right"} className={cn(COLUMN, only === "left" ? SPREAD_COLUMN : !stacked && FIT_COLUMN)} style={layout.left ? ratioBoxes(layout.left) : leftDefault}>
        {left((i, label) => (
          <SplitHandle label={label} {...handle("left", i)} />
        ))}
      </div>

      {split && <SplitHandle vertical label={columnsLabel} {...handle("columns", 0)} />}

      {/* Bảng cuối chừa đáy → nút nổi Dev panel không che nội dung. */}
      <div
        hidden={only === "left"}
        className={cn(
          COLUMN,
          fitRight && !stacked && FIT_COLUMN,
          "[--first-box:4]",
          stacked ? cn(BELOW_COLUMN, stacked === "pair" && PAIR_COLUMN) : "@min-[900px]:[&>div>:last-child]:pb-12",
          split && "@min-[900px]:col-start-2 @min-[900px]:row-start-1",
        )}
        style={layout.right ? ratioBoxes(layout.right) : rightDefault}
      >
        {right((i, label) => (
          <SplitHandle label={label} {...handle("right", i)} />
        ))}
      </div>
    </div>
  );
}
