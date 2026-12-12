"use client";
import { useEffect, useState, type ReactNode } from "react";
import { Check, ChevronsUp, Clock, Loader2, PencilLine, RefreshCw, ShieldX, UserRound, XCircle } from "lucide-react";
import { cn } from "@/lib/cn";
import { useBottomBarHeight } from "@/hooks/useBottomBarHeight";
import type { ApiError, Ticket } from "@/lib/contract";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull } from "@/lib/format";
import { Banner, Button, Chip, Dialog, DomainChip, Textarea } from "@/components/ui";
import { OutlineBars } from "@/components/report/Dashboard";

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
export function GateFrame({ className, contained, children }: { className?: string; contained?: boolean; children: ReactNode }) {
  return (
    <div
      className={cn(
        "@container relative flex shrink-0 grow flex-col [--column-gap:1.5rem]",
        // contained (Gate 1): nội dung rộng tối đa 1600px ở giữa như màn kết quả Manager → lề --gate-x nở ra khi vùng nội dung rộng hơn.
        contained ? "app-bg [--gate-x:max(1.5rem,calc((100cqw-1600px)/2+2rem))]" : "[--gate-x:1.5rem]",
      )}
    >
      <div className={cn("flex flex-1 flex-col @min-[900px]:absolute @min-[900px]:inset-0 @min-[900px]:overflow-y-auto", className)}>{children}</div>
    </div>
  );
}

function Dot() {
  return (
    <span className="text-ink-muted/60" aria-hidden>
      •
    </span>
  );
}

/**
 * Thanh đầu trang màn Gate, kiểu màn kết quả Manager: icon · câu hỏi (1 dòng, trỏ chuột thấy đủ) · dòng "Đã làm rõ" |
 * [Ưu tiên Cao] • phiên bản • người tạo • giờ (trạng thái nằm ở thanh hành động dưới đáy và sidebar). Kẻ mảnh phía dưới. Hẹp: phần phải xuống dòng, thụt thẳng chữ.
 * Sát mép trên (khung chứa không đệm trên), cao đúng h-16 như thanh logo sidebar → vạch kẻ dưới thẳng hàng đáy thanh logo; hẹp (2 hàng): tối thiểu h-16.
 */
export function GateTicketBar({ ticket, version, clarifications }: { ticket: Ticket; version?: ReactNode; clarifications?: string[] }) {
  // Câu Manager đã làm rõ, theo thứ tự, nằm dưới câu hỏi.
  const clarified = clarifications?.filter((c) => c.trim()).join(" · ");
  const high = ticket.priority === "high";
  return (
    <header className="flex min-h-16 min-w-0 flex-col justify-center gap-x-6 gap-y-1.5 border-b border-ink-line py-2.5 @min-[768px]:flex-row @min-[768px]:items-center">
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <OutlineBars className="mt-0.5 size-[22px] shrink-0 text-report-body" />
        <div className="min-w-0">
          <h1 className="text-xl leading-7 font-bold tracking-tight whitespace-pre-wrap text-report-title [overflow-wrap:anywhere]">
            {ticket.question}
          </h1>
          {clarified && (
            <p className="text-xs leading-5 whitespace-pre-wrap text-ink-muted [overflow-wrap:anywhere]">
              <span className="font-medium">Đã làm rõ:</span> {clarified}
            </p>
          )}
        </div>
      </div>
      <p className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 pl-8 text-xs text-ink-muted [overflow-wrap:anywhere] @min-[768px]:max-w-[46%] @min-[768px]:justify-end @min-[768px]:pl-0">
        {high && (
          <span className="inline-flex items-center gap-1 rounded-full bg-[#FFEFF1] px-2.5 py-0.5 font-semibold text-[#E11D48] dark:bg-[#F87171]/15 dark:text-[#FCA5A5]">
            <ChevronsUp className="size-3.5" aria-hidden />
            Ưu tiên Cao
          </span>
        )}
        {version && (
          <>
            {high && <Dot />}
            <span className="whitespace-nowrap">{version}</span>
          </>
        )}
        {(high || version) && <Dot />}
        <span>
          Tạo bởi <b className="font-semibold text-accent-strong">{ticket.created_by}</b>
        </span>
        <Dot />
        <span className="tabular-nums">
          <span className="sr-only">Tạo lúc </span>
          {formatDateTimeFull(ticket.created_at)}
        </span>
      </p>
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
        <h1 className="text-2xl leading-snug font-semibold tracking-tight whitespace-pre-wrap text-fg [overflow-wrap:anywhere]">{ticket.question}</h1>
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
  approvingLabel = "Đang chạy…",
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
  /** Tooltip khi chưa duyệt được. */
  approveHint?: string;
  /** Chữ trên nút duyệt khi đang gửi (Gate 1 "Đang chạy…", Gate 2 "Đang gửi…"). */
  approvingLabel?: string;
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
  // 3 nút cùng cao 40px, bo 8px, icon trước chữ. "Từ chối" là nút chữ, tách khỏi 2 nút kia bằng vạch ngăn (~24px).
  const btn =
    "inline-flex h-10 items-center justify-center gap-1.5 rounded-lg px-4 text-sm font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed";
  const spin = <Loader2 className="size-4 animate-spin" aria-hidden />;
  return (
    // Dính đáy vùng nội dung: nền trắng, kẻ mảnh phía trên; hai mép thẳng với các mảng.
    <div ref={barRef} data-tour="gate-actions" className="sticky bottom-0 z-10 border-t border-ink-line bg-report-card">
      {/* Vùng hẹp: nhãn một hàng, nút xuống hàng dưới. */}
      <div className="flex w-full items-center gap-2 px-(--gate-x) py-2 @max-[720px]:flex-wrap @max-[720px]:justify-end">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 @max-[720px]:basis-full">
          {checks}
          <span className="text-sm text-fg-subtle" aria-live="polite">
            {notice}
          </span>
        </div>
        <div className="flex-1" />
        <button type="button" onClick={onReject} disabled={disabled || busy} aria-busy={pending === "reject" || undefined}
          className={cn(btn, "px-3 text-[#E11D48] hover:bg-[#FFEFF1] disabled:opacity-50 dark:text-[#FCA5A5] dark:hover:bg-[#F87171]/15")}>
          {pending === "reject" ? spin : <XCircle className="size-4" aria-hidden />}
          Từ chối
        </button>
        <span className="mx-1 h-6 w-px shrink-0 bg-[#D4D4D8] dark:bg-white/15" aria-hidden />
        <button type="button" onClick={onRevise} disabled={disabled || busy} aria-busy={pending === "revise" || undefined}
          className={cn(btn, "border border-[#D4D4D8] bg-report-card text-accent-strong hover:bg-report-hover disabled:opacity-50 dark:border-white/15")}>
          {pending === "revise" ? spin : <PencilLine className="size-4" aria-hidden />}
          Yêu cầu sửa
        </button>
        {showApprove && (
          // Bọc span để title hiện cả khi nút disabled (nút disabled không nhận hover ở một số trình duyệt).
          <span title={!canApprove && !busy ? approveHint : undefined} className={cn(approveOff && "cursor-not-allowed")}>
            <button type="button" onClick={onApprove} disabled={approveOff} aria-busy={pending === "approve" || undefined}
              className={cn(
                btn,
                approveOff && pending !== "approve"
                  ? "pointer-events-none bg-report-line text-report-faint"
                  : "bg-brand-accent text-white hover:bg-brand-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-accent/40",
              )}>
              {pending === "approve" ? spin : (approveIcon ?? <Check className="size-4" aria-hidden />)}
              {pending === "approve" ? approvingLabel : approveLabel}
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
  const title = !revise ? "Từ chối ticket" : gate === 1 ? "Yêu cầu sửa kế hoạch" : "Yêu cầu sửa báo cáo";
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
