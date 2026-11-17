"use client";
import { useState } from "react";
import { AlertTriangle, HelpCircle, RotateCcw, ShieldAlert, XOctagon } from "lucide-react";
import { DOMAINS, type DomainId, type RawResult, type TurnError } from "@/lib/contract";
import { cn } from "@/lib/cn";
import { ERROR_UI, TONE_CLASS } from "@/lib/copy";
import { domainLabels } from "@/lib/turn-selectors";
import { Button, Chip, Collapsible, Tabs } from "@/components/common/ui";
import { DataTable, DomainBadge, ExportCsvButton, Markdown, ReadOnlyBadge, SqlBlock } from "@/components/common/data";

function RawResultTabs({ results }: { results: RawResult[] }) {
  const [tab, setTab] = useState(results[0]?.domain);
  if (!results.length) return null;
  const current = results.find((r) => r.domain === tab) ?? results[0];
  return (
    <div className="space-y-3 rounded-[var(--radius-md)] border border-border bg-surface p-4">
      {results.length > 1 ? (
        <Tabs<DomainId> tabs={results.map((r) => ({ id: r.domain, label: DOMAINS[r.domain].label }))} value={current.domain} onChange={setTab} />
      ) : (
        <DomainBadge domain={current.domain} showEngine />
      )}
      <DataTable table={current.table} />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-muted">
        <span>
          Nguồn: <code className="font-mono">{current.source.table}</code> ({current.source.label})
        </span>
        <ExportCsvButton table={current.table} filename={`meshquery-tho-${current.domain}`} />
      </div>
      <Collapsible title="SQL" right={<ReadOnlyBadge />}>
        <SqlBlock sql={current.sql} />
      </Collapsible>
    </div>
  );
}

function BudgetOver({ used, limit }: { used: number; limit: number }) {
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="text-fg-subtle">
        Cần <b className="text-fg">{used}</b> truy vấn, giới hạn <b className="text-fg">{limit}</b>
      </span>
      <span className="h-2 w-40 overflow-hidden rounded-full bg-surface ring-1 ring-border">
        <span className="block h-full w-full rounded-full bg-warning" />
      </span>
    </div>
  );
}

function Body({ error, onSuggestion }: { error: TurnError; onSuggestion(p: string): void }) {
  switch (error.kind) {
    case "clarify":
      return (
        <div className="flex flex-wrap gap-2">
          {error.options.map((o) => (
            <Chip key={o.label} onClick={() => onSuggestion(o.prompt)}>
              {o.label}
            </Chip>
          ))}
        </div>
      );
    case "unsafe_request":
      return null;
    case "out_of_scope":
      return (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-3">
            {error.supported_domains.map((d) => (
              <span key={d} className="rounded-[var(--radius-md)] bg-surface px-3 py-1.5 ring-1 ring-border">
                <DomainBadge domain={d} showEngine />
              </span>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            {error.suggestions.map((s) => (
              <Chip key={s.label} onClick={() => onSuggestion(s.prompt)}>
                {s.label}
              </Chip>
            ))}
          </div>
        </div>
      );
    case "too_broad":
      return (
        <div className="space-y-3">
          <BudgetOver used={error.budget.used} limit={error.budget.limit} />
          <div className="flex flex-wrap gap-2">
            {error.suggestions.map((s) => (
              <Chip key={s.label} onClick={() => onSuggestion(s.prompt)}>
                {s.label}
              </Chip>
            ))}
          </div>
        </div>
      );
    case "forbidden":
      return (
        <div className="space-y-1 text-sm text-fg-subtle">
          <p>
            Domain bị chặn: <b className="text-fg">{domainLabels(error.forbidden_domains)}</b>
          </p>
          <p>
            Yêu cầu đã được ghi vào audit log <code className="font-mono">#{error.audit_id}</code>
          </p>
          {error.owners.length > 0 && (
            <p>Liên hệ Domain Owner: {error.owners.map((o) => `${o.name} (${DOMAINS[o.domain].label})`).join(", ")}</p>
          )}
        </div>
      );
    case "source_unavailable":
      return (
        <div className="space-y-3">
          <p className="text-sm text-fg-subtle">
            Không phản hồi: <b className="text-fg">{domainLabels(error.unavailable_domains)}</b>
          </p>
          <RawResultTabs results={error.partial_results} />
        </div>
      );
    case "grain_check_failed":
      return (
        <div className="space-y-3">
          <p className="text-xs text-fg-muted">Đã thử viết lại SQL {error.attempts} lần. Kết quả thô từng domain, chưa được ghép:</p>
          <RawResultTabs results={error.raw_results} />
        </div>
      );
    case "number_check_failed":
      return <RawResultTabs results={error.raw_results} />;
    case "internal":
      return error.trace_id ? (
        <p className="text-xs text-fg-muted">
          Mã lỗi: <code className="font-mono">{error.trace_id}</code>
        </p>
      ) : null;
    default: {
      const never: never = error;
      return never;
    }
  }
}

const ICONS = { info: HelpCircle, danger: XOctagon, muted: AlertTriangle, warning: AlertTriangle };

export function ErrorCard({ error, onSuggestion, onRetry }: { error: TurnError; onSuggestion(p: string): void; onRetry(): void }) {
  const ui = ERROR_UI[error.kind];
  const tone = TONE_CLASS[ui.tone];
  const Icon = error.kind === "forbidden" ? ShieldAlert : ICONS[ui.tone];
  const canRetry = error.kind === "source_unavailable" || error.kind === "internal";
  return (
    <section
      role={error.kind === "clarify" ? "status" : "alert"}
      className={cn("animate-fade-in space-y-3 rounded-[var(--radius-lg)] border px-5 py-4", tone.box)}
    >
      <h3 className="flex items-center gap-2 text-base font-semibold text-fg">
        <Icon className={cn("size-5", tone.icon)} aria-hidden />
        {ui.title}
      </h3>
      <Markdown text={error.message} className="text-fg" />
      <Body error={error} onSuggestion={onSuggestion} />
      {canRetry && (
        <Button size="sm" onClick={onRetry}>
          <RotateCcw className="size-3.5" aria-hidden /> Thử lại
        </Button>
      )}
    </section>
  );
}
