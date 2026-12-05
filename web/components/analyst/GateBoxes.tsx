"use client";
import { useEffect, useId, useState, type CSSProperties, type ReactNode } from "react";
import { CheckCircle2, ChevronDown, Circle, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { SplitHandle, useGateLayout } from "./SplitHandle";

/* Khung bảng dùng chung cho Gate 1, Gate 2 và ticket lỗi: 2 cột, mỗi cột nhiều bảng riêng, kéo giãn được các khe. */

/** Mỗi bảng là một khối riêng. */
export const BOX = "gate-box overflow-hidden rounded-[8px] border border-slate-400 bg-surface";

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
  right,
  action,
  children,
}: {
  open: boolean;
  onToggle(): void;
  controls: string;
  icon?: LucideIcon;
  className?: string;
  right?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  const Heading = Icon ? "h2" : "h3";
  const toggle = { type: "button" as const, "aria-expanded": open, "aria-controls": controls, onClick: onToggle };
  const row = "flex w-full items-center gap-3 px-4 text-left text-[13px] leading-5";
  const lead = (
    <>
      {Icon && <Icon className="-mr-1 size-[15px] shrink-0" aria-hidden />}
      {children}
    </>
  );
  const end = (
    <span className="ml-auto flex shrink-0 items-center gap-3">
      {right}
      {action && open && <span className="relative flex">{action}</span>}
      <ChevronDown
        className={cn(
          Icon ? "size-[15px]" : "size-4",
          "pointer-events-none text-fg-subtle transition-transform duration-200 motion-reduce:transition-none",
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
  blue: "bg-[#dde6f2] text-primary hover:bg-[#d3deed]",
  teal: "bg-[#dcf6f1] text-[color-mix(in_oklab,var(--color-brand-700)_75%,black)] hover:bg-[#cff1ea]",
  red: "bg-danger-soft text-danger hover:brightness-[0.98]",
};

/** Một bảng: thanh tiêu đề 25px (icon · tên · mũi tên) + nội dung. Thân chỉ bị ẩn khi thu gọn → giữ trạng thái bên trong. */
export function GateBox({
  title,
  icon,
  index = 0,
  tone = "blue",
  aside,
  right,
  action,
  defaultOpen = true,
  view = "",
  hidden,
  className,
  reopen,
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
  return (
    <section hidden={hidden} className={cn(BOX, FIT_BOX, className, clearFab && cn("tall:pb-0! tall:last:[&>div:last-child]:pb-12!", CLEAR_FAB_HEADER))} style={fitStyle(index)}>
      <FoldRow
        open={open}
        onToggle={() => {
          if (!open) onOpen?.();
          setOpens({ ...opens, [view]: !open });
        }}
        controls={id}
        icon={icon}
        className={cn("h-[25px] shrink-0", TONE[tone])}
        right={typeof right === "function" ? right(open) : right}
        action={action}
      >
        <span className="shrink-0 font-semibold">{title}</span>
        {aside}
      </FoldRow>
      <div id={id} hidden={!open} className={cn("scrollbar-subtle min-h-0 text-[13px] leading-5 text-fg tall:overflow-y-auto", bodyClassName)}>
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
}) {
  const { layout, handle } = useGateLayout(layoutKey);
  const split = !only && !stacked;
  return (
    // min-h: nhiều banner trên màn thấp thì các bảng không bị bóp quá nhỏ (phần ngoài cuộn)
    <div
      hidden={hidden}
      className={cn(
        "grid flex-1 gap-4 px-(--gate-x) pt-1.5 pb-3",
        stacked ? "content-start @min-[900px]:grid-rows-[auto_minmax(200px,1fr)]" : "@min-[900px]:min-h-60 @min-[900px]:grid-rows-[minmax(0,1fr)]",
        split && "@min-[900px]:gap-x-(--column-gap) @min-[900px]:grid-cols-[minmax(260px,var(--left,34fr))_minmax(260px,var(--right,66fr))]",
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
