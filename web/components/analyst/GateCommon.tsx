"use client";
import { useEffect, useState, type ReactNode } from "react";
import { ChevronsUp, Clock, Loader2, PenLine, Play, RefreshCw, ShieldX, Ticket as TicketIcon, UserRound, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { useBottomBarHeight } from "@/hooks/useBottomBarHeight";
import type { ApiError, Ticket } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull } from "@/lib/format";
import { Banner, Button, Chip, Dialog, DomainChip, Textarea } from "@/components/ui";

/** Dòng meta có nhãn: người gửi · thời gian · Ưu tiên Cao (nếu có). */
function TicketMeta({ ticket }: { ticket: Ticket }) {
  return (
    <p className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-fg-muted">
      <span className="inline-flex items-center gap-1.5">
        <UserRound className="size-4" aria-hidden />
        Người gửi: <span className="font-mono text-fg">{ticket.created_by}</span>
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Clock className="size-4" aria-hidden />
        Thời gian: <span className="font-mono text-fg">{formatDateTimeFull(ticket.created_at).replace(" ", " · ")}</span>
      </span>
      {ticket.priority === "high" && (
        <span className="inline-flex items-center gap-1 rounded-full border border-danger/25 bg-danger-soft px-2.5 py-0.5 text-xs font-medium text-danger">
          <ChevronsUp className="size-3.5" aria-hidden />
          Ưu tiên Cao
        </span>
      )}
    </p>
  );
}

/** Pill trạng thái ở góc trái thanh đáy: mọi pill cùng một cỡ. */
export const GATE_PILL = "inline-flex h-6 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium whitespace-nowrap";

/**
 * Khung màn Gate 1 / Gate 2. Vùng nội dung ≥ 900px: vừa đúng 1 màn hình, các mảng cố định và tự cuộn. Hẹp hơn: 1 cột,
 * cuộn cả trang. `--gate-x`: lề trái / phải chung của thanh tiêu đề, các mảng và thanh nút. `--column-gap`: khe giữa 2 cột. (absolute → nội dung dài không đẩy vùng này cao lên; màn quá thấp thì phần trong mới cuộn)
 */
export function GateFrame({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className="@container relative flex shrink-0 grow flex-col [--column-gap:1.5rem] [--gate-x:1.5rem]">
      <div className={cn("flex flex-1 flex-col @min-[900px]:absolute @min-[900px]:inset-0 @min-[900px]:overflow-y-auto", className)}>{children}</div>
    </div>
  );
}

/** Thanh thông tin ticket, trải sát mép vùng nội dung (lề âm bù --gate-x và pt-2 của khối cha), 1 hàng: icon ticket + câu hỏi (tối đa 2 dòng, trỏ chuột thấy đủ) | số phiên bản (màn Manager: trạng thái + người duyệt). */
export function GateTicketBar({ ticket, version, clarifications }: { ticket: Ticket; version?: ReactNode; clarifications?: string[] }) {
  // Câu Manager đã làm rõ (theo thứ tự), 1 dòng dưới câu hỏi; trỏ chuột thấy đủ.
  const clarified = clarifications?.filter((c) => c.trim()).join(" · ");
  return (
    <header className="-mx-(--gate-x) -mt-2 mb-3.5 flex min-h-14 flex-wrap items-center gap-x-6 gap-y-0.5 border-b border-[#d3deed] bg-[#eef3fd] px-(--gate-x) py-2">
      <div className="flex min-w-0 flex-1 basis-72 items-center gap-3">
        <TicketIcon className="size-6 shrink-0 text-brand-600" aria-hidden />
        <div className="min-w-0">
          <h1 title={ticket.question} className="line-clamp-2 text-lg leading-[23px] font-semibold tracking-tight break-words text-fg">
            {ticket.question}
          </h1>
          {clarified && (
            <p title={`Đã làm rõ: ${clarified}`} className="truncate text-xs leading-5 text-fg-subtle">
              <span className="font-medium">Đã làm rõ:</span> {clarified}
            </p>
          )}
        </div>
      </div>
      {version && <span className="shrink-0 py-1 text-xs whitespace-nowrap text-fg-subtle">{version}</span>}
    </header>
  );
}

/** Thẻ đầu trang ticket chỉ đọc (đã xong / chờ Manager): câu hỏi + meta · dải đáy. */
export function GateHeader({
  ticket,
  footer,
}: {
  ticket: Ticket;
  /** Dải đáy thẻ, tự mang nền / padding. */
  footer: ReactNode;
}) {
  return (
    <div className="overflow-hidden rounded-[var(--radius-lg)] border border-border bg-surface shadow-[var(--shadow-card)]">
      <div className="space-y-3 px-5 py-5">
        {/* Câu hỏi làm tiêu đề lớn */}
        <h1 className="text-2xl leading-snug font-semibold tracking-tight text-fg">{ticket.question}</h1>
        <TicketMeta ticket={ticket} />
      </div>
      {footer}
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
  approveIcon,
  approveHint,
  canApprove,
  showApprove = true,
  checks,
  notice,
  pending,
  disabled,
  onApprove,
  onRevise,
  onReject,
}: {
  approveLabel: string;
  approveIcon?: ReactNode;
  /** Tooltip khi chưa Approve được. */
  approveHint?: string;
  canApprove: boolean;
  showApprove?: boolean;
  /** Nhãn ở góc trái: trạng thái plan (Gate 1), kết quả kiểm tra (Gate 2). */
  checks: ReactNode;
  /** Việc Analyst cần biết, hiện cạnh `checks`. */
  notice?: string | null;
  pending: Pending;
  disabled?: boolean;
  onApprove(): void;
  onRevise(): void;
  onReject(): void;
}) {
  const barRef = useBottomBarHeight<HTMLDivElement>();
  const busy = pending !== null;
  const approveOff = disabled || busy || !canApprove;
  // 3 nút cùng cao 36px, bo tròn hai đầu, icon trước chữ.
  const btn =
    "inline-flex h-9 items-center justify-center gap-1.5 rounded-full border px-4 text-sm font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed";
  const spin = <Loader2 className="size-4 animate-spin" aria-hidden />;
  return (
    // Dính đáy vùng nội dung: nền trắng, kẻ mảnh phía trên; hai mép thẳng với các mảng.
    <div ref={barRef} className="sticky bottom-0 z-10 border-t border-border bg-surface">
      {/* Vùng hẹp: nhãn một hàng, nút xuống hàng dưới. */}
      <div className="flex w-full items-center gap-2 px-(--gate-x) py-1.5 @max-[720px]:flex-wrap @max-[720px]:justify-end">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 @max-[720px]:basis-full">
          {checks}
          <span className="text-sm text-fg-subtle" aria-live="polite">
            {notice}
          </span>
        </div>
        <div className="flex-1" />
        <button type="button" onClick={onReject} disabled={disabled || busy} aria-busy={pending === "reject" || undefined}
          className={cn(btn, "border-danger/30 bg-danger-soft text-danger hover:border-danger/50 disabled:opacity-50")}>
          {pending === "reject" ? spin : <X className="size-4" aria-hidden />}
          Reject
        </button>
        <button type="button" onClick={onRevise} disabled={disabled || busy} aria-busy={pending === "revise" || undefined}
          className={cn(btn, "border-border bg-surface text-fg hover:bg-canvas disabled:opacity-50")}>
          {pending === "revise" ? spin : <PenLine className="size-4" aria-hidden />}
          Revise
        </button>
        {showApprove && (
          // Bọc span để title hiện cả khi nút disabled (nút disabled không nhận hover ở một số trình duyệt).
          <span title={!canApprove && !busy ? approveHint : undefined} className={cn(approveOff && "cursor-not-allowed")}>
            <button type="button" onClick={onApprove} disabled={approveOff} aria-busy={pending === "approve" || undefined}
              className={cn(
                btn,
                approveOff && pending !== "approve"
                  ? "pointer-events-none border-info/20 bg-info-soft text-fg-muted"
                  : "border-brand-700 bg-brand-700 text-white hover:bg-brand-700/90",
              )}>
              {pending === "approve" ? spin : (approveIcon ?? <Play className="size-4" aria-hidden />)}
              {pending === "approve" ? "Đang chạy…" : approveLabel}
            </button>
          </span>
        )}
      </div>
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

export function DecisionDialog({
  kind,
  gate = 1,
  open,
  prefill,
  nextRevision,
  pending,
  refusal,
  notice,
  examples,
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
  /** Câu mẫu dưới ô nhập, bấm để điền. */
  examples?: string[];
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
            {refusal.suggestions && refusal.suggestions.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-fg-subtle">Gợi ý (bấm để điền):</span>
                {refusal.suggestions.map((s) => (
                  <Chip key={s} onClick={() => setText(s)}>
                    {s}
                  </Chip>
                ))}
              </div>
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
      {/* Bị từ chối (422) → backend đã trả câu mẫu trong `suggestions`, không hiện 2 lần. */}
      {examples && !refusal && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-xs text-fg-subtle">Gợi ý:</span>
          {examples.map((s) => (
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
