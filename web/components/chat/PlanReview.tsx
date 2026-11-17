"use client";
import { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, Check, Info, Pencil, RotateCcw, ShieldX, X } from "lucide-react";
import { DOMAINS, MAX_PLAN_EDITS, type QueryPlan, type SubQuery, type Turn } from "@/lib/contract";
import { cn } from "@/lib/cn";
import { formatTime } from "@/lib/format";
import { approveLabel, blockedSubQueries, canEdit, runnable, runnableDomains, willJoin } from "@/lib/turn-selectors";
import type { TurnActions } from "@/hooks/useChat";
import { Badge, Button, Collapsible, Tooltip } from "@/components/common/ui";
import { DOMAIN_STYLE, DomainBadge, ReadOnlyBadge, SqlBlock } from "@/components/common/data";

function SubQueryCard({ q, index, newFilters }: { q: SubQuery; index: number; newFilters: Set<string> }) {
  const n = ["①", "②", "③", "④", "⑤", "⑥"][index] ?? `${index + 1}.`;
  if (q.blocked) {
    return (
      <div className="rounded-[var(--radius-md)] border border-danger/25 bg-canvas p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm font-semibold text-fg-muted">
            {n} <DomainBadge domain={q.domain} />
          </span>
          <Badge className="bg-danger-soft text-danger">
            <ShieldX className="size-3" aria-hidden /> Không có quyền
          </Badge>
        </div>
        <p className="mt-2 text-sm text-fg-muted">{q.description}</p>
        <p className="mt-2 text-sm text-fg-subtle">
          {q.blocked.message.replace(/\*\*/g, "")}
        </p>
        <p className="mt-1 text-xs text-fg-muted">
          Liên hệ: <span className="font-medium text-fg-subtle">{q.blocked.owner.name}</span> (Domain Owner) · Đã ghi audit log{" "}
          <code className="font-mono">#{q.blocked.audit_id}</code>
        </p>
      </div>
    );
  }
  return (
    <div className={cn("rounded-[var(--radius-md)] border border-border border-l-[3px] bg-surface p-4", DOMAIN_STYLE[q.domain].border)}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-sm font-semibold">
          {n} <DomainBadge domain={q.domain} showEngine />
        </span>
      </div>
      <p className="mt-1.5 text-sm text-fg">{q.description}</p>
      <dl className="mt-3 grid grid-cols-[72px_1fr] gap-x-3 gap-y-2 text-sm">
        <dt className="text-xs text-fg-muted">Chỉ số</dt>
        <dd className="flex flex-wrap gap-2">
          {q.metrics.map((m) => (
            <span key={m.id} className="inline-flex items-center gap-1 text-fg">
              {m.label}
              <Tooltip content={m.definition}>
                <Info className="size-3.5 text-fg-muted" aria-label={`Định nghĩa: ${m.definition}`} tabIndex={0} />
              </Tooltip>
            </span>
          ))}
        </dd>
        <dt className="text-xs text-fg-muted">Lọc</dt>
        <dd className="flex flex-wrap gap-1.5">
          {q.filters.map((f) => (
            <span
              key={f.label}
              className={cn(
                "rounded-md px-2 py-0.5 text-xs",
                newFilters.has(f.label) ? "bg-brand-50 font-medium text-brand-700 ring-1 ring-brand-400" : "bg-divider text-fg-subtle",
              )}
            >
              {f.label}
            </span>
          ))}
        </dd>
        <dt className="text-xs text-fg-muted">Bảng</dt>
        <dd className="font-mono text-xs leading-5 text-fg-subtle">{q.tables.join(", ")}</dd>
      </dl>
      {q.sql && (
        <div className="mt-3">
          <Collapsible title="SQL" right={<ReadOnlyBadge />}>
            <SqlBlock sql={q.sql} />
          </Collapsible>
        </div>
      )}
    </div>
  );
}

function JoinAndBudget({ plan }: { plan: QueryPlan }) {
  const doms = runnableDomains(plan);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <span className="inline-flex items-center gap-2 text-fg-subtle">
        <ArrowLeftRight className="size-4 text-brand-600" aria-hidden />
        {willJoin(plan) ? (
          <>
            Ghép theo: <b className="font-semibold text-fg">tháng × region_code</b>
            <span className="text-fg-muted">(mã khu vực dùng chung)</span>
          </>
        ) : plan.join ? (
          <>Không ghép: chỉ còn 1 domain được phép ({doms.map((d) => DOMAINS[d].label).join(", ")})</>
        ) : (
          <>Một domain, không cần ghép</>
        )}
      </span>
      <span className="inline-flex items-center gap-2 text-xs text-fg-muted">
        Ngân sách: <b className="text-fg">{plan.budget.used}</b> / {plan.budget.limit} truy vấn
        <span className="h-1.5 w-20 overflow-hidden rounded-full bg-divider">
          <span
            className="block h-full rounded-full bg-brand-600"
            style={{ width: `${Math.min(100, (plan.budget.used / plan.budget.limit) * 100)}%` }}
          />
        </span>
      </span>
    </div>
  );
}

function EditFeedbackForm({ onSubmit, onCancel, disabled }: { onSubmit(v: string): void; onCancel(): void; disabled: boolean }) {
  const [v, setV] = useState("");
  const ok = v.trim().length > 0 && v.length <= 500;
  return (
    <div className="animate-fade-in rounded-[var(--radius-md)] border border-border bg-canvas p-4">
      <label htmlFor="plan-feedback" className="text-sm font-medium text-fg">
        Góp ý cho Agent <span className="text-danger">*</span>
      </label>
      <textarea
        id="plan-feedback"
        autoFocus
        value={v}
        maxLength={500}
        rows={3}
        onChange={(e) => setV(e.target.value)}
        placeholder="Ví dụ: Chỉ xem Hà Nội và TP.HCM"
        className="mt-2 block w-full resize-none rounded-[var(--radius-md)] border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-brand-400"
      />
      <div className="mt-2 flex items-center justify-between">
        <div className="flex gap-2">
          <Button variant="primary" size="sm" disabled={!ok || disabled} onClick={() => onSubmit(v.trim())}>
            Gửi góp ý — lập lại kế hoạch
          </Button>
          <Button variant="ghost" size="sm" onClick={onCancel} disabled={disabled}>
            Hủy
          </Button>
        </div>
        <span className="text-xs text-fg-muted tabular-nums">{v.length}/500</span>
      </div>
    </div>
  );
}

export function PlanReview({ turn, actions, busy }: { turn: Turn; actions: TurnActions; busy: boolean }) {
  const plan = turn.plan!;
  const [editing, setEditing] = useState(false);
  const [clicked, setClicked] = useState(false);
  const blocked = blockedSubQueries(plan).length;
  const editsLeft = MAX_PLAN_EDITS - turn.edits_used;

  // Highlight bộ lọc mới xuất hiện so với version trước (chỉ trong phiên đang mở).
  const prev = useRef<QueryPlan | null>(null);
  const [newFilters, setNewFilters] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (prev.current && prev.current.version < plan.version) {
      const old = new Set(prev.current.sub_queries.flatMap((q) => q.filters.map((f) => f.label)));
      setNewFilters(new Set(plan.sub_queries.flatMap((q) => q.filters.map((f) => f.label)).filter((l) => !old.has(l))));
    }
    prev.current = plan;
    setClicked(false);
    setEditing(false);
  }, [plan]);

  const disabled = busy || clicked;
  const act = (fn: () => void) => {
    setClicked(true); // D6: disable ngay khi bấm
    fn();
  };

  return (
    <section aria-label="Duyệt kế hoạch truy vấn" className="animate-fade-in rounded-[var(--radius-lg)] border border-border bg-surface shadow-[var(--shadow-card)]">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-divider px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-base font-semibold">Kế hoạch truy vấn · v{plan.version}</h3>
          {plan.feedback_applied && (
            <Badge className="bg-brand-50 text-brand-700">đã áp dụng góp ý: “{plan.feedback_applied}”</Badge>
          )}
        </div>
        <Badge className="bg-warning-soft text-warning">Chưa truy vấn nào được chạy</Badge>
      </header>

      <div className="space-y-3 px-5 py-4">
        {blocked > 0 && (
          <p className="rounded-[var(--radius-md)] bg-danger-soft px-3 py-2 text-xs text-danger">
            {blocked} câu con thuộc domain bạn chưa được cấp quyền sẽ <b>không</b> được chạy. Bạn vẫn có thể chạy phần được phép.
          </p>
        )}
        {plan.sub_queries.map((q, i) => (
          <SubQueryCard key={q.id} q={q} index={i} newFilters={newFilters} />
        ))}
        <JoinAndBudget plan={plan} />
        {editing && (
          <EditFeedbackForm
            disabled={disabled}
            onCancel={() => setEditing(false)}
            onSubmit={(v) => act(() => actions.edit(v))}
          />
        )}
      </div>

      {!editing && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-divider px-5 py-3.5">
          <Button variant="primary" disabled={disabled || runnable(plan).length === 0} onClick={() => act(actions.approve)}>
            <Check className="size-4" aria-hidden /> {approveLabel(plan)}
          </Button>
          {canEdit(turn) ? (
            <Button disabled={disabled} onClick={() => setEditing(true)}>
              <Pencil className="size-4" aria-hidden /> Sửa (còn {editsLeft} lần)
            </Button>
          ) : (
            <Tooltip content="Đã sửa tối đa 3 lần — hãy Reject và hỏi lại">
              <Button disabled>
                <Pencil className="size-4" aria-hidden /> Sửa (hết lượt)
              </Button>
            </Tooltip>
          )}
          <Button variant="danger" disabled={disabled} onClick={() => act(actions.reject)}>
            <X className="size-4" aria-hidden /> Reject
          </Button>
        </footer>
      )}
    </section>
  );
}

export function PlanSummary({ turn }: { turn: Turn }) {
  const plan = turn.plan!;
  return (
    <Collapsible
      title={
        <span className="inline-flex items-center gap-1.5">
          <Check className="size-4 text-success" aria-hidden />
          Đã duyệt kế hoạch v{plan.version}
          {turn.decision?.at && <> lúc {formatTime(turn.decision.at)}</>}
          {blockedSubQueries(plan).length > 0 && <span className="text-fg-muted">· chỉ chạy phần được phép</span>}
        </span>
      }
    >
      <div className="space-y-3">
        {plan.sub_queries.map((q, i) => (
          <SubQueryCard key={q.id} q={q} index={i} newFilters={new Set()} />
        ))}
        <JoinAndBudget plan={plan} />
      </div>
    </Collapsible>
  );
}

export function PlanStaleNotice({ onRetry }: { onRetry(): void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-lg)] border border-warning/30 bg-warning-soft px-5 py-4">
      <div>
        <p className="text-sm font-semibold text-fg">Kế hoạch không còn hiệu lực</p>
        <p className="text-xs text-fg-subtle">Máy chủ không còn giữ kế hoạch này (có thể đã khởi động lại). Không truy vấn nào được chạy.</p>
      </div>
      <Button variant="primary" size="sm" onClick={onRetry}>
        <RotateCcw className="size-3.5" aria-hidden /> Hỏi lại
      </Button>
    </div>
  );
}

export function CancelledNote() {
  return (
    <p className="inline-flex items-center gap-2 rounded-[var(--radius-md)] bg-divider px-3 py-2 text-sm text-fg-subtle">
      <X className="size-4" aria-hidden /> Đã hủy — không truy vấn nào được chạy
    </p>
  );
}
