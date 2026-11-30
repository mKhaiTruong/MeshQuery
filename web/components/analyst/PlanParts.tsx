"use client";
import { useState } from "react";
import { AlertTriangle, Copy, FileCode2, GitBranch } from "lucide-react";
import type { Operation, PlanParams, PreparedQuery, QueryPlan } from "@/lib/contract";
import { channelScope, hasOp } from "@/lib/ticket-selectors";
import { parseDiff, prettySql } from "@/lib/evidence";
import { formatInt } from "@/lib/format";
import { metricOpText, metricOperation } from "@/lib/metric";
import { toast } from "@/lib/toast";
import { cn } from "@/lib/cn";
import { Collapsible, DomainChip, SectionTitle } from "@/components/ui";

export function PlanDetails({ plan }: { plan: QueryPlan }) {
  return (
    <div className="space-y-4">
      <div>
        <SectionTitle>Tóm tắt kế hoạch</SectionTitle>
        <p className="text-sm leading-6">{plan.summary}</p>
      </div>
      <ParamsGrid
        params={plan.params}
        hasFlag={hasOp(plan, "flag_roas_gap")}
        hasCompare={hasOp(plan, "compare_period")}
        analysis={(() => {
          const m = metricOperation(plan.operations);
          return m ? metricOpText(m) : null;
        })()}
      />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-xs font-semibold tracking-wide text-fg-subtle uppercase">Domain</span>
        {plan.domains.map((d) => (
          <DomainChip key={d} domain={d} />
        ))}
      </div>
      <div>
        <SectionTitle>Các bước xử lý (code)</SectionTitle>
        <OperationChain ops={plan.operations} />
      </div>
    </div>
  );
}

function ParamsGrid({
  params,
  hasFlag,
  hasCompare,
  analysis,
}: {
  params: PlanParams;
  hasFlag: boolean;
  hasCompare: boolean;
  /** Op INT-02 (query / rank / filter / trend), vd "Top 3 Reconciled ROAS · cao nhất". */
  analysis: string | null;
}) {
  const items: [string, string][] = [
    ...(analysis ? ([["Phân tích", analysis]] as [string, string][]) : []),
    ["Grain", params.grain === "month" ? "Tháng" : "Tuần"],
    ["Kỳ", `${params.period_start} → ${params.period_end}`],
    ...(hasCompare && params.compare_start ? ([["Kỳ so sánh", `${params.compare_start} → ${params.compare_end}`]] as [string, string][]) : []),
    ["Kênh", channelScope(params)],
    ["Attribution", params.attribution === "linear" ? "Linear" : params.attribution],
    ...(hasFlag && params.low_ratio !== undefined ? ([["Low ratio", String(params.low_ratio).replace(".", ",")]] as [string, string][]) : []),
    ["Tiền tệ", params.currency],
  ];
  return (
    <div className="rounded-[var(--radius-md)] border border-border bg-canvas px-4 py-3">
      <SectionTitle>Tham số</SectionTitle>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm md:grid-cols-3">
        {items.map(([k, v]) => (
          <div key={k} className="flex gap-2">
            <dt className="text-fg-muted">{k}:</dt>
            <dd className="font-medium">{v}</dd>
          </div>
        ))}
      </dl>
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

function OperationChain({ ops }: { ops: Operation[] }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      {ops.map((o, i) => (
        <span key={i} className="inline-flex items-center gap-1.5">
          {i > 0 && <span className="text-fg-muted">→</span>}
          <code className="rounded bg-divider px-1.5 py-0.5">{opText(o)}</code>
        </span>
      ))}
    </div>
  );
}

export function KindBadge({ kind }: { kind: PreparedQuery["kind"] }) {
  return kind === "variant" ? (
    <span className="inline-flex items-center gap-1 rounded-md bg-kind-variant-soft px-2 py-0.5 text-[11px] font-semibold text-kind-variant">
      <GitBranch className="size-3" aria-hidden />
      Biến thể
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 rounded-md bg-kind-template-soft px-2 py-0.5 text-[11px] font-semibold text-kind-template">
      <FileCode2 className="size-3" aria-hidden />
      Mẫu
    </span>
  );
}

export function SqlBlock({ sql, defaultOpen, label = "SQL" }: { sql: string; defaultOpen: boolean; label?: string }) {
  return (
    <Collapsible
      title={label}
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

export function DiffBlock({ diff }: { diff: string }) {
  return (
    <pre className="overflow-x-auto rounded-[var(--radius-md)] border border-border font-mono text-xs leading-5">
      {parseDiff(diff).map((l, i) => (
        <div
          key={i}
          className={cn(
            "px-3 whitespace-pre-wrap",
            l.type === "add" && "bg-diff-add text-diff-add-fg",
            l.type === "del" && "bg-diff-del text-diff-del-fg",
          )}
        >
          <span className="mr-2 select-none">{l.type === "add" ? "+" : l.type === "del" ? "−" : " "}</span>
          {l.text}
        </div>
      ))}
    </pre>
  );
}

export function QueryCard({
  query,
  defaultOpen,
  overBudget,
  ticked,
  onTick,
  highlight,
  readonly,
}: {
  query: PreparedQuery;
  defaultOpen: boolean;
  overBudget?: boolean;
  ticked?: boolean;
  onTick?(v: boolean): void;
  highlight?: boolean;
  readonly?: boolean;
}) {
  const variant = query.kind === "variant";
  const [id] = useState(() => `tick-${query.query_id}`);
  return (
    <div
      id={`q-${query.query_id}`}
      className={cn(
        "space-y-3 rounded-[var(--radius-lg)] border bg-surface p-4",
        variant ? "border-[1.5px] border-kind-variant" : "border-border",
        highlight && "ring-2 ring-danger",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold">{query.query_id}</span>
        <DomainChip domain={query.domain} />
        <span className="text-xs text-fg-subtle">{query.period}</span>
        <div className="flex-1" />
        <KindBadge kind={query.kind} />
      </div>
      <p className="flex flex-wrap items-center gap-1 text-xs text-fg-muted">
        {variant ? "Từ mẫu " : ""}
        <code>{query.template_id}</code> v{query.template_version} · {query.source} ·{" "}
        <span className={cn("inline-flex items-center gap-1", overBudget && "font-semibold text-danger")}>
          {overBudget && <AlertTriangle className="size-3.5" aria-hidden />}~{formatInt(query.est_cost.rows_scanned)} dòng quét
        </span>
      </p>
      {variant && (
        <>
          {query.variant_reason && (
            <p className="text-sm">
              <span className="font-medium">Lý do chỉnh:</span> {query.variant_reason}
            </p>
          )}
          {query.diff_from_template && (
            <div>
              <div className="mb-1 text-xs font-medium text-fg-subtle">Thay đổi so với mẫu</div>
              <DiffBlock diff={query.diff_from_template} />
            </div>
          )}
        </>
      )}
      <SqlBlock sql={query.sql} defaultOpen={defaultOpen && !variant} label={variant ? "SQL đầy đủ" : "SQL"} />
      {variant && !readonly && onTick && (
        <label htmlFor={id} className="flex items-center gap-2 border-t border-divider pt-3 text-sm font-medium">
          <input id={id} type="checkbox" checked={!!ticked} onChange={(e) => onTick(e.target.checked)} className="size-4" />
          Tôi đã kiểm tra truy vấn này
        </label>
      )}
    </div>
  );
}
