"use client";
import { useEffect, useState, type ReactNode } from "react";
import { RefreshCw, ShieldX } from "lucide-react";
import type { ApiError, PlanStatus, Ticket } from "@/lib/contract";
import { PLAN_STATUS_LABEL } from "@/lib/copy";
import { formatDateTime } from "@/lib/format";
import { Badge, Banner, Button, Dialog, DomainChip, Textarea } from "@/components/ui";

export function GateHeader({
  gate,
  ticket,
  revision,
  planStatus,
  extra,
}: {
  gate: 1 | 2;
  ticket: Ticket;
  revision?: number;
  planStatus?: PlanStatus;
  extra?: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-lg font-semibold">
          GATE {gate} · {gate === 1 ? "Duyệt kế hoạch truy vấn" : "Duyệt kết quả trước khi gửi Manager"}
        </h1>
        <div className="flex-1" />
        {revision !== undefined && <span className="text-xs text-fg-muted">{gate === 1 ? "Revision" : "Plan revision"} {revision}</span>}
        {planStatus && (
          <Badge tone={planStatus === "too_broad" ? "failed" : planStatus === "awaiting_variant_approval" ? "clarify" : "gate1"}>
            {PLAN_STATUS_LABEL[planStatus] ?? planStatus}
          </Badge>
        )}
      </div>
      <p className="text-base font-medium">❝ {ticket.question} ❞</p>
      <p className="text-xs text-fg-muted">
        {ticket.created_by} · {formatDateTime(ticket.created_at)} · Ưu tiên {ticket.priority === "high" ? "Cao" : "Thường"}
      </p>
      {extra}
    </div>
  );
}

export function ForbiddenPanel({ error }: { error: ApiError }) {
  return (
    <Banner tone="danger" icon={<ShieldX className="size-4" aria-hidden />} title={error.message}>
      {error.denied_domains && error.denied_domains.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-fg-subtle">Domain bị chặn:</span>
          {error.denied_domains.map((d) => (
            <DomainChip key={d} domain={d} />
          ))}
        </div>
      )}
      <p className="text-xs text-fg-subtle">Lần truy cập này đã được ghi audit log. Bạn không thấy được plan, SQL hay số liệu của ticket này.</p>
    </Banner>
  );
}

export function StaleBanner({ onReload }: { onReload(): void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Banner
      tone="warning"
      icon={<RefreshCw className="size-4" aria-hidden />}
      title="Kế hoạch đã có bản mới hoặc ticket đã được người khác xử lý."
      action={
        <Button
          size="sm"
          loading={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onReload();
            } finally {
              setBusy(false);
            }
          }}
        >
          Tải lại
        </Button>
      }
    />
  );
}

export type Pending = "approve" | "revise" | "reject" | null;

export function GateActionBar({
  approveLabel,
  canApprove,
  showApprove = true,
  counter,
  pending,
  disabled,
  onApprove,
  onRevise,
  onReject,
}: {
  approveLabel: string;
  canApprove: boolean;
  showApprove?: boolean;
  counter?: ReactNode;
  pending: Pending;
  disabled?: boolean;
  onApprove(): void;
  onRevise(): void;
  onReject(): void;
}) {
  const busy = pending !== null;
  return (
    <div className="sticky bottom-0 z-10 flex items-center gap-2 border-t border-border bg-surface px-6 py-3">
      <div className="text-xs text-fg-subtle">{counter}</div>
      <div className="flex-1" />
      <Button variant="danger" onClick={onReject} disabled={disabled || busy} loading={pending === "reject"}>
        Reject
      </Button>
      <Button onClick={onRevise} disabled={disabled || busy} loading={pending === "revise"}>
        Revise
      </Button>
      {showApprove && (
        <Button variant="primary" onClick={onApprove} disabled={disabled || busy || !canApprove} loading={pending === "approve"}>
          {pending === "approve" ? "Đang chạy…" : approveLabel}
        </Button>
      )}
    </div>
  );
}

export function DecisionDialog({
  kind,
  open,
  prefill,
  nextRevision,
  pending,
  onSubmit,
  onClose,
}: {
  kind: "revise" | "reject";
  open: boolean;
  prefill?: string;
  nextRevision?: number;
  pending: boolean;
  onSubmit(feedback: string): void;
  onClose(): void;
}) {
  const [text, setText] = useState(prefill ?? "");
  useEffect(() => {
    if (open) setText(prefill ?? "");
  }, [open, prefill]);
  return (
    <Dialog open={open} onClose={onClose} title={kind === "revise" ? "Revise kế hoạch" : "Từ chối ticket"}>
      <label className="mb-1.5 block text-sm text-fg-subtle">{kind === "revise" ? "Góp ý cho Planner (bắt buộc)" : "Lý do gửi Manager (bắt buộc)"}</label>
      <Textarea value={text} onChange={setText} max={1000} rows={4} autoFocus />
      <p className="mt-2 text-xs text-fg-muted">
        {kind === "revise"
          ? `Planner tạo revision ${nextRevision ?? "mới"}, bản cũ thành "superseded". Bạn vẫn phải duyệt lại Gate 1.`
          : "Manager sẽ thấy lý do này. Ticket kết thúc."}
      </p>
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={onClose} disabled={pending}>
          Hủy
        </Button>
        <Button variant={kind === "reject" ? "danger" : "primary"} disabled={!text.trim()} loading={pending} onClick={() => onSubmit(text.trim())}>
          {kind === "revise" ? "Gửi góp ý" : "Từ chối"}
        </Button>
      </div>
    </Dialog>
  );
}
