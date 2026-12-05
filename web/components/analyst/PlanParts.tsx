"use client";
import { Fragment, useEffect, useId, useState, type ReactNode } from "react";
import { AlertTriangle, Copy, Database, FileText, ListOrdered, Megaphone, ShoppingCart, SlidersHorizontal, type LucideIcon } from "lucide-react";
import type { DomainId, Operation, PreparedQuery, QueryPlan } from "@/lib/contract";
import { channelScope, hasOp } from "@/lib/ticket-selectors";
import { parseDiff, prettySql } from "@/lib/evidence";
import { DOMAIN_CLASS, domainLabel } from "@/lib/copy";
import { formatInt } from "@/lib/format";
import { metricOpText, metricOperation } from "@/lib/metric";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/cn";
import { Collapsible } from "@/components/ui";
import { BOX, BOX_PILL, CLEAR_FAB_HEADER, FIT_BOX, FoldRow, GateBox, fitStyle } from "./GateBoxes";

/** Tham số hiển thị của plan (tham số chỉ có ở một số plan nằm cuối). */
function planParamItems(plan: QueryPlan): [string, string][] {
  const params = plan.params;
  const m = metricOperation(plan.operations);
  const analysis = m ? metricOpText(m) : null;
  return [
    ["Kỳ", `${params.period_start} → ${params.period_end}`],
    ["Grain", params.grain === "month" ? "Tháng" : "Tuần"],
    ["Kênh", channelScope(params)],
    ["Attribution", params.attribution === "linear" ? "Linear" : params.attribution],
    ["Tiền tệ", params.currency],
    ...(hasOp(plan, "compare_period") && params.compare_start
      ? ([["Kỳ so sánh", `${params.compare_start} → ${params.compare_end}`]] as [string, string][])
      : []),
    ...(hasOp(plan, "flag_roas_gap") && params.low_ratio !== undefined
      ? ([["Low ratio", String(params.low_ratio).replace(".", ",")]] as [string, string][])
      : []),
    ...(analysis ? ([["Phân tích", analysis]] as [string, string][]) : []),
  ];
}

/** Domain: chấm màu + chữ thường. */
function DomainText({ domain }: { domain: DomainId }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-normal whitespace-nowrap text-fg-subtle">
      <span className={cn("size-1.5 shrink-0 rounded-full", DOMAIN_CLASS[domain]?.dot)} aria-hidden />
      {domainLabel(domain)}
    </span>
  );
}

/** Thêm cho bảng truy vấn. Bảng cuối chừa chỗ cho nút nổi Dev panel: đáy khi mở, bên phải tiêu đề khi thu gọn ở đáy cột. */
const QUERY_BOX = [
  "scrollbar-subtle tall:overflow-y-auto tall:pb-0! tall:[&_h2]:sticky tall:[&_h2]:top-0 tall:[&_h2]:z-10",
  "tall:last:[&>section:only-child>div]:pb-12 tall:last:has-[section+section]:has-[h2>button[aria-expanded=true]]:after:h-12 tall:last:has-[section+section]:after:shrink-0 tall:last:has-[section+section]:after:content-['']",
  CLEAR_FAB_HEADER,
].join(" ");

export const DOMAIN_ICON: Record<DomainId, LucideIcon> = { marketing: Megaphone, sales: ShoppingCart };

/** Thẻ trong bảng "Plan đã chạy" (Gate 2, "Toàn bộ"): mỗi mục kế hoạch, mỗi truy vấn 1 thẻ. */
const CARD = "overflow-hidden rounded-[var(--radius-md)] border border-border bg-surface";

/** Mục của kế hoạch: có `icon` → bảng riêng, không thì là thẻ. */
function PlanSection({ title, icon, index, aside, children }: { title: string; icon?: LucideIcon; index?: number; aside?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(true);
  const id = useId();
  if (icon)
    return (
      <GateBox title={title} icon={icon} index={index} aside={aside}>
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

/** Kế hoạch để đọc: Tóm tắt · Tham số · Các bước. `boxed`: 3 bảng riêng (Gate 1); mặc định 3 thẻ (Gate 2). `divider(i)`: thanh kéo sau bảng i. */
export function PlanOverview({ plan, boxed, divider }: { plan: QueryPlan; boxed?: boolean; divider?(index: number): ReactNode }) {
  return (
    <div className={boxed ? "contents" : "space-y-2"}>
      <PlanSection title="Tóm tắt" icon={boxed ? FileText : undefined}>
        <p className="text-justify">{plan.summary}</p>
      </PlanSection>
      {divider?.(0)}
      <PlanSection title="Tham số" icon={boxed ? SlidersHorizontal : undefined} index={1}>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1">
          {planParamItems(plan).map(([k, v]) => (
            <Fragment key={k}>
              <dt className="text-fg-muted">{k}</dt>
              <dd className="break-words">{v}</dd>
            </Fragment>
          ))}
        </dl>
      </PlanSection>
      {divider?.(1)}
      <PlanSection
        title="Các bước"
        index={2}
        icon={boxed ? ListOrdered : undefined}
        aside={plan.domains.map((d) => (
          <DomainText key={d} domain={d} />
        ))}
      >
        <ol className="space-y-1">
          {plan.operations.map((o, i) => (
            <li key={i} className="flex gap-2.5">
              <span className="w-4 shrink-0 text-fg-muted tabular-nums">{i + 1}.</span>
              <code className="min-w-0 font-mono text-xs leading-5 break-words">{opText(o)}</code>
            </li>
          ))}
        </ol>
      </PlanSection>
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

function SqlBlock({ sql, defaultOpen, label = "SQL" }: { sql: string; defaultOpen: boolean; label?: string }) {
  return (
    <Collapsible
      title={<span className={QUERY_LABEL}>{label}</span>}
      defaultOpen={defaultOpen}
      right={
        <button
          type="button"
          aria-label="Sao chép SQL"
          onClick={() => {
            navigator.clipboard?.writeText(sql).then(() => toast("Đã sao chép SQL", "success"));
          }}
          className="ml-auto inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"
        >
          <Copy className="size-3.5" aria-hidden />
          Sao chép
        </button>
      }
    >
      <pre className="overflow-x-auto rounded-[var(--radius-md)] bg-canvas px-3 py-2.5 font-mono text-xs leading-5 whitespace-pre-wrap">{prettySql(sql)}</pre>
    </Collapsible>
  );
}

function DiffBlock({ diff }: { diff: string }) {
  return (
    <pre className="overflow-x-auto rounded-[var(--radius-md)] bg-canvas py-1 font-mono text-xs leading-5">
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
function QueryStatus({ variant, ticked, readonly, small }: { variant: boolean; ticked?: boolean; readonly?: boolean; small?: boolean }) {
  const [label, tone] =
    !variant || readonly
      ? [variant ? "AI chỉnh" : "Mẫu", cn(small ? "bg-surface" : "bg-divider", "text-kind-template")]
      : ticked
        ? ["Đã kiểm tra", "bg-success text-white"]
        : ["Cần kiểm tra", "bg-kind-variant text-white"];
  return <span className={cn(small ? BOX_PILL : "rounded-full px-2 text-xs leading-5 font-medium whitespace-nowrap", tone)}>{label}</span>;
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
            className={boxed ? cn("divide-y divide-border", BOX, FIT_BOX, QUERY_BOX) : "space-y-2"}
            style={boxed ? fitStyle(n) : undefined}
          >
            {queries.map((q, i) => q.domain === d && render(q, i))}
          </div>
        </Fragment>
      ))}
    </div>
  );
}

/** Nội dung một truy vấn: vì sao sửa → sửa gì → `children` (ô xác nhận) → SQL đầy đủ và thông tin mẫu. */
function QueryDetail({ query, overBudget, children }: { query: PreparedQuery; overBudget?: boolean; children?: ReactNode }) {
  const variant = query.kind === "variant";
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
        <p className="text-xs leading-5 break-words text-fg-muted">
          Mẫu <code>{query.template_id}</code> v{query.template_version} · {query.source} ·{" "}
          <span className={cn(overBudget && "font-semibold text-danger")}>~{formatInt(query.est_cost.rows_scanned)} dòng quét</span>
        </p>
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
  return (
    <section id={readonly ? undefined : `q-${query.query_id}`} className={cn(boxed ? "tall:only:flex tall:only:min-h-0 tall:only:flex-col" : CARD, highlight && "outline-2 -outline-offset-2 outline-danger")}>
      <FoldRow
        open={open}
        onToggle={() => setOpen((v) => !v)}
        controls={id}
        icon={boxed ? (DOMAIN_ICON[query.domain] ?? Database) : undefined}
        className={boxed ? cn("h-[25px] hover:brightness-[0.98]", DOMAIN_CLASS[query.domain]?.chip ?? "bg-divider") : "py-2 hover:bg-canvas"}
        right={<QueryStatus variant={variant} ticked={ticked} readonly={readonly} small={boxed} />}
      >
        <span className={cn("shrink-0 font-semibold", !boxed && DOMAIN_CLASS[query.domain]?.text)}>{domainLabel(query.domain)}</span>
        <span className="min-w-0 truncate font-mono text-fg">{query.query_id}</span>
        <span className="shrink-0 text-xs text-fg-subtle">{query.period}</span>
        {overBudget && <AlertTriangle className="size-4 shrink-0 text-danger" aria-label="Quét vượt ngưỡng" />}
      </FoldRow>
      <div id={id} hidden={!open} className="scrollbar-subtle min-h-0 space-y-3 tall:overflow-y-auto px-4 pt-2.5 pb-3 text-[13px] leading-5 text-fg">
        <QueryDetail query={query} overBudget={overBudget}>
          {variant && !readonly && onTick && (
            <label
              className={cn(
                "flex w-fit cursor-pointer items-center gap-2 py-1 font-medium transition-colors",
                ticked ? "text-success" : "text-kind-variant",
              )}
            >
              <input type="checkbox" checked={!!ticked} onChange={(e) => onTick(e.target.checked)} className="size-4 accent-[var(--color-success)]" />
              Tôi đã kiểm tra truy vấn này
            </label>
          )}
        </QueryDetail>
      </div>
    </section>
  );
}
