"use client";
import { useEffect, useState, type ReactNode } from "react";
import { RefreshCw, ShieldX } from "lucide-react";
import type { ApiError, PlanStatus, Ticket } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { PLAN_STATUS_LABEL } from "@/lib/copy";
import { formatDateTime } from "@/lib/format";
import { Badge, Banner, Button, Chip, Dialog, DomainChip, Textarea } from "@/components/ui";

export function GateHeader({
  gate,
  ticket,
  revision,
  draftRevision,
  planStatus,
  extra,
}: {
  gate: 1 | 2;
  ticket: Ticket;
  revision?: number;
  /** Gate 2: DraftReport.revision (tăng mỗi lần trình bày lại). */
  draftRevision?: number;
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
        {draftRevision !== undefined && <span className="text-xs text-fg-muted">· Bản nháp {draftRevision}</span>}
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

/**
 * Lỗi của revise / reject nên hiện ngay trong dialog (giữ chữ đã gõ) thay vì đóng dialog + toast:
 * 422 revise bị từ chối, 422 Pydantic (feedback quá dài / ký tự ẩn), 429 hết lượt gọi AI. `null` = xử lý như cũ.
 */
export function dialogError(e: unknown, action: "approve" | "revise" | "reject"): ApiError | null {
  if (action === "approve" || !(e instanceof ApiRequestError)) return null;
  if (e.isValidation || e.isRateLimited || (action === "revise" && e.isRevisionRefused)) return e.body;
  return null;
}

function refusalTone(e: ApiError): "danger" | "warning" {
  return e.code === "needs_clarification" ? "warning" : "danger";
}

function refusalTitle(e: ApiError, kind: "revise" | "reject"): string {
  if (e.code === "rate_limited") return "Đã hết lượt gọi AI hôm nay";
  if (e.code === "unsupported") return "Góp ý nằm ngoài phạm vi hỗ trợ";
  if (e.code === "needs_clarification") return "Góp ý chưa đủ rõ";
  return kind === "revise" ? "Góp ý chưa hợp lệ" : "Lý do chưa hợp lệ";
}

/**
 * Câu mẫu Revise Gate 1: chỉ những câu đã test chạy được trên live (comment issue #76, bản 8228bd6).
 * Các dạng "tháng 9/2026", "ngưỡng 80%" hiện bị 422/502 → chờ B sửa Planner rồi mới đổi sang câu tự nhiên.
 */
const PLAN_REVISE_EXAMPLES = ["Chỉ lấy TikTok", "Loại thêm Facebook", "Không loại Facebook nữa", "Đổi kỳ sang 2026-09"];

export function DecisionDialog({
  kind,
  gate = 1,
  open,
  prefill,
  nextRevision,
  pending,
  refusal,
  notice,
  onSubmit,
  onClose,
}: {
  kind: "revise" | "reject";
  /** Chỉ ảnh hưởng nội dung dialog Revise: Gate 1 sửa plan, Gate 2 trình bày lại draft / quay về Gate 1. */
  gate?: 1 | 2;
  open: boolean;
  prefill?: string;
  /** Gate 1: plan revision kế tiếp · Gate 2: draft revision kế tiếp. */
  nextRevision?: number;
  pending: boolean;
  /**
   * Lỗi của lần gửi trước, hiện trong dialog, giữ nguyên chữ đã gõ: 422 revise (feedback mơ hồ / ngoài phạm vi),
   * 422 Pydantic (`validation`: quá dài, ký tự ẩn…), 429 `rate_limited` (hết lượt gọi AI hôm nay).
   */
  refusal?: ApiError | null;
  /** Cảnh báo thêm phía trên ô nhập (vd lời diễn giải đang sửa sẽ bị thay). */
  notice?: ReactNode;
  onSubmit(feedback: string): void;
  onClose(): void;
}) {
  const [text, setText] = useState(prefill ?? "");
  useEffect(() => {
    if (open) setText(prefill ?? "");
  }, [open, prefill]);
  const revise = kind === "revise";
  const title = !revise ? "Từ chối ticket" : gate === 1 ? "Revise kế hoạch" : "Revise báo cáo";
  const label = !revise
    ? "Lý do gửi Manager (bắt buộc)"
    : gate === 1
      ? "Góp ý cho Planner (bắt buộc)"
      : "Góp ý cách trình bày hoặc dữ liệu cần đổi (bắt buộc)";
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      {refusal && (
        <div className="mb-3">
          <Banner tone={refusalTone(refusal)} title={refusalTitle(refusal, kind)}>
            <p>{refusal.message}</p>
            {/* suggestions của backend thường là câu hướng dẫn ("Nêu rõ trường cần sửa…"), không phải góp ý gửi được
                → hiện dạng chữ, không cho bấm điền (issue #76 mục 4). */}
            {refusal.suggestions && refusal.suggestions.length > 0 && (
              <ul className="list-disc space-y-0.5 pl-5 text-sm">
                {refusal.suggestions.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            )}
            <p className="text-xs text-fg-subtle">
              {!revise
                ? "Ticket chưa bị từ chối — sửa lý do rồi gửi lại."
                : gate === 1
                  ? "Kế hoạch đang hiển thị vẫn giữ nguyên và vẫn duyệt được."
                  : "Bản nháp đang hiển thị vẫn giữ nguyên và vẫn duyệt được."}
            </p>
          </Banner>
        </div>
      )}
      {revise && notice && <div className="mb-3">{notice}</div>}
      <label className="mb-1.5 block text-sm text-fg-subtle">{label}</label>
      <Textarea value={text} onChange={setText} max={1000} rows={4} autoFocus />
      {revise && gate === 1 && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-xs text-fg-subtle">Câu mẫu (bấm để điền):</span>
          {PLAN_REVISE_EXAMPLES.map((s) => (
            <Chip key={s} onClick={() => setText(s)}>
              {s}
            </Chip>
          ))}
        </div>
      )}
      <p className="mt-2 text-xs text-fg-muted">
        {!revise
          ? "Manager sẽ thấy lý do này. Ticket kết thúc."
          : gate === 1
            ? `Planner tạo revision ${nextRevision ?? "mới"}, bản cũ thành "superseded". Bạn vẫn phải duyệt lại Gate 1. Góp ý mơ hồ hoặc ngoài phạm vi thì kế hoạch hiện tại giữ nguyên.`
            : `Góp ý về cách viết (ngắn gọn, dễ hiểu, dạng bảng…) → hệ thống trình bày lại thành bản nháp ${nextRevision ?? "mới"}, số liệu giữ nguyên. Góp ý đòi đổi dữ liệu (kỳ, kênh, chỉ số…) → ticket quay lại Gate 1 với kế hoạch mới.`}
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
