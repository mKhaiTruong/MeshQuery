"use client";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ChevronDown, ShieldCheck, XCircle } from "lucide-react";
import type { ApiError, DraftInsight, DraftReport, InsightEvidence, InsightReview } from "@/lib/contract";
import type { DashChart } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import { claimLinks, insightLinks } from "@/lib/insight-charts";
import { api } from "@/lib/api";
import { useDemoUser } from "@/hooks/useDemoUser";
import { findUser } from "@/lib/demo-users";
import { formatDateTimeFull, formatInt, formatMoneyFull, formatRoas } from "@/lib/format";
import { metricLabel } from "@/lib/metric";
import { cn } from "@/lib/cn";
import { Banner, Button, Dialog, Skeleton, Textarea } from "@/components/ui";
import { periodTitle } from "@/components/report/Dashboard";
import { REPORT_BOX } from "./GateBoxes";
import { BOXED_BADGE } from "./PlanParts";

/* Business Insights ở Gate 2 (issue #146). Hành vi theo bản nháp của Ý (nhánh feat/claim-level-grounding), dựng lại theo kiểu Gate 2. */

/** Giới hạn của backend (src/models/schemas.py InsightContent / InsightVerify). */
const INSIGHT_TEXT_MAX = 8000;
const MAX_REFS = 32;

/** Nơi gọi (ReportApprovalScreen) gửi `revise` + `insight_review`; 422 / 429 trả về khung này, lỗi khác xử lý như revise thường. */
export interface InsightSubmitHandlers {
  onSuccess(): void;
  /** 422 (invalid_request / validation / needs_clarification) hoặc 429: bản nháp không đổi, giữ chữ đã gõ. */
  onRefused(e: ApiError): void;
  onSettled(): void;
}

type Claim = InsightEvidence["verified_claims"][string];
/** Backend trả thêm `kind`, `decision`, `numerator`… ngoài các field contract khai. */
type Operand = Claim["operands"][number] & { kind?: string; decision?: boolean };
type ClaimExtra = Claim & { expected_decision?: boolean };

/* ───────────── Diễn giải claim cho người đọc ───────────── */

const OPERATION: Record<string, string> = {
  roas_gap: "Chênh lệch ROAS",
  difference: "Chênh lệch",
  threshold: "So với ngưỡng",
  threshold_relation: "So với ngưỡng lọc",
  assertion: "Kết quả đã kiểm",
  uc03_condition: "Điều kiện gắn cờ",
  contribution_share: "Tỷ trọng đóng góp",
  change_share: "Tỷ trọng thay đổi",
  ranking: "Thứ hạng",
  comparison: "So sánh",
  endpoint_change: "Thay đổi đầu – cuối kỳ",
  trend: "Xu hướng",
  reversal: "Đảo chiều",
};

const RELATION: Record<string, string> = {
  lt: "thấp hơn",
  lte: "không cao hơn",
  gt: "cao hơn",
  gte: "không thấp hơn",
  eq: "bằng nhau",
  difference: "hiệu số",
  share: "tỷ trọng",
  asserts: "khẳng định",
  ordered_before: "xếp trước",
  peak: "đỉnh",
  trough: "đáy",
};

const POPULATION: Record<string, string> = {
  campaigns_with_spend: "Các campaign có chi tiêu",
  all_campaigns: "Toàn bộ campaign",
  increases: "Các campaign tăng",
  decreases: "Các campaign giảm",
};

const STATE: Record<string, string> = {
  missing: "không có dữ liệu",
  undefined: "không xác định được",
  imputed_zero: "bù 0",
  includes_imputation: "có phần bù 0",
};

function kindLabel(kind: string | undefined, metric: string): string {
  switch (kind) {
    case "median":
      return `Trung vị ${metricLabel(metric)}`;
    case "low_ratio":
      return "Hệ số ngưỡng thấp";
    case "eligible_count":
      return "Số campaign";
    case "uc03_flag":
      return "Bị gắn cờ chênh lệch ROAS";
    case "total":
      return `Tổng ${metricLabel(metric)}`;
    case "rank":
      return `Thứ hạng theo ${metricLabel(metric)}`;
    default:
      return metricLabel(metric);
  }
}

const nfPct = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

/** Số decimal (chuỗi) theo đơn vị: VND → "100.000.000 ₫", ratio → "6,5", count → "4", position → "hạng 1". */
function formatValue(value: string | undefined, unit: string | undefined, percent = false): string {
  const n = value == null ? NaN : Number(value);
  if (!Number.isFinite(n)) return value ?? "–";
  if (percent) return `${nfPct.format(n * 100)}%`;
  switch (unit) {
    case "VND":
      return formatMoneyFull(n);
    case "count":
      return formatInt(n);
    case "position":
      return `hạng ${formatInt(n)}`;
    default:
      return formatRoas(n);
  }
}

function operandValue(op: Operand): string {
  if (op.unit === "boolean") return op.decision === true ? "Có" : op.decision === false ? "Không" : "–";
  const m = op.measure;
  if (!m) return "–";
  const v = m.value != null ? formatValue(m.value, op.unit) : null;
  if (m.state === "observed") return v ?? "–";
  const state = STATE[m.state] ?? m.state;
  return v != null ? `${v} (${state})` : state;
}

export interface ClaimView {
  title: string;
  relation: string;
  /** Mã gốc, hiện ở tooltip. */
  code: string;
  operands: { name: string; subject: string; metric: string; period: string; value: string }[];
  result: string | null;
}

/** Claim đã kiểm → câu đọc được: tên campaign thay campaign_id, nhãn chỉ số, kỳ "tháng 10/2026", số kiểu Việt. */
export function describeClaim(claim: Claim, names: ReadonlyMap<string, string>): ClaimView {
  const c = claim as ClaimExtra;
  const ops = c.operands as Operand[];
  const percent = c.operation.endsWith("_share") && c.result_unit === "ratio";
  // Assertion không có result_unit: giá trị kỳ vọng cùng đơn vị với operand (vd count → "4", không phải "4,0").
  const unit = c.result_unit ?? ops[0]?.unit;
  let result =
    c.expected?.value != null
      ? `Kết quả: ${formatValue(c.expected.value, unit, percent)}`
      : c.expected_decision != null
        ? `Kết luận: ${c.expected_decision ? "bị gắn cờ" : "không bị gắn cờ"}`
        : null;
  // Ngưỡng UC03 (reconciled, reported, low_ratio): ghi rõ phép so "2,6 thấp hơn 6,5 × 0,7 = 4,55".
  const [a, b, k] = ops.map((o) => Number(o.measure?.value));
  if (ops.length === 3 && ops[2].kind === "low_ratio" && [a, b, k].every(Number.isFinite) && RELATION[c.relation]) {
    result = `Phép so: ${formatRoas(a)} ${RELATION[c.relation]} ${formatRoas(b)} × ${formatRoas(k)} = ${formatRoas(Math.round(b * k * 1e6) / 1e6)}`;
  }
  return {
    title: OPERATION[c.operation] ?? c.operation,
    relation: RELATION[c.relation] ?? c.relation,
    code: `${c.operation} · ${c.relation}`,
    operands: ops.map((op) => {
      const subject = names.get(op.subject) ?? POPULATION[op.subject] ?? op.subject;
      const metric = kindLabel(op.kind, op.metric);
      return { name: `${subject} · ${metric}`, subject, metric, period: op.periods.map(periodTitle).join(", "), value: operandValue(op) };
    }),
    result,
  };
}

/* ───────────── Nhãn ───────────── */

const VERDICT: Record<DraftInsight["verdict"], { label: string; className: string; icon: typeof CheckCircle2 }> = {
  supported: { label: "Có căn cứ", className: "border-success/25 bg-success-soft text-success", icon: CheckCircle2 },
  uncertain: { label: "Cần xác minh", className: "border-warning/30 bg-warning-soft text-warning", icon: AlertTriangle },
  unsupported: { label: "Có mâu thuẫn", className: "border-danger/30 bg-danger-soft text-danger", icon: XCircle },
};

function VerdictBadge({ verdict }: { verdict: DraftInsight["verdict"] }) {
  const v = VERDICT[verdict] ?? VERDICT.uncertain;
  const Icon = v.icon;
  return (
    <span className={cn(BOXED_BADGE, v.className)}>
      <Icon className="size-3" aria-hidden />
      {v.label}
    </span>
  );
}

const needsVerify = (i: DraftInsight) => i.verdict !== "unsupported" && i.review_status !== "verified";

/** Trạng thái gọn cho nút "Nhận định n" ở header: icon trạng thái (cùng icon với badge trong thẻ) + chữ trong aria-label / title. */
function insightStatus(i: DraftInsight): { text: string; icon: typeof CheckCircle2; tone: string } {
  if (i.verdict === "unsupported") return { text: "có mâu thuẫn", icon: XCircle, tone: "text-danger" };
  if (needsVerify(i)) return { text: "cần xác minh", icon: AlertTriangle, tone: "text-warning" };
  if (i.review_status === "verified") return { text: "đã xác minh", icon: ShieldCheck, tone: "text-success" };
  return { text: "có căn cứ", icon: CheckCircle2, tone: "text-success" };
}

/**
 * Nhận định đang chọn theo ticket. Ở module (không ở state) vì sửa / bỏ đổi revision bản nháp → màn Gate 2 remount.
 * `removing`: đang bỏ đúng nhận định này → sau khi bỏ chọn nhận định ở cùng vị trí (hoặc nhận định trước nếu là cuối).
 */
const selection = new Map<string, { id: string; index: number; removing?: boolean }>();

/** Mặc định: nhận định đầu tiên cần xử lý (mâu thuẫn / chờ xác minh), không có thì nhận định 1. -1 = danh sách rỗng. */
function resolveSelected(items: DraftInsight[], stored: { id: string; index: number; removing?: boolean } | undefined): number {
  if (items.length === 0) return -1;
  if (stored) {
    const kept = items.findIndex((i) => i.insight_id === stored.id);
    if (kept >= 0) return kept;
    if (stored.removing) return Math.min(stored.index, items.length - 1);
  }
  const first = items.findIndex((i) => i.verdict === "unsupported" || needsVerify(i));
  return first < 0 ? 0 : first;
}

/* ───────────── Khung ───────────── */

export function BusinessInsightReview({
  draft,
  ticketId,
  busy,
  onSubmit,
  onFormChange,
  onReload,
  charts,
  onFocus,
}: {
  draft: DraftReport;
  ticketId: string;
  /** Bản nháp cũ (stale) hoặc đang gửi một quyết định Gate 2 → tắt mọi thao tác. */
  busy: boolean;
  onSubmit(review: InsightReview, feedback: string | undefined, handlers: InsightSubmitHandlers): void;
  onFormChange(open: boolean): void;
  onReload(): void;
  /** Biểu đồ dashboard Gate 2 (để nối claim → phần biểu đồ làm bằng chứng). */
  charts: readonly DashChart[];
  /** Phần dashboard cần làm nổi: bằng chứng của nhận định đang chọn, hoặc của claim đang trỏ chuột. */
  onFocus(links: SentenceLink[]): void;
}) {
  const { user } = useDemoUser();
  const data = draft.business_insights!;
  const items = data.insights;
  const uid = useId();
  const names = new Map(draft.evidence.rows.map((r) => [r.campaign_id, r.campaign_name]));

  // Bằng chứng mở sẵn cho mọi nhận định (bấm "Ẩn bằng chứng" để thu lại).
  const [expanded, setExpanded] = useState<string[]>(() => items.map((i) => i.insight_id));
  /** Claim đang trỏ chuột / focus bàn phím trong bảng bằng chứng. */
  const [hoverRef, setHoverRef] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [next, setNext] = useState("");
  const [refs, setRefs] = useState<string[]>([]);
  const [confirm, setConfirm] = useState<{ kind: "remove"; id: string } | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [sending, setSending] = useState<"verify" | "remove" | "edit" | null>(null);
  // Tab "Nhận định n": chỉ nhận định đang chọn hiện trong tabpanel. Chọn theo insight_id, giữ qua remount (xem `selection`).
  const panel = useRef<HTMLDivElement>(null);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const [selId, setSelId] = useState<string | null>(() => items[resolveSelected(items, selection.get(ticketId))]?.insight_id ?? null);
  const found = items.findIndex((i) => i.insight_id === selId);
  // id đang chọn biến mất (vd dữ liệu đổi ngoài sửa / bỏ) → quay về luật mặc định.
  const selIndex = found >= 0 ? found : resolveSelected(items, selection.get(ticketId));
  const selected = selIndex >= 0 ? items[selIndex] : undefined;
  useEffect(() => {
    if (selected) selection.set(ticketId, { id: selected.insight_id, index: selIndex });
  }, [ticketId, selected, selIndex]);

  useEffect(() => onFormChange(editing !== null), [editing, onFormChange]);
  useEffect(() => () => onFormChange(false), [onFormChange]);

  // Tải 1 lần cho mỗi revision bản nháp (verify không đổi revision → dùng lại; sửa / bỏ / tạo lại → màn remount, key mới).
  const evidence = useQuery({
    queryKey: ["insight-evidence", user?.id, ticketId, draft.revision],
    queryFn: () => api.getInsightEvidence(ticketId),
    // Luôn tải: cần claim để làm nổi phần dashboard của nhận định đang chọn.
    enabled: items.length > 0,
    staleTime: Infinity,
    retry: false,
  });
  const matches = evidence.data?.report_revision === draft.revision && evidence.data?.evidence_id === data.evidence_id;
  const claims = matches ? evidence.data!.verified_claims : {};

  // Dashboard bên dưới: nhận định đang chọn → mọi phần biểu đồ mà claim của nó dựa vào; trỏ vào 1 bảng claim → chỉ phần của claim đó.
  const selectedRefs = selected?.claim_refs.join("|") ?? "";
  const baseFocus = useMemo(
    () => (selected ? insightLinks(selected.claim_refs.flatMap((r) => (claims[r] ? [claims[r]] : [])), names, charts) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `names` / `claims` dựng lại mỗi render; khóa theo dữ liệu.
    [selectedRefs, evidence.data, matches, charts],
  );
  const hoverFocus = useMemo(
    () => (hoverRef && claims[hoverRef] ? claimLinks(claims[hoverRef], names, charts) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [hoverRef, evidence.data, matches, charts],
  );
  const focus = hoverFocus.length ? hoverFocus : baseFocus;
  useEffect(() => onFocus(focus), [focus, onFocus]);
  useEffect(() => () => onFocus([]), [onFocus]);

  const locked = busy || sending !== null;
  /** Trả focus về tabpanel (nhận định đang chọn) sau dialog / form. */
  const focusPanel = () => requestAnimationFrame(() => panel.current?.focus());

  const send = (kind: NonNullable<typeof sending>, review: InsightReview, fb: string | undefined, after: () => void) => {
    let handled = false;
    setSending(kind);
    setLocalError(null);
    onSubmit(review, fb, {
      onSuccess: () => {
        handled = true;
        after();
      },
      onRefused: (e) => {
        handled = true;
        setLocalError(e.message);
        setConfirm(null);
      },
      onSettled: () => {
        setSending(null);
        // 403 / 409 / lỗi hệ thống: màn Gate 2 đã hiện lỗi riêng → đóng dialog của khung.
        if (!handled) setConfirm(null);
      },
    });
  };

  const startEdit = (item: DraftInsight) => {
    setLocalError(null);
    setEditing(item.insight_id);
    setText(item.text);
    setNext(item.next_analysis ?? "");
    setRefs([...item.claim_refs]);
  };
  const cancelEdit = () => {
    setEditing(null);
    focusPanel();
  };
  const closeConfirm = () => {
    setConfirm(null);
    focusPanel();
  };

  // Đang sửa → khóa đổi tab (giống các thao tác khác). Đổi tab → đóng panel bằng chứng (cache query giữ nguyên).
  const tabLocked = editing !== null;
  const select = (i: number, focus = false) => {
    const item = items[i];
    if (!item || (tabLocked && item.insight_id !== selected?.insight_id)) return;
    if (item.insight_id !== selected?.insight_id) setHoverRef(null);
    setSelId(item.insight_id);
    if (focus) tabs.current[i]?.focus();
  };
  // ←/→ vòng quanh, Home / End; chọn theo focus (automatic activation).
  const onTabKey = (e: KeyboardEvent) => {
    const last = items.length - 1;
    const to =
      e.key === "ArrowRight" ? (selIndex >= last ? 0 : selIndex + 1)
      : e.key === "ArrowLeft" ? (selIndex <= 0 ? last : selIndex - 1)
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : null;
    if (to === null) return;
    e.preventDefault();
    if (!tabLocked) select(to, true);
  };

  const target = confirm ? items.find((i) => i.insight_id === confirm.id) : undefined;
  const targetIndex = target ? items.indexOf(target) + 1 : 0;

  return (
    <>
      {/* Luôn mở (không thu gọn): header kiểu GateBox look="report" — tiêu đề trái, nút "Nhận định n" phải. */}
      {/* Gate 2 rộng (≥ 1200px): khung cao vừa nội dung (tối đa ~55% cột phải, dư thì thân tự cuộn), nhường phần còn lại cho dashboard. Hẹp: cao theo nội dung, tối đa ~55vh. */}
      <section className={cn(REPORT_BOX, "@min-[1200px]:flex @min-[1200px]:min-h-0 @min-[1200px]:flex-col")} aria-labelledby={`${uid}-title`}>
        <div className="flex h-11 shrink-0 items-center gap-3 border-b border-report-divider bg-report-card px-4">
          <h2 id={`${uid}-title`} className="sr-only">
            Nhận định kinh doanh
          </h2>
          {selected && (
            <div className="flex shrink-0 items-center gap-1.5">
              <VerdictBadge verdict={selected.verdict} />
              {selected.review_status === "verified" && (
                <span className={cn(BOXED_BADGE, "border-success/25 bg-success-soft text-success")}>
                  <ShieldCheck className="size-3" aria-hidden />
                  Đã xác minh
                </span>
              )}
            </div>
          )}
          {items.length > 0 && (
            // Nhiều nhận định: cuộn ngang trong hàng, không đẩy tiêu đề.
            <div
              role="tablist"
              aria-label="Nhận định"
              onKeyDown={onTabKey}
              className="scrollbar-subtle ml-auto flex min-w-0 items-center gap-0.5 overflow-x-auto rounded-full border border-[#D6E2F0] bg-[#F1F6FC] p-0.5 dark:border-[#2B5A93]/50 dark:bg-[#0F2A4F]"
            >
              {items.map((item, i) => {
                const st = insightStatus(item);
                const on = i === selIndex;
                const off = tabLocked && !on;
                return (
                  <button
                    key={item.insight_id}
                    ref={(el) => {
                      tabs.current[i] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`${uid}-tab-${i}`}
                    aria-selected={on}
                    aria-controls={`${uid}-panel`}
                    tabIndex={on ? 0 : -1}
                    aria-label={`Nhận định ${i + 1}, ${st.text}`}
                    title={off ? "Lưu hoặc hủy chỉnh sửa trước" : `Nhận định ${i + 1}: ${st.text}`}
                    disabled={off}
                    onClick={() => select(i)}
                    className={cn(
                      "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-[11px] leading-4 font-semibold whitespace-nowrap transition-colors duration-150",
                      "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-accent/60 disabled:cursor-not-allowed disabled:opacity-50",
                      // Cùng màu chọn với PartTabs.
                      on
                        ? "bg-[#D5E1EF] text-[#0B1220] dark:bg-[#1E4E8C]/60 dark:text-white"
                        : "text-[#1F2A3D] hover:bg-[#E2EAF4]/60 hover:text-[#0B1220] dark:text-[#A9C1DE] dark:hover:bg-white/6 dark:hover:text-white",
                    )}
                  >
                    <st.icon className={cn("size-3.5 shrink-0", st.tone)} aria-hidden />
                    Nhận định {i + 1}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <div className="scrollbar-subtle max-h-[min(55vh,560px)] space-y-3 overflow-y-auto px-4 py-3 text-[13px] leading-5 text-report-title @min-[1200px]:max-h-none @min-[1200px]:min-h-0">
        {localError && (
          <Banner tone="danger" title="Chưa cập nhật được nhận định">
            <p>{localError}</p>
            <p className="text-xs text-fg-subtle">Bản nháp giữ nguyên, nội dung bạn đã nhập vẫn còn.</p>
          </Banner>
        )}
        {items.length === 0 ? (
          <p className="text-[13px] text-report-muted">Bản nháp hiện không có nhận định để gửi.</p>
        ) : (
          <div
            ref={panel}
            role="tabpanel"
            id={`${uid}-panel`}
            aria-labelledby={`${uid}-tab-${selIndex}`}
            tabIndex={0}
            className="rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-brand-600/40"
          >
            {selected && [selected].map((item) => {
              const i = selIndex;
              const n = i + 1;
              const open = expanded.includes(item.insight_id);
              const isEditing = editing === item.insight_id;
              const others = locked || (editing !== null && !isEditing);
              const v = item.verification;
              const panelId = `${uid}-ev-${i}`;
              return (
                <div key={item.insight_id} className="rounded-lg border border-report-line bg-report-card px-3.5 py-3">
                  <h3 id={`${uid}-h-${i}`} className="sr-only">
                    Nhận định {n}
                  </h3>
                  <p className="mt-0 text-[14px] leading-6 break-words whitespace-pre-wrap text-report-title">{item.text}</p>
                  {item.next_analysis && (
                    <p className="mt-1 text-xs leading-5 break-words whitespace-pre-wrap text-report-muted">Bước kiểm tra tiếp theo: {item.next_analysis}</p>
                  )}
                  {item.review_status === "verified" && v && (
                    <p className="mt-1 text-xs leading-5 text-report-muted">
                      Xác minh bởi {findUser(v.verified_by)?.label || v.verified_by} lúc {formatDateTimeFull(v.verified_at)}
                      {v.reason ? ` · Lý do: ${v.reason}` : ""}
                    </p>
                  )}
                  {item.verdict === "unsupported" && <p className="mt-1 text-xs text-danger">Nhận định mâu thuẫn sẽ bị loại khi gửi báo cáo.</p>}

                  {!isEditing && (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        aria-expanded={open}
                        aria-controls={panelId}
                        aria-label={`${open ? "Ẩn" : "Xem"} bằng chứng của nhận định ${n}`}
                        disabled={busy || (editing !== null && !isEditing)}
                        onClick={() => setExpanded(open ? expanded.filter((x) => x !== item.insight_id) : [...expanded, item.insight_id])}
                      >
                        <ChevronDown className={cn("size-3.5 transition-transform motion-reduce:transition-none", open && "rotate-180")} aria-hidden />
                        {open ? "Ẩn bằng chứng" : "Xem bằng chứng"}
                      </Button>
                      {needsVerify(item) && (
                        <Button
                          size="sm"
                          variant="primary"
                          aria-label={`Xác minh nhận định ${n}`}
                          disabled={others || busy}
                          loading={sending === "verify"}
                          // Như bản của Ý: bấm là xác minh luôn, không hộp thoại / lý do.
                          onClick={() => {
                            if (locked) return;
                            send(
                              "verify",
                              {
                                action: "verify",
                                insight_id: item.insight_id,
                                content_hash: item.content_hash,
                                evidence_refs: [...item.claim_refs],
                              },
                              undefined,
                              focusPanel,
                            );
                          }}
                        >
                          Xác minh
                        </Button>
                      )}
                      <Button size="sm" aria-label={`Sửa nhận định ${n}`} disabled={others} onClick={() => startEdit(item)}>
                        Sửa
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        aria-label={`Bỏ nhận định ${n}`}
                        disabled={others}
                        onClick={() => setConfirm({ kind: "remove", id: item.insight_id })}
                      >
                        Bỏ
                      </Button>
                    </div>
                  )}

                  {open && !isEditing && (
                    <div id={panelId} className="mt-2.5" role="region" aria-label={`Bằng chứng của nhận định ${n}`}>
                      <EvidenceState q={evidence} matches={matches} onReload={onReload}>
                        <ul className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-2">
                          {item.claim_refs.map((ref) =>
                            claims[ref] ? (
                              <ClaimCard
                                key={ref}
                                view={describeClaim(claims[ref], names)}
                                active={hoverRef === ref}
                                onActive={(on) => setHoverRef((cur) => (on ? ref : cur === ref ? null : cur))}
                              />
                            ) : (
                              <li key={ref} className="text-xs text-danger">
                                Không tìm thấy claim {ref.slice(0, 12)}… trong bằng chứng.
                              </li>
                            ),
                          )}
                        </ul>
                      </EvidenceState>
                    </div>
                  )}

                  {isEditing && (
                    <EditForm
                      n={n}
                      uid={`${uid}-f-${i}`}
                      item={item}
                      text={text}
                      next={next}
                      refs={refs}
                      setText={setText}
                      setNext={setNext}
                      setRefs={setRefs}
                      claims={claims}
                      names={names}
                      evidence={evidence}
                      matches={matches}
                      sending={sending === "edit"}
                      disabled={locked}
                      onReload={onReload}
                      onCancel={cancelEdit}
                      onSave={() =>
                        send(
                          "edit",
                          { action: "edit", insight_id: item.insight_id, text: text.trim(), next_analysis: next.trim() || null, claim_refs: refs },
                          undefined,
                          () => setEditing(null),
                        )
                      }
                    />
                  )}
                </div>
              );
            })}
          </div>
        )}
        </div>
      </section>

      {/* Portal: dialog `fixed`, không để vùng @container của màn Gate giới hạn. */}
      {typeof document !== "undefined" &&
        createPortal(
          <>
            <Dialog open={confirm?.kind === "remove" && !!target} onClose={closeConfirm} title={`Bỏ nhận định ${targetIndex}?`}>
              {target && (
                <>
                  <p className="text-sm text-fg">Bỏ nhận định này? Các xác minh hiện có sẽ bị xoá.</p>
                  <p className="mt-2 text-xs text-fg-muted">Hệ thống tạo bản nháp mới không còn nhận định này; các nhận định còn lại phải xác minh lại.</p>
                  <div className="mt-4 flex justify-end gap-2">
                    <Button onClick={closeConfirm} disabled={sending === "remove"}>
                      Hủy
                    </Button>
                    <Button
                      variant="danger"
                      loading={sending === "remove"}
                      disabled={busy}
                      onClick={() => {
                        // Sau khi bỏ, màn remount: chọn nhận định ở cùng vị trí (hoặc trước đó nếu là cuối).
                        selection.set(ticketId, { id: target.insight_id, index: items.indexOf(target), removing: true });
                        send("remove", { action: "remove", insight_id: target.insight_id }, undefined, closeConfirm);
                      }}
                    >
                      Bỏ nhận định
                    </Button>
                  </div>
                </>
              )}
            </Dialog>

          </>,
          document.body,
        )}
    </>
  );
}

/* ───────────── Phần con ───────────── */

/** Mỗi claim = 1 bảng con (xếp lưới): tiêu đề · các dòng chỉ số – giá trị (không hàng tiêu đề cột) · dòng kết quả ở chân bảng. Đối tượng + kỳ ở tooltip dòng. */
function ClaimCard({ view, active, onActive }: { view: ClaimView; active: boolean; onActive(on: boolean): void }) {
  // Trỏ chuột / Tab vào bảng → dashboard chỉ làm nổi phần của claim này.
  return (
    <li
      tabIndex={0}
      onMouseEnter={() => onActive(true)}
      onMouseLeave={() => onActive(false)}
      onFocus={() => onActive(true)}
      onBlur={() => onActive(false)}
      className={cn(
        "overflow-hidden rounded-md border bg-report-sub transition-colors outline-none focus-visible:ring-2 focus-visible:ring-accent",
        active ? "border-report-title/50" : "border-report-line",
      )}
    >
      <table className="w-full border-collapse text-xs leading-5">
        <caption className="border-b border-report-line px-3 py-1.5 text-left font-semibold text-report-title" title={view.code}>
          {view.title} <span className="font-normal text-report-muted">· {view.relation}</span>
        </caption>
        <tbody>
          {view.operands.map((o, k) => (
            <tr key={k} className="border-t border-report-line" title={`${o.subject} · ${o.period}`}>
              <td className="px-3 py-1 text-report-title">{o.metric}</td>
              <td className="px-3 py-1 text-right font-medium whitespace-nowrap tabular-nums text-report-title">{o.value}</td>
            </tr>
          ))}
        </tbody>
        {view.result && (
          <tfoot>
            <tr className="border-t border-report-line">
              <td colSpan={2} className="px-3 py-1.5 font-medium text-report-muted">
                {view.result}
              </td>
            </tr>
          </tfoot>
        )}
      </table>
    </li>
  );
}

type EvidenceQuery = { isPending: boolean; isError: boolean; isFetching: boolean; data?: InsightEvidence; refetch(): unknown };

/** Đang tải · lỗi (thử lại) · bằng chứng khác bản nháp đang xem (tải lại báo cáo) · đủ → children. */
function EvidenceState({ q, matches, onReload, children }: { q: EvidenceQuery; matches: boolean; onReload(): void; children: ReactNode }) {
  if (q.isPending)
    return (
      <div role="status" className="space-y-1.5">
        <span className="sr-only">Đang tải bằng chứng…</span>
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    );
  if (q.isError)
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-danger">
        Không tải được bằng chứng.
        <Button size="sm" loading={q.isFetching} onClick={() => void q.refetch()}>
          Thử lại
        </Button>
      </div>
    );
  if (!matches)
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-warning">
        Bằng chứng đã đổi, tải lại báo cáo.
        <Button size="sm" onClick={onReload}>
          Tải lại báo cáo
        </Button>
      </div>
    );
  return <>{children}</>;
}

function EditForm({
  n,
  uid,
  item,
  text,
  next,
  refs,
  setText,
  setNext,
  setRefs,
  claims,
  names,
  evidence,
  matches,
  sending,
  disabled,
  onReload,
  onCancel,
  onSave,
}: {
  n: number;
  uid: string;
  item: DraftInsight;
  text: string;
  next: string;
  refs: string[];
  setText(v: string): void;
  setNext(v: string): void;
  setRefs(v: string[]): void;
  claims: InsightEvidence["verified_claims"];
  names: ReadonlyMap<string, string>;
  evidence: EvidenceQuery;
  matches: boolean;
  sending: boolean;
  disabled: boolean;
  onReload(): void;
  onCancel(): void;
  onSave(): void;
}) {
  const refsOk = refs.length >= 1 && refs.length <= MAX_REFS && refs.every((r) => r in claims);
  const unchanged =
    text.trim() === item.text && (next.trim() || null) === (item.next_analysis ?? null) && refs.length === item.claim_refs.length && refs.every((r, k) => r === item.claim_refs[k]);
  const canSave = matches && refsOk && !!text.trim() && !unchanged && !disabled;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canSave) onSave();
  };
  return (
    <form onSubmit={submit} aria-label={`Sửa nhận định ${n}`} className="mt-3 space-y-3 border-t border-report-divider pt-3">
      <div>
        <label htmlFor={`${uid}-text`} className="mb-1 block text-xs font-medium text-report-title">
          Nội dung nhận định
        </label>
        <Textarea id={`${uid}-text`} value={text} onChange={setText} max={INSIGHT_TEXT_MAX} rows={3} invalid={!text.trim()} autoFocus />
      </div>
      <div>
        <label htmlFor={`${uid}-next`} className="mb-1 block text-xs font-medium text-report-title">
          Bước kiểm tra tiếp theo (không bắt buộc)
        </label>
        <Textarea id={`${uid}-next`} value={next} onChange={setNext} max={INSIGHT_TEXT_MAX} rows={2} />
      </div>
      <fieldset>
        <legend className="mb-1 text-xs font-medium text-report-title">
          Claim đã kiểm chứng <span className="font-normal text-report-muted tabular-nums">(đã chọn {refs.length} / tối đa {MAX_REFS}, ít nhất 1)</span>
        </legend>
        <EvidenceState q={evidence} matches={matches} onReload={onReload}>
          <ul className="scrollbar-subtle max-h-64 space-y-1.5 overflow-y-auto pr-1">
            {Object.entries(claims).map(([ref, claim]) => {
              const view = describeClaim(claim, names);
              const checked = refs.includes(ref);
              const id = `${uid}-c-${ref}`;
              return (
                <li key={ref} className={cn("flex gap-2 rounded-md border px-2.5 py-2", checked ? "border-report-title/40 bg-report-sub" : "border-report-line")}>
                  <input
                    id={id}
                    type="checkbox"
                    className="mt-0.5 size-4 shrink-0 accent-current"
                    checked={checked}
                    disabled={disabled || (!checked && refs.length >= MAX_REFS)}
                    onChange={(e) => setRefs(e.target.checked ? [...refs, ref] : refs.filter((r) => r !== ref))}
                  />
                  <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer text-xs leading-5">
                    <span className="font-semibold text-report-title" title={view.code}>
                      {view.title} <span className="font-normal text-report-muted">· {view.relation}</span>
                    </span>
                    {view.operands.map((o, k) => (
                      <span key={k} className="flex flex-wrap gap-x-1.5">
                        <span className="text-report-title">{o.name}</span>
                        <span className="text-report-muted">{o.period}</span>
                        <span className="ml-auto font-medium tabular-nums">{o.value}</span>
                      </span>
                    ))}
                    {view.result && <span className="block font-medium text-report-muted">{view.result}</span>}
                  </label>
                </li>
              );
            })}
          </ul>
        </EvidenceState>
        {matches && refs.length === 0 && <p className="mt-1 text-xs text-danger">Chọn ít nhất 1 claim.</p>}
      </fieldset>
      <p className="flex items-start gap-1.5 text-xs text-warning">
        <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        Lưu sẽ tạo bản nháp mới, các xác minh hiện có sẽ bị xoá.
      </p>
      <div className="flex justify-end gap-2">
        <Button size="sm" onClick={onCancel} disabled={sending}>
          Hủy
        </Button>
        <Button size="sm" type="submit" variant="primary" loading={sending} disabled={!canSave}>
          Lưu
        </Button>
      </div>
    </form>
  );
}
