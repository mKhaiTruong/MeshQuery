"use client";
import { Fragment, useEffect, useId, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Circle,
  ChevronRight,
  ChevronUp,
  ArrowRight,
  CalendarDays,
  CalendarRange,
  Coins,
  Copy,
  Database,
  FileText,
  Hash,
  Layers,
  LayoutGrid,
  ListOrdered,
  Megaphone,
  Percent,
  ScrollText,
  ShoppingCart,
  SlidersHorizontal,
  type LucideIcon,
} from "lucide-react";
import type { DomainId, Operation, PreparedQuery, QueryPlan } from "@/lib/contract";
import { channelScope, hasOp } from "@/lib/ticket-selectors";
import { parseDiff, prettySql } from "@/lib/evidence";
import { DOMAIN_CLASS, domainLabel } from "@/lib/copy";
import { formatInt } from "@/lib/format";
import { metricOpText, metricOperation } from "@/lib/metric";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/cn";
import { Collapsible } from "@/components/ui";
import { LIFT, periodTitle } from "@/components/report/Dashboard";
import { BOX_PILL, BOX_TAG, CLEAR_FAB_HEADER, FIT_BOX, FoldRow, GateBox, fitStyle } from "./GateBoxes";

const pad2 = (n: number) => String(n).padStart(2, "0");
const ymd = (s: string | undefined) => {
  const m = s ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(s) : null;
  return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null;
};

/**
 * Kỳ nửa mở [start, end) viết bằng chữ, tách 2 phần: trọn 1 tháng → "tháng 10/2026" + "01/10 → 01/11", nhiều tháng →
 * "tháng 9/2026 – 10/2026" + "01/09 → 01/11", còn lại → chỉ "01/10/2026 → 15/10/2026". Không đọc được ngày → giữ nguyên "start → end".
 */
function periodParts(start: string, end: string | undefined): { main: string; range?: string } {
  const s = ymd(start);
  const e = ymd(end);
  if (!s || !e) return { main: `${start} → ${end ?? ""}` };
  const dm = (x: { m: number; d: number }) => `${pad2(x.d)}/${pad2(x.m)}`;
  const months = e.y * 12 + e.m - (s.y * 12 + s.m);
  if (s.d === 1 && e.d === 1 && months >= 1) {
    const lastY = e.m === 1 ? e.y - 1 : e.y;
    const lastM = e.m === 1 ? 12 : e.m - 1;
    const main = months === 1 ? `tháng ${s.m}/${s.y}` : `tháng ${s.m}/${s.y} – ${lastM}/${lastY}`;
    return { main, range: `${dm(s)} → ${dm(e)}` };
  }
  return { main: `${dm(s)}/${s.y} → ${dm(e)}/${e.y}` };
}

/** Kỳ viết bằng chữ trên một dòng: "tháng 10/2026 (01/10 → 01/11)". */
export function periodWords(start: string, end: string | undefined): string {
  const p = periodParts(start, end);
  return p.range ? `${p.main} (${p.range})` : p.main;
}

/** Kỳ trong ô "Tham số" (Gate 1): phần chữ ở dòng 1, khoảng ngày (nếu có) xuống dòng 2, nhỏ, màu chữ phụ, không ngắt dòng. */
function PeriodValue({ start, end }: { start: string; end: string | undefined }) {
  const p = periodParts(start, end);
  return (
    <>
      <span className="block">{p.main}</span>
      {p.range && <span className="block text-xs leading-4 font-normal whitespace-nowrap text-report-muted">{p.range}</span>}
    </>
  );
}

/** Tham số hiển thị của plan (tham số chỉ có ở một số plan nằm cuối). `words`: kỳ viết bằng chữ (Gate 1). */
function planParamItems(plan: QueryPlan, words = false): [string, ReactNode][] {
  const params = plan.params;
  const m = metricOperation(plan.operations);
  const analysis = m ? metricOpText(m) : null;
  const period = (a: string, b: string | undefined): ReactNode => (words ? <PeriodValue start={a} end={b} /> : `${a} → ${b}`);
  return [
    ["Kỳ", period(params.period_start, params.period_end)],
    ["Grain", params.grain === "month" ? "Tháng" : "Tuần"],
    ["Kênh", channelScope(params)],
    ["Attribution", params.attribution === "linear" ? "Linear" : params.attribution],
    ["Tiền tệ", params.currency],
    ...(hasOp(plan, "compare_period") && params.compare_start
      ? ([["Kỳ so sánh", period(params.compare_start, params.compare_end)]] as [string, ReactNode][])
      : []),
    ...(hasOp(plan, "flag_roas_gap") && params.low_ratio !== undefined
      ? ([["Low ratio", String(params.low_ratio).replace(".", ",")]] as [string, ReactNode][])
      : []),
    ...(analysis ? ([["Phân tích", analysis]] as [string, ReactNode][]) : []),
  ];
}

/** Chấm domain ở header "Các bước" của Gate 1: cùng màu chip domain của thẻ truy vấn (#27272A). */
const STEP_DOMAIN_DOT: Partial<Record<DomainId, string>> = { marketing: "bg-[#27272A] dark:bg-domain-marketing", sales: "bg-[#27272A] dark:bg-domain-sales" };

/** Domain: chấm màu + chữ thường. `flow`: màu chấm của sơ đồ "Các bước" (Gate 1). */
function DomainText({ domain, flow }: { domain: DomainId; flow?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-normal whitespace-nowrap text-fg-subtle">
      <span className={cn("size-1.5 shrink-0 rounded-full", (flow && STEP_DOMAIN_DOT[domain]) || DOMAIN_CLASS[domain]?.dot)} aria-hidden />
      {domainLabel(domain)}
    </span>
  );
}

/** Thêm cho bảng truy vấn. Bảng cuối chừa chỗ cho nút nổi Dev panel: đáy khi mở, bên phải tiêu đề khi thu gọn ở đáy cột. */
const QUERY_BOX = [
  // p-1: chừa 4px quanh các thẻ → viền / bóng LIFT không bị vùng cuộn cắt. Thẻ cao theo nội dung, cả cột cuộn.
  "scrollbar-subtle p-1 tall:overflow-y-auto tall:pb-1! tall:[&_header]:sticky tall:[&_header]:top-0 tall:[&_header]:z-10",
  // Cột cuối: chừa khoảng trống sau thẻ cuối cho nút nổi Dev panel (khoảng trống, không đệm trong thẻ).
  "tall:last:after:block tall:last:after:h-10 tall:last:after:shrink-0 tall:last:after:content-['']",
  CLEAR_FAB_HEADER,
].join(" ");

export const DOMAIN_ICON: Record<DomainId, LucideIcon> = { marketing: Megaphone, sales: ShoppingCart };
/** Badge trạng thái trên header thẻ truy vấn Gate 1: tĩnh (Mẫu / AI chỉnh) và nút (Cần / Đã kiểm tra) cùng cỡ, cao 20px. */
export const BOXED_BADGE = "inline-flex h-5 items-center gap-1 rounded-full border px-2 text-[11px] font-medium whitespace-nowrap";
/** Như BOXED_BADGE nhưng bo 6px: nhãn metadata thuần (Mẫu / AI chỉnh, bộ đếm). */
export const BOXED_TAG = "inline-flex h-5 items-center gap-1 rounded-md border px-2 text-[11px] font-medium whitespace-nowrap";
/** Chip domain trên header thẻ truy vấn Gate 1. */
const BOXED_DOMAIN: Partial<Record<DomainId, string>> = {
  // Hai chip giống hệt nhau, chỉ khác chữ và icon.
  sales: "border-[#27272A] bg-[#27272A] text-white dark:border-transparent dark:bg-domain-sales-soft dark:text-domain-sales",
  marketing: "border-[#27272A] bg-[#27272A] text-white dark:border-transparent dark:bg-domain-marketing-soft dark:text-domain-marketing",
};

/** Thẻ trong bảng "Plan đã chạy" (Gate 2, "Toàn bộ"): mỗi mục kế hoạch, mỗi truy vấn 1 thẻ. */
const CARD = "overflow-hidden rounded-[var(--radius-md)] border border-border bg-surface";

/** Mục của kế hoạch: có `icon` → bảng riêng, không thì là thẻ. */
function PlanSection({ title, icon, index, aside, children }: { title: string; icon?: LucideIcon; index?: number; aside?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(true);
  const id = useId();
  if (icon)
    return (
      <GateBox title={title} icon={icon} index={index} aside={aside} look="report" bodyClassName="px-4 py-3">
        {children}
      </GateBox>
    );
  return (
    <section className={CARD}>
      <FoldRow open={open} onToggle={() => setOpen((v) => !v)} controls={id} className="py-2 hover:bg-canvas">
        <span className="font-semibold">{title}</span>
        {aside}
      </FoldRow>
      <div id={id} hidden={!open} className="px-4 pb-3 text-[13px] leading-5 text-fg">
        {children}
      </div>
    </section>
  );
}

/** "Tóm tắt" của Gate 1: khối rộng toàn khung kiểu "Lời diễn giải" của màn kết quả Manager. */
export function PlanSummary({ plan }: { plan: QueryPlan }) {
  return (
    <section
      data-tour="plan-summary"
      className="flex gap-3 rounded-xl border border-report-line bg-report-summary bg-linear-to-r from-report-sub via-report-summary to-report-chip px-5 py-4"
      aria-labelledby="plan-summary"
    >
      <ScrollText className="mt-0.5 size-5 shrink-0 text-report-title" aria-hidden />
      <div className="min-w-0 text-base leading-7 text-report-body">
        <h2 id="plan-summary" className="text-base leading-7 font-semibold text-report-title">
          Tóm tắt
        </h2>
        <p className="mt-0.5 font-medium whitespace-pre-line text-report-summary-fg">{plan.summary}</p>
      </div>
    </section>
  );
}

/** Icon của từng tham số trong khối "Tham số" (Gate 1); tham số khác → Hash. */
const PARAM_ICON: Record<string, LucideIcon> = {
  Kỳ: CalendarDays,
  Grain: Layers,
  Kênh: LayoutGrid,
  Attribution: FileText,
  "Tiền tệ": Coins,
  "Low ratio": Percent,
  "Kỳ so sánh": CalendarRange,
};

/**
 * "Tham số" của Gate 1: khối rộng toàn khung, các tham số xếp ngang chia đều cột (đủ rộng: tự xuống hàng theo ô ≥ 160px; hẹp: 2 cột).
 * Vạch dọc mảnh chỉ giữa các ô cùng hàng: mỗi ô có viền trái, lưới lệch trái 1px để viền của ô đầu hàng bị cắt.
 */
export function PlanParams({ plan, hidden, className }: { plan: QueryPlan; hidden?: boolean; className?: string }) {
  return (
    <GateBox title="Tham số" icon={SlidersHorizontal} look="report" hidden={hidden} className={className} bodyClassName="overflow-hidden py-4">
      <dl className="-ml-px grid grid-cols-2 gap-y-4 @min-[640px]:[grid-template-columns:repeat(auto-fit,minmax(160px,1fr))]">
        {planParamItems(plan, true).map(([k, v]) => {
          const Icon = PARAM_ICON[k] ?? Hash;
          return (
            <div key={k} className="flex min-w-0 items-center gap-3 border-l border-report-divider px-4">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-report-chip">
                <Icon className="size-[18px] text-report-body" aria-hidden />
              </span>
              <div className="flex min-w-0 flex-col">
                <dt className="text-xs leading-4 text-report-muted">{k}</dt>
                <dd className="mt-0.5 text-sm leading-5 font-bold break-words text-report-title">{v}</dd>
              </div>
            </div>
          );
        })}
      </dl>
    </GateBox>
  );
}

/**
 * Kế hoạch để đọc. Mặc định (Gate 2, "Plan đã chạy"): 3 thẻ Tóm tắt · Tham số · Các bước.
 * `boxed` (Gate 1): chỉ bảng "Các bước" kiểu ReportBox (Tóm tắt: PlanSummary, Tham số: PlanParams, nằm rộng toàn khung phía trên).
 */
export function PlanOverview({ plan, boxed }: { plan: QueryPlan; boxed?: boolean }) {
  return (
    <div className={boxed ? "contents" : "space-y-2"}>
      {!boxed && (
        <>
          <PlanSection title="Tóm tắt">
            <p className="text-justify">{plan.summary}</p>
          </PlanSection>
          <PlanSection title="Tham số">
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1">
              {planParamItems(plan).map(([k, v]) => (
                <Fragment key={k}>
                  <dt className="text-fg-muted">{k}</dt>
                  <dd className="break-words">{v}</dd>
                </Fragment>
              ))}
            </dl>
          </PlanSection>
        </>
      )}
      <PlanSection
        title="Các bước"
        index={0}
        icon={boxed ? ListOrdered : undefined}
        aside={plan.domains.map((d) => (
          <DomainText key={d} domain={d} flow={boxed} />
        ))}
      >
        {boxed ? (
          <StepFlow operations={plan.operations} />
        ) : (
          <ol className="space-y-1">
            {plan.operations.map((o, i) => (
              <li key={i} className="flex gap-2.5">
                <span className="w-4 shrink-0 text-fg-muted tabular-nums">{i + 1}.</span>
                <code className="min-w-0 font-mono text-xs leading-5 break-words">{opText(o)}</code>
              </li>
            ))}
          </ol>
        )}
      </PlanSection>
    </div>
  );
}

/** Tên bước + tham số của bước, tách để vẽ 2 dòng (opText ghép lại thành 1 dòng). */
function opParts(o: Operation): { name: string; args: string } {
  switch (o.op) {
    case "join":
      return { name: o.op, args: `(${o.args.on.join(" × ")}, ${o.args.how})` };
    case "ratio":
      return { name: o.op, args: o.args.name };
    case "compare_period":
      return { name: o.op, args: `(${o.args.base} → ${o.args.target})` };
    case "aggregate":
      return { name: o.op, args: `(${o.args.by.join(" × ")})` };
    default:
      return { name: o.op, args: metricOpText(o) ?? "" };
  }
}

/**
 * "Các bước" của Gate 1: sơ đồ luồng ngang, mỗi bước một thẻ chia đều bề ngang (≥ 180px), mũi tên giữa 2 thẻ; thiếu chỗ thì xuống hàng.
 * Mũi tên nằm trong lề trái của mỗi thẻ; lưới lệch trái đúng bề rộng lề + khung ngoài cắt phần thừa → thẻ đầu mỗi hàng không có mũi tên.
 * Bước không mang domain (contract `Operation` không có) → mọi thẻ nền trắng.
 */
function StepFlow({ operations }: { operations: Operation[] }) {
  return (
    <div className="overflow-hidden">
      <ol className="-ml-8 flex flex-wrap gap-y-3">
        {operations.map((o, i) => {
          const { name, args } = opParts(o);
          return (
            <li key={i} className="relative flex min-w-[212px] flex-1 pl-8">
              <ArrowRight className="absolute top-1/2 left-1.5 size-5 -translate-y-1/2 text-report-muted" aria-hidden />
              <div className="flex w-full min-w-0 flex-col gap-2 rounded-xl border border-report-line bg-report-card p-4">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-full border-[1.5px] border-report-title bg-transparent text-[13px] font-bold text-report-title tabular-nums">
                    {i + 1}
                  </span>
                  <p className="min-w-0 text-[15px] leading-5 font-bold break-words text-report-title">{name}</p>
                </div>
                {args && <p className="text-[13px] leading-5 break-words text-report-label">{args}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function opText(o: Operation): string {
  switch (o.op) {
    case "join":
      return `join (${o.args.on.join(" × ")}, ${o.args.how})`;
    case "ratio":
      return `ratio ${o.args.name}`;
    case "compare_period":
      return `compare_period (${o.args.base} → ${o.args.target})`;
    case "aggregate":
      return `aggregate (${o.args.by.join(" × ")})`;
    default:
      return metricOpText(o) ?? o.op;
  }
}

/** Tiêu đề mục trong thẻ truy vấn: nhỏ, xám; nội dung mới là phần nổi. */
const QUERY_LABEL = "text-xs leading-5 font-medium text-fg-subtle";

const copySql = (sql: string) => navigator.clipboard?.writeText(sql).then(() => toast("Đã sao chép SQL", "success"));

function SqlBlock({ sql, defaultOpen, label = "SQL", boxed }: { sql: string; defaultOpen: boolean; label?: string; boxed?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  if (boxed)
    // Gate 1: hàng thu / mở (mũi tên xoay) + nút "Sao chép" ghost; khối SQL nền xám nhạt, cuộn ngang khi dài.
    return (
      <div>
        <div className="flex h-4 items-center gap-2">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen((v) => !v)}
            className={cn("flex items-center gap-1 rounded-sm hover:text-report-title focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent", BOXED_LABEL)}
          >
            {label}
            <ChevronRight className={cn("size-3.5 transition-transform duration-200 motion-reduce:transition-none", open && "rotate-90")} aria-hidden />
          </button>
          <button
            type="button"
            aria-label="Sao chép SQL"
            onClick={() => copySql(sql)}
            className="-my-1 ml-auto inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-xs text-report-label hover:bg-report-chip hover:text-report-title focus-visible:outline-2 focus-visible:outline-accent"
          >
            <Copy className="size-3.5" aria-hidden />
            Sao chép
          </button>
        </div>
        <pre id={id} hidden={!open} className={cn("mt-1.5 overflow-x-auto font-mono text-xs leading-5 whitespace-pre text-report-title dark:text-[#DCE6F2]", BOXED_FRAME)}>
          {prettySql(sql)}
        </pre>
      </div>
    );
  return (
    <Collapsible
      title={<span className={QUERY_LABEL}>{label}</span>}
      defaultOpen={defaultOpen}
      right={
        <button
          type="button"
          aria-label="Sao chép SQL"
          onClick={() => copySql(sql)}
          className="ml-auto inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"
        >
          <Copy className="size-3.5" aria-hidden />
          Sao chép
        </button>
      }
    >
      <pre className="overflow-x-auto rounded-[var(--radius-md)] bg-canvas px-3 py-2.5 font-mono text-xs leading-5 whitespace-pre-wrap dark:bg-[#0F2A4F] dark:text-[#DCE6F2]">{prettySql(sql)}</pre>
    </Collapsible>
  );
}

function DiffBlock({ diff, boxed }: { diff: string; boxed?: boolean }) {
  if (boxed)
    return (
      <pre className="overflow-x-auto rounded-lg border border-report-line bg-report-sub py-2 font-mono text-xs leading-5 dark:text-[#DCE6F2]">
        {parseDiff(diff).map((l, i) => (
          <div
            key={i}
            className={cn(
              "px-3 whitespace-pre-wrap",
              // Không dùng xanh lá: dòng thêm nền xám nhạt chữ đậm, dòng xoá chữ xám gạch ngang.
              l.type === "add" ? "bg-report-chip font-medium text-report-title dark:bg-[#30D158]/12 dark:text-[#86EFAC]" : l.type === "del" ? "text-report-muted dark:text-[#FCA5A5]" : "text-report-muted",
            )}
          >
            <span className={cn("mr-2 select-none", l.type === "add" && "font-bold text-report-title dark:text-[#86EFAC]")}>{l.type === "add" ? "+" : l.type === "del" ? "−" : " "}</span>
            <span className={cn(l.type === "del" && "line-through")}>{l.text}</span>
          </div>
        ))}
      </pre>
    );
  return (
    <pre className="overflow-x-auto rounded-[var(--radius-md)] bg-canvas py-1 font-mono text-xs leading-5 dark:bg-[#0F2A4F] dark:text-[#DCE6F2]">
      {parseDiff(diff).map((l, i) => (
        <div
          key={i}
          className={cn(
            "px-3 whitespace-pre-wrap",
            l.type === "add" && "bg-diff-add text-diff-add-fg",
            l.type === "del" && "bg-diff-del text-diff-del-fg",
            l.type !== "add" && l.type !== "del" && "text-fg-muted", // dòng giữ nguyên: xám
          )}
        >
          <span className="mr-2 select-none">{l.type === "add" ? "+" : l.type === "del" ? "−" : " "}</span>
          {l.text}
        </div>
      ))}
    </pre>
  );
}

/** Trạng thái truy vấn: cam = cần làm, xanh lá = đã xong, trắng = không cần làm gì. Nền đặc → nổi trên nền màu domain. */
function QueryStatus({ variant, ticked, readonly, small, boxed }: { variant: boolean; ticked?: boolean; readonly?: boolean; small?: boolean; boxed?: boolean }) {
  if (boxed) {
    const [text, look] =
      !variant || readonly
        ? [variant ? "AI chỉnh" : "Mẫu", "border-transparent bg-report-chip text-report-label"]
        : ticked
          ? ["Đã kiểm tra", "border-[#BBE5C8] bg-[#EAF8EF] text-[#15803D] dark:border-[#30D158]/30 dark:bg-[#30D158]/15 dark:text-[#4ADE80]"]
          : ["Cần kiểm tra", "border-[#FBD5B5] bg-[#FFF5E8] text-[#C2410C] dark:border-[#FF9F0A]/30 dark:bg-[#FF9F0A]/15 dark:text-[#FDBA74]"];
    return <span className={cn(!variant || readonly ? BOXED_TAG : BOXED_BADGE, look)}>{text}</span>;
  }
  const [label, tone] =
    !variant || readonly
      ? [variant ? "AI chỉnh" : "Mẫu", cn(small ? "bg-surface" : "bg-divider", "text-kind-template")]
      : ticked
        ? ["Đã kiểm tra", "bg-success text-white"]
        : ["Cần kiểm tra", "bg-kind-variant text-white"];
  const tag = !variant || readonly;
  return (
    <span className={cn(small ? (tag ? BOX_TAG : BOX_PILL) : cn(tag ? "rounded-md" : "rounded-full", "px-2 text-xs leading-5 font-medium whitespace-nowrap"), tone)}>{label}</span>
  );
}

/** Truy vấn gom theo domain; `boxed`: mỗi domain 1 khối, mặc định mỗi truy vấn 1 thẻ (thứ tự khối = thứ tự truy vấn đầu tiên của domain). */
export function QueryBlocks({
  queries,
  boxed,
  divider,
  render,
}: {
  queries: PreparedQuery[];
  boxed?: boolean;
  /** Thanh kéo sau khối thứ `index`. */
  divider?(index: number): ReactNode;
  render(q: PreparedQuery, index: number): ReactNode;
}) {
  const domains = [...new Set(queries.map((q) => q.domain))];
  return (
    <div className={boxed ? "contents" : "space-y-2"}>
      {domains.map((d, n) => (
        <Fragment key={d}>
          {n > 0 && divider?.(n - 1)}
          <div
            // Gate 1: mỗi truy vấn một thẻ riêng (QueryRow boxed), cách nhau 12px; khối domain chỉ là cột trong suốt để chia chiều cao / cuộn.
            className={boxed ? cn("gate-box flex flex-col gap-3", FIT_BOX, QUERY_BOX) : "space-y-2"}
            style={boxed ? fitStyle(n) : undefined}
          >
            {queries.map((q, i) => q.domain === d && render(q, i))}
          </div>
        </Fragment>
      ))}
    </div>
  );
}

/** Nhãn mục trong thẻ truy vấn Gate 1 (Lý do · Thay đổi của AI · SQL): một kiểu, đặt trên nội dung cách 6px. */
export const BOXED_LABEL = "text-xs leading-4 font-semibold text-report-muted";
/** Khung nội dung trong thẻ truy vấn Gate 1 (Lý do · diff · SQL). */
export const BOXED_FRAME = "rounded-lg border border-report-line bg-report-sub px-3 py-2.5";

/**
 * Nội dung một truy vấn: vì sao sửa → sửa gì → `children` (ô xác nhận) → SQL đầy đủ và thông tin mẫu.
 * `boxed` (Gate 1): khối "Lý do" nền xám nhạt, diff / SQL khung bo 8px, chân thẻ là thông tin mẫu có kẻ trên.
 */
function QueryDetail({ query, overBudget, boxed, children }: { query: PreparedQuery; overBudget?: boolean; boxed?: boolean; children?: ReactNode }) {
  const variant = query.kind === "variant";
  const meta = (
    <>
      Mẫu <code>{query.template_id}</code> v{query.template_version} · {query.source} ·{" "}
      <span className={cn(overBudget && "font-semibold text-danger")}>~{formatInt(query.est_cost.rows_scanned)} dòng quét</span>
    </>
  );
  if (boxed)
    return (
      <>
        {variant && query.variant_reason && (
          <div>
            <h3 className={cn(BOXED_LABEL, "mb-1.5")}>Lý do</h3>
            <p className={cn("text-[13px] leading-5 break-words text-report-title", BOXED_FRAME)}>{query.variant_reason}</p>
          </div>
        )}
        {variant && query.diff_from_template && (
          <div>
            <h3 className={cn(BOXED_LABEL, "mb-1.5")}>Thay đổi của AI</h3>
            <DiffBlock diff={query.diff_from_template} boxed />
          </div>
        )}
        {children}
        <SqlBlock sql={query.sql} defaultOpen={!variant} label={variant ? "SQL đầy đủ" : "SQL"} boxed />
        <p className="border-t border-report-divider pt-3 text-xs leading-5 break-words text-report-muted">{meta}</p>
      </>
    );
  return (
    <>
      {variant && query.variant_reason && (
        <p className="break-words">
          <span className={QUERY_LABEL}>Lý do:</span> {query.variant_reason}
        </p>
      )}
      {variant && query.diff_from_template && (
        <div>
          <h3 className={cn(QUERY_LABEL, "mb-1")}>Thay đổi của AI</h3>
          <DiffBlock diff={query.diff_from_template} />
        </div>
      )}
      {children}
      <div className={cn("space-y-1.5", variant && "border-t border-border pt-2")}>
        <SqlBlock sql={query.sql} defaultOpen={!variant} label={variant ? "SQL đầy đủ" : "SQL"} />
        <p className="text-xs leading-5 break-words text-fg-muted">{meta}</p>
      </div>
    </>
  );
}

/** Phần kế hoạch và truy vấn đã tạo ra một bảng thô. Bước ghép 2 domain, tính ROAS, so sánh… chạy sau nên không có ở đây. */
export function TableSource({ plan, query }: { plan: QueryPlan; query: PreparedQuery }) {
  // SQL mẫu: chỉ Marketing lọc theo kênh, chỉ Sales phân bổ doanh thu theo attribution.
  const used = ["Grain", query.domain === "marketing" ? "Kênh" : "Attribution", "Tiền tệ"];
  const items = [["Kỳ", query.period], ...planParamItems(plan).filter(([k]) => used.includes(k))];
  const steps = plan.operations.filter((o) => o.op === "aggregate");
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] text-[13px] leading-5 text-fg @min-[900px]:grid-cols-[minmax(0,1fr)_minmax(0,2.5fr)]">
      <section className="px-4 pt-3 pb-4">
        <h3 className="mb-2 font-semibold">Kế hoạch</h3>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1">
          {items.map(([k, v]) => (
            <Fragment key={k}>
              <dt className="text-fg-muted">{k}</dt>
              <dd className="break-words">{v}</dd>
            </Fragment>
          ))}
          {steps.map((o, i) => (
            <Fragment key={i}>
              <dt className="text-fg-muted">Bước</dt>
              <dd>
                <code className="font-mono text-xs leading-5 break-words">{opText(o)}</code>
              </dd>
            </Fragment>
          ))}
        </dl>
      </section>
      <section className="space-y-2 border-border px-4 pt-3 pb-4 @max-[900px]:border-t @min-[900px]:border-l">
        <h3 className="flex items-center gap-2 font-semibold">
          Truy vấn <span className="font-mono font-normal text-fg-subtle">{query.query_id}</span>
          {query.kind === "variant" && <QueryStatus variant readonly />}
        </h3>
        <QueryDetail query={query} />
      </section>
    </div>
  );
}

/** Một truy vấn = 1 hàng thu gọn được, hàng tiêu đề nền màu domain. `readonly`: plan đã chạy, không còn gì để tick. */
export function QueryRow({
  query,
  defaultOpen,
  overBudget,
  ticked,
  onTick,
  highlight,
  readonly,
  boxed,
}: {
  query: PreparedQuery;
  defaultOpen?: boolean;
  overBudget?: boolean;
  ticked?: boolean;
  onTick?(v: boolean): void;
  highlight?: boolean;
  readonly?: boolean;
  boxed?: boolean;
}) {
  const variant = query.kind === "variant";
  const [open, setOpen] = useState(!!defaultOpen);
  const id = useId();
  // Backend báo còn thiếu tick → mở ra để thấy ô tick.
  useEffect(() => {
    if (highlight) setOpen(true);
  }, [highlight]);
  const tick = variant && !readonly && onTick && (
    <label
      className={cn(
        "flex w-fit cursor-pointer items-center gap-2 py-1 font-medium transition-colors",
        boxed ? cn("text-sm", ticked ? "text-[#15803D] dark:text-[#4ADE80]" : "text-report-title") : ticked ? "text-success" : "text-kind-variant",
      )}
    >
      <input
        type="checkbox"
        checked={!!ticked}
        onChange={(e) => onTick(e.target.checked)}
        className={cn("size-4", boxed ? "rounded-[4px] accent-[#18181B] dark:accent-[#DCE6F2]" : "accent-[var(--color-success)]")}
      />
      Tôi đã kiểm tra truy vấn này
      {boxed && ticked && <Check className="size-4" aria-hidden />}
    </label>
  );

  if (boxed) {
    // Gate 1 (phần "Truy vấn" và "Toàn bộ"): thẻ trắng LIFT bo 12px; header trắng 44px: chip domain · mã · kỳ | trạng thái · mũi tên.
    const Icon = DOMAIN_ICON[query.domain] ?? Database;
    const checkable = variant && !readonly && !!onTick;
    return (
      <section
        id={readonly ? undefined : `q-${query.query_id}`}
        className={cn(
          "shrink-0 overflow-hidden bg-report-card",
          LIFT,
          highlight && "outline-2 -outline-offset-2 outline-danger",
        )}
      >
        {/* Hàng tiêu đề: nút thu / mở (h2 > button, phủ cả hàng bằng after:) và nút trạng thái nằm trên lớp đó → không lồng nút trong nút. */}
        {/* Như header của GateBox look="report": cao 44px, px-4, kẻ dưới #F4F4F5 khi mở. */}
        <header className={cn("relative flex h-11 shrink-0 items-center gap-3 bg-report-card px-4 hover:bg-report-hover", open && "border-b border-report-divider")}>
          <h2 className="flex min-w-0 flex-1">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={id}
              onClick={() => setOpen((v) => !v)}
              className="flex min-w-0 items-center gap-2.5 text-left outline-none after:absolute after:inset-0 focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-accent"
            >
              <span
                className={cn(
                  "inline-flex shrink-0 items-center gap-1 rounded-md border px-2 text-xs leading-[18px] font-semibold",
                  BOXED_DOMAIN[query.domain] ?? "border-report-line bg-report-chip text-report-label",
                )}
              >
                <Icon className="size-3.5" aria-hidden />
                {domainLabel(query.domain)}
              </span>
              <span className="shrink-0 text-sm leading-5 font-semibold text-report-title">{periodTitle(query.period)}</span>
              <span className="min-w-0 truncate font-mono text-xs text-report-muted">{query.query_id}</span>
              {overBudget && <AlertTriangle className="size-4 shrink-0 text-danger" aria-label="Quét vượt ngưỡng" />}
            </button>
          </h2>
          <span className="relative z-10 flex shrink-0 items-center gap-3">
            {checkable ? (
              // Biến thể cần kiểm: chính badge là nút đánh dấu đã kiểm tra (bấm lại để bỏ); không thu / mở thẻ.
              <button
                type="button"
                aria-pressed={!!ticked}
                title={ticked ? "Bấm để bỏ đánh dấu" : "Bấm để đánh dấu đã kiểm tra"}
                onClick={(e) => {
                  e.stopPropagation();
                  onTick?.(!ticked);
                }}
                className={cn(
                  BOXED_BADGE,
                  "cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent",
                  ticked
                    ? "border-[#BBF7D0] bg-[#EAF8EF] text-[#15803D] hover:border-[#86EFAC] dark:border-[#30D158]/30 dark:bg-[#30D158]/15 dark:text-[#4ADE80] dark:hover:border-[#30D158]/50"
                    : "border-[#FED7AA] bg-[#FFF5E8] text-[#C2410C] hover:border-[#FDBA74] dark:border-[#FF9F0A]/30 dark:bg-[#FF9F0A]/15 dark:text-[#FDBA74] dark:hover:border-[#FF9F0A]/50",
                )}
              >
                {ticked ? <CheckCircle2 className="size-3" aria-hidden /> : <Circle className="size-3" aria-hidden />}
                {ticked ? "Đã kiểm tra" : "Cần kiểm tra"}
              </button>
            ) : (
              <QueryStatus variant={variant} ticked={ticked} readonly={readonly} boxed />
            )}
            <ChevronUp
              className={cn("pointer-events-none size-4 text-report-faint transition-transform duration-200 motion-reduce:transition-none", !open && "rotate-180")}
              aria-hidden
            />
          </span>
        </header>
        <div id={id} hidden={!open} className="space-y-4 p-4 text-[13px] leading-5 text-report-title">
          {/* Gate 1: đánh dấu đã kiểm tra bằng badge trên hàng tiêu đề, không còn ô tick trong thân. */}
          <QueryDetail query={query} overBudget={overBudget} boxed />
        </div>
      </section>
    );
  }

  return (
    <section id={readonly ? undefined : `q-${query.query_id}`} className={cn(CARD, highlight && "outline-2 -outline-offset-2 outline-danger")}>
      <FoldRow open={open} onToggle={() => setOpen((v) => !v)} controls={id} className="py-2 hover:bg-canvas" right={<QueryStatus variant={variant} ticked={ticked} readonly={readonly} />}>
        <span className={cn("shrink-0 font-semibold", DOMAIN_CLASS[query.domain]?.text)}>{domainLabel(query.domain)}</span>
        <span className="min-w-0 truncate font-mono text-fg">{query.query_id}</span>
        <span className="shrink-0 text-xs text-fg-subtle">{query.period}</span>
        {overBudget && <AlertTriangle className="size-4 shrink-0 text-danger" aria-label="Quét vượt ngưỡng" />}
      </FoldRow>
      <div id={id} hidden={!open} className="scrollbar-subtle min-h-0 space-y-3 tall:overflow-y-auto px-4 pt-2.5 pb-3 text-[13px] leading-5 text-fg">
        <QueryDetail query={query} overBudget={overBudget}>
          {tick}
        </QueryDetail>
      </div>
    </section>
  );
}
