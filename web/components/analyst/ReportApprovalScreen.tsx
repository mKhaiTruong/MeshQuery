"use client";
import { Fragment, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ArrowLeftRight, BookOpenText, CheckCircle2, ChevronDown, ChevronRight, ChevronsUp, ClipboardList, DatabaseZap, Lock, MinusCircle, RotateCcw, Table2, XCircle } from "lucide-react";
import type { ApiError, CheckResult, DomainResult, EvidenceBundle, InsightReview, ReportDecision, Ticket, TicketView } from "@/lib/contract";
import { EDITED_SUMMARY_MAX } from "@/lib/contract";
import { usePlan } from "@/hooks/tickets";
import { useReloadTicket, useReportDecision } from "@/hooks/mutations";
import { useDemoUser } from "@/hooks/useDemoUser";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api-error";
import { markForbidden } from "@/lib/forbidden";
import { setGatePart, useGatePart, useScrollToPart } from "@/lib/gate-part";
import { toast } from "@/lib/toast";
import { canApproveReport, canRegenerateReport, reportSummaryMode, type SummaryMode } from "@/lib/ticket-selectors";
import { cellNumber, formatCell, formatDateTimeFull } from "@/lib/format";
import { DOMAIN_CLASS, TONE_CLASS, domainLabel, ticketBadge } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { Banner, Button, Skeleton, Textarea } from "@/components/ui";
import { ResultSection } from "@/components/report/ResultSection";
import { GATE2_TABS } from "@/components/shell/PartTabs";
import { VerticalPartTabs } from "@/components/report/VerticalPartTabs";
import { ComparisonTable, comparisonTitle, RoasTable, ThresholdSentence } from "@/components/report/RoasTable";
import { DashboardCards, DashboardCharts, FlagPill, periodTitle } from "@/components/report/Dashboard";
import { quickTake, QuickTakeCard } from "@/components/manager/PublishedReportScreen";
import { MetricResult } from "@/components/report/MetricResult";
import { isDeterministicReport, metricOperation } from "@/lib/metric";
import { emptyResultCopy, groupByPeriod } from "@/lib/evidence";
import { buildDashboard, type Dashboard } from "@/lib/dashboard-rules";
import type { SentenceLink } from "@/lib/sentence-charts";
import { DecisionDialog, ForbiddenPanel, GATE_PILL, GateActionBar, GateFrame, GateTicketBar, StaleBanner, dialogError, type Pending } from "./GateCommon";
import { BOX_PILL, GateBox, GateColumns, REPORT_BOX, SCROLL_BODY, TABLE_TEXT, autoBoxes } from "./GateBoxes";
import { BOXED_BADGE, BOXED_TAG, DOMAIN_ICON, PlanOverview, QueryBlocks, QueryRow, TableSource } from "./PlanParts";
import { BusinessInsightReview, type InsightSubmitHandlers } from "./BusinessInsightReview";

/** A2 — Gate 2 (W 3.1–3.4). */
export function ReportApprovalScreen({ view, entering }: { view: TicketView; entering: boolean }) {
  const draft = view.draft_report;
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  // Sửa nhận định có thể tăng revision mà không đổi lời diễn giải. Giữ lời chưa gửi qua lần remount đó.
  const [summaryEdit, setSummaryEdit] = useState<{ reportId: string; original: string | null; text: string } | null>(null);
  // GET /tickets/{id} không trả 403 mà chỉ ẩn draft_report → gọi /plan để lấy 403 + denied_domains.
  const planQ = usePlan(id, !draft);
  const forbidden = planQ.error instanceof ApiRequestError && planQ.error.isForbiddenDomain ? planQ.error.body : null;

  useEffect(() => {
    if (forbidden && user) markForbidden(user.id, id);
  }, [forbidden, user, id]);
  // Mở ticket → "Dashboard" (nửa dưới cột phải); rời ticket → "Toàn bộ". Trước khi vẽ → không nháy "Toàn bộ".
  useLayoutEffect(() => {
    setGatePart(id, "dashboard");
    return () => setGatePart(id, "all");
  }, [id]);

  if (!draft)
    return (
      <GateFrame>
        <div className="space-y-3 px-(--gate-x)">
          <GateTicketBar ticket={view.ticket} clarifications={view.clarifications} />
          {forbidden ? <ForbiddenPanel error={forbidden} /> : <Skeleton className="h-24 w-full" />}
        </div>
      </GateFrame>
    );
  const summary = summaryEdit && summaryEdit.reportId === draft.report_id && summaryEdit.original === draft.summary_text
    ? summaryEdit.text
    : draft.summary_text ?? "";
  return (
    <ReportBody
      key={`${draft.report_id}-${draft.revision ?? 1}`}
      view={view}
      entering={entering}
      summary={summary}
      setSummary={(text) => setSummaryEdit({ reportId: draft.report_id, original: draft.summary_text, text })}
      clearSummary={() => setSummaryEdit(null)}
    />
  );
}

/** Thẻ số + biểu đồ như Manager sẽ thấy, không có lời diễn giải. */
function DraftDashboard({ dashboard, rows, aiSuggested, focus, quick }: {
  dashboard: Dashboard;
  rows: EvidenceBundle["rows"];
  aiSuggested: boolean;
  focus?: readonly SentenceLink[];
  quick?: boolean;
}) {
  const { cards, charts } = dashboard;
  const take = quick ? quickTake(rows) : undefined;
  return (
    // Co biểu đồ cho vừa phần còn lại của vùng nội dung (không phải cuộn); quá thấp (dưới ~200px / khung) mới cuộn.
    <div className={cn("flex flex-col gap-1.5 px-(--gate-x) pt-1.5 pb-3", SCROLL_BODY)}>
      {cards.length + charts.length === 0 && (
        <div className={cn(REPORT_BOX, "shrink-0 px-4 py-3 text-[13px] leading-5")}>
          <h2 className="font-semibold">Báo cáo này chưa có số liệu để vẽ dashboard</h2>
          <p className="text-fg-subtle">Xem bảng thô của từng nguồn ở mục “Kết quả truy vấn”.</p>
        </div>
      )}
      <DashboardCards cards={cards} />
      {charts.length > 0 && (
        <>
          <span className="shrink-0 self-start rounded-full border border-ink-line px-2 py-0.5 text-xs text-fg-subtle">
            {aiSuggested ? "AI gợi ý" : "Theo rule"}
          </span>
          <DashboardCharts charts={charts} focus={focus} fit />
        </>
      )}
      {take && (
        <div className="shrink-0">
          <QuickTakeCard take={take} />
        </div>
      )}
    </div>
  );
}

/**
 * Mục "Đối chiếu": chỉ các bảng thô, mỗi nguồn 1 cột. Bấm một bảng → bên dưới hiện kế hoạch và truy vấn đã tạo ra bảng đó.
 * Luôn giữ trong trang, chỉ ẩn → nhớ bảng đang chọn.
 */
function EvidenceView({
  ticketId,
  evidence,
  hidden,
  compact,
  className,
  onPick,
}: {
  ticketId: string;
  evidence: EvidenceBundle;
  hidden: boolean;
  /** Tab Báo cáo: nằm dưới bảng kết quả, chiếm ~45% chiều cao, 2 bảng giãn kín và cuộn khi dài. */
  compact?: boolean;
  className?: string;
  onPick?(id: string | null): void;
}) {
  const results = evidence.domain_results;
  const domains = [...new Set(results.map((r) => r.domain))];
  // 2 nguồn: bề ngang chia theo số cột của bảng. 1 nguồn nhiều kỳ: các kỳ cạnh nhau.
  const widths = domains.length > 1 ? domains.map((d) => Math.max(1, ...results.filter((r) => r.domain === d).map((r) => r.columns.length))) : results.slice(0, 2).map(() => 1);

  const [picked, setPicked] = useState<string | null>(null);
  // Báo nơi dùng bảng thô nào đang mở nguồn gốc (tab Báo cáo: thu bảng ROAS).
  useEffect(() => onPick?.(picked), [picked, onPick]);
  const before = useRef(picked);
  const current = results.findIndex((r) => r.query_id === picked);
  const planQ = usePlan(ticketId, current >= 0);
  const query = planQ.data?.queries.find((q) => q.query_id === picked);
  const panelId = useId();
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current?.scrollIntoView({ block: "nearest" });
  }, [picked, query]);

  const pick = (e: MouseEvent<HTMLElement>, id: string) => {
    if (e.detail < 2) before.current = picked;
    // Bôi đen số trong bảng không phải là chọn bảng; nháy đúp để bôi đen thì trả lại bảng đang chọn trước đó.
    if (!(e.target as Element).closest("button") && window.getSelection()?.toString()) {
      if (e.detail === 2) setPicked(before.current);
      return;
    }
    setPicked(picked === id ? null : id);
  };

  return (
    <div hidden={hidden} className={cn("px-(--gate-x) pt-1.5", compact ? cn(SCROLL_BODY, "pb-12 @min-[900px]:flex-[45_1_0%]! @min-[900px]:pb-3") : cn("pb-12", SCROLL_BODY), className)}>
      <div
        className={cn("grid grid-flow-dense grid-cols-[minmax(0,1fr)] gap-4 @min-[900px]:grid-cols-(--cols)", compact && "@min-[900px]:min-h-full")}
        style={{ "--cols": widths.map((w) => `minmax(0, ${w}fr)`).join(" ") } as CSSProperties}
      >
        {results.map((r, i) => {
          const Icon = DOMAIN_ICON[r.domain] ?? DatabaseZap;
          const on = i === current;
          return (
            <section
              key={r.query_id}
              onClick={(e) => pick(e, r.query_id)}
              style={{ order: i }}
              className={cn(
                REPORT_BOX,
                "min-w-0 cursor-pointer",
                on ? cn("outline-2 -outline-offset-1", DOMAIN_CLASS[r.domain]?.outline) : "hover:border-zinc-500 hover:shadow-md dark:hover:border-white/30",
                domains.length > 1 && (r.domain === domains[0] ? "@min-[900px]:col-start-1" : "@min-[900px]:col-start-2"),
              )}
            >
              <h2>
                <button
                  type="button"
                  aria-expanded={on}
                  aria-controls={on ? panelId : undefined}
                  // Header kiểu GateBox look="report": trắng 44px, kẻ dưới mảnh, icon xám đậm, tiêu đề 15px.
                  className="flex h-11 w-full items-center gap-2 border-b border-report-divider bg-report-card px-4 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
                >
                  <Icon className="size-[18px] shrink-0 text-report-body" aria-hidden />
                  <span className="truncate text-[15px] leading-5 font-semibold text-report-title">{rawTitle(r, results)}</span>
                  {r.status === "source_error" && <SourceError />}
                  <ChevronDown className={cn("ml-auto size-4 shrink-0 text-report-faint transition-transform motion-reduce:transition-none", on && "rotate-180")} aria-hidden />
                </button>
              </h2>
              <RawTable r={r} large />
              {r.rows.length === 0 && <p className="px-4 py-2.5 text-[13px] text-fg-muted">Không có dòng nào.</p>}
            </section>
          );
        })}
        {/* Màn hẹp: nằm ngay dưới bảng đang chọn. Màn rộng: dưới mọi bảng, hết bề ngang. */}
        {current >= 0 && (
          <section
            ref={panel}
            id={panelId}
            aria-label={`Nguồn gốc ${rawTitle(results[current], results)}`}
            style={{ "--after": current } as CSSProperties}
            className={cn(REPORT_BOX, "order-(--after) min-w-0 scroll-mb-4 @min-[900px]:order-last @min-[900px]:col-span-full")}
          >
            {planQ.data && query ? (
              <TableSource key={query.query_id} plan={planQ.data} query={query} />
            ) : planQ.isError || planQ.data ? (
              <p className="px-4 py-3 text-[13px] text-fg-muted">{planQ.isError ? "Không tải được kế hoạch." : "Không tìm thấy truy vấn của bảng này."}</p>
            ) : (
              <Skeleton className="m-4 h-40" />
            )}
          </section>
        )}
      </div>
    </div>
  );
}

/** Chưa kéo: bảng ROAS được ưu tiên hơn bảng so sánh. */
const LEFT_DEFAULT = autoBoxes([1, 1], [1, 1]);
const RIGHT_DEFAULT = autoBoxes([3, 1], [1, 10]);
const GATE2_TABS_WITHOUT_INSIGHTS = GATE2_TABS.filter((tab) => tab.id !== "evidence");

function ReportBody({ view, entering, summary, setSummary, clearSummary }: {
  view: TicketView;
  entering: boolean;
  summary: string;
  setSummary(text: string): void;
  clearSummary(): void;
}) {
  const draft = view.draft_report!;
  const ev = draft.evidence;
  const insights = draft.business_insights;
  const chartId = draft.chart_choice?.id;
  const dash = useMemo(() => buildDashboard(ev, chartId), [ev, chartId]);
  const aiSuggested = draft.chart_choice?.source === "llm" && dash.charts[0]?.id === chartId;
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  const decide = useReportDecision(id);
  const reload = useReloadTicket(id);
  const original = draft.summary_text;
  const [dialog, setDialog] = useState<"revise" | "reject" | null>(null);
  const [stale, setStale] = useState(false);
  const [forbidden, setForbidden] = useState<ApiError | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  // Tab Báo cáo: bảng thô đang mở nguồn gốc → thu bảng ROAS.
  const [rawPicked, setRawPicked] = useState<string | null>(null);
  // Nhận định kinh doanh → phần dashboard làm bằng chứng (cùng cách làm nổi của "Nghe báo cáo").
  const [insightFocus, setInsightFocus] = useState<SentenceLink[]>([]);
  // Phần đang xem, chọn ở thanh tab dưới thanh ticket.
  // Gate 2 không có tab "Toàn bộ": store mặc định "all" (trước khi effect đặt "dashboard") → coi như Dashboard.
  const rawPart = useGatePart(id);
  const part = rawPart === "all" || (rawPart === "evidence" && !insights) ? "dashboard" : rawPart;
  const top = useScrollToPart(part);
  const report = part === "report";
  const evidence = part === "evidence";
  const dashboard = part === "dashboard";
  // 422 của lần revise trước (feedback mơ hồ / Planner không hiểu) → hiện trong dialog.
  const [refusal, setRefusal] = useState<ApiError | null>(null);
  // 409 khi revise mà draft không tạo lại được (khác 409 lệch revision → StaleBanner).
  const [cannotRegenerate, setCannotRegenerate] = useState<string | null>(null);
  // 422 khi approve (PR #48 / #50): edited_summary sai số so với evidence (`invalid_request`) hoặc sai schema
  // (`validation`). Hiện ngay dưới ô lời diễn giải, giữ chữ Analyst đã sửa; gõ tiếp thì xóa lỗi.
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [insightFormOpen, setInsightFormOpen] = useState(false);
  const editSummary = (v: string) => {
    setSummary(v);
    setSummaryError(null);
  };
  // Báo cáo INT-02 (query / rank / filter / trend): bảng metric_table / trend_table thay cho rows ROAS,
  // lời render tất định, backend chỉ nhận edited_summary đúng y bản render → khóa ô sửa (vẫn Revise / Reject được).
  // INT-02 chưa có lời → không có bản render nào để gửi → ẩn ô, tắt Approve (issue #77).
  const deterministic = isDeterministicReport(ev);
  const mode = reportSummaryMode(draft);
  const locked = mode === "locked";
  const unavailable = mode === "unavailable";
  // Analyst được gõ lời (UC03 / plan khác) — có lời sẵn hoặc bắt buộc tự viết.
  const typeable = mode === "editable" || mode === "required";
  // Lời cố định theo số liệu (INT-02): 409 của backend không bảo sửa lời → UI dùng câu riêng.
  const fixedSummary = locked || unavailable;
  const metricOp = view.plan ? metricOperation(view.plan.operations) : null;
  // rows = []: plan 2 domain → "đối soát chưa chạy"; plan 1 domain (PR #52, vd so sánh kỳ chỉ Marketing) → câu riêng.
  const empty = emptyResultCopy({
    audience: "analyst",
    domains: view.plan?.domains ?? ev.domain_results.map((d) => d.domain),
    periods: view.plan?.queries.map((q) => q.period),
    compare: !!view.plan?.operations.some((o) => o.op === "compare_period"),
  });
  const dirty = mode === "editable" && summary.trim() !== (original ?? "").trim();
  // Backend trước PR #31 không có DraftReport.revision và từ chối field lạ `report_revision` (422 extra_forbidden)
  // → chỉ gửi / hiện khi draft có `revision` (backend mới luôn trả, mặc định 1).
  const draftRevision: number | undefined = draft.revision ?? undefined;
  const regenerable = canRegenerateReport(ev.checks);
  const failedCheck = ev.checks.number === "fail" ? "Number check" : "Grain check";
  const periods = deterministic ? [] : groupByPeriod(ev.rows);
  const comparison = ev.comparisons?.[0];
  const missingSummary = typeable && !summary.trim();
  const insightsPending = insights?.insights.some((i) => i.verdict === "unsupported" || i.review_status !== "verified");
  const canApprove = canApproveReport(view, summary) && !stale && !insightFormOpen;
  // Việc Analyst cần biết, cạnh 2 nhãn check ở thanh đáy (kết quả check đã có ở nhãn).
  const notice = stale
    ? "Bản đang xem đã cũ, cần tải lại"
    : insightFormOpen
      ? "Lưu hoặc hủy chỉnh sửa nhận định trước khi gửi"
      : unavailable
      ? "Không Duyệt được: báo cáo chưa có lời tự động"
      : missingSummary
        ? "Cần viết lời diễn giải trước khi gửi"
        : dirty
          ? "Lời diễn giải đã sửa"
          : insightsPending ? "Chỉ nhận định đã xác minh hợp lệ được gửi" : null;

  /** 409 sau revise: ticket không đổi → draft không tạo lại được; đã đổi → người khác vừa xử lý (stale). */
  const handleReviseConflict = async (e: ApiRequestError) => {
    try {
      const fresh = await api.getTicket(id);
      const d = fresh.draft_report;
      const unchanged =
        fresh.ticket.status === "awaiting_report_review" &&
        d != null &&
        d.revision === draftRevision &&
        d.evidence.plan_revision === ev.plan_revision;
      if (unchanged) return setCannotRegenerate(e.message);
    } catch {
      /* không kiểm tra được → coi như stale để Analyst tải lại */
    }
    setStale(true);
  };

  // Cảnh báo khi rời trang với lời đã sửa (D7)
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const send = (body: Omit<ReportDecision, "revision" | "report_revision">, insight?: InsightSubmitHandlers) => {
    // revision = plan đã sinh draft; report_revision = draft đang xem → không duyệt nhầm draft cũ (lệch → 409).
    const full: ReportDecision = {
      ...body,
      revision: ev.plan_revision,
      ...(draftRevision !== undefined ? { report_revision: draftRevision } : {}),
    };
    setPending(body.action);
    decide.mutate(full, {
      onSettled: () => {
        setPending(null);
        insight?.onSettled();
      },
      onSuccess: () => {
        // Toast revise nằm ở useReportDecision (màn này remount ngay sau revise).
        setDialog(null);
        setRefusal(null);
        if (body.action === "revise" && !body.insight_review) clearSummary();
        insight?.onSuccess();
        if (body.action === "reject") toast("Đã từ chối ticket — Manager sẽ thấy lý do", "info");
      },
      onError: (e) => {
        // insight_review: 422 / 429 → hiện trong khung nhận định (giữ chữ đã gõ); 403 / 409 / lỗi khác → như revise thường.
        if (insight && e instanceof ApiRequestError && (e.status === 422 || e.isRateLimited)) return insight.onRefused(e.body);
        // 422 revise bị từ chối / 422 Pydantic / 429 hết lượt AI: giữ dialog + chữ đã gõ, hiện lý do (+ chip).
        const inDialog = dialogError(e, body.action);
        if (inDialog) return setRefusal(inDialog);
        setDialog(null);
        if (!(e instanceof ApiRequestError)) return toast("Đã có lỗi hệ thống", "danger");
        if (e.isForbiddenDomain) {
          if (user) markForbidden(user.id, id);
          return setForbidden(e.body);
        }
        if (e.status === 409) return body.action === "revise" ? void handleReviseConflict(e) : setStale(true);
        if (body.action === "approve" && body.edited_summary !== undefined && summaryRejected(e)) {
          return setSummaryError(e.message);
        }
        toast(e.message, "danger");
      },
    });
  };

  if (forbidden)
    return (
      <GateFrame>
        <div className="space-y-3 px-(--gate-x)">
          <GateTicketBar ticket={view.ticket} clarifications={view.clarifications} />
          <ForbiddenPanel error={forbidden} />
        </div>
      </GateFrame>
    );

  return (
    <GateFrame contained className={entering ? "gate-enter" : undefined}>
      {/*
        Bố cục (container của GateFrame):
        ≥ 1200px — 2 cột như mockup kết quả Manager: trái minmax(320px,1fr) (đầu trang · Lời diễn giải · tab dọc, tự cuộn) |
        phải minmax(0,4fr): Nhận định kinh doanh (nửa trên, ≥ 260px) trên phần theo tab (nửa dưới; hết cột khi không có nhận định).
        < 1200px — 1 cột: aside / cột phải là `contents`, thứ tự bằng `order`: đầu trang + lời (1) → nhận định (2) → tab (3) → nội dung (4).
      */}
      <div
        ref={top}
        className="flex flex-1 flex-col gap-3 @min-[1200px]:grid @min-[1200px]:min-h-0 @min-[1200px]:grid-cols-[minmax(320px,1fr)_minmax(0,4fr)] @min-[1200px]:grid-rows-[minmax(0,1fr)] @min-[1200px]:gap-x-6 @min-[1200px]:px-6"
      >
      <aside
        aria-label="Ticket và lời diễn giải"
        className="scrollbar-subtle contents @min-[1200px]:flex @min-[1200px]:min-h-0 @min-[1200px]:flex-col @min-[1200px]:gap-4 @min-[1200px]:overflow-y-auto @min-[1200px]:py-5 @min-[1200px]:pr-5 @min-[1200px]:border-r @min-[1200px]:border-ink-line"
      >
      <div className="order-1 space-y-3 px-(--gate-x) pt-4 @min-[1200px]:flex @min-[1200px]:min-h-0 @min-[1200px]:flex-1 @min-[1200px]:flex-col @min-[1200px]:gap-4 @min-[1200px]:space-y-0 @min-[1200px]:px-0 @min-[1200px]:pt-0">
        <ReportHeader
          ticket={view.ticket}
          clarifications={view.clarifications}
          version={`Plan revision ${ev.plan_revision}${draftRevision !== undefined ? ` · Bản nháp ${draftRevision}` : ""}`}
        />
        {/* Lời diễn giải: luôn hiện ở mọi tab; kiểu khối Tóm tắt Gate 1 (PlanSummary). */}
        <section
          aria-labelledby="gate2-summary"
          className={cn(
            "flex gap-3 rounded-xl border border-report-line bg-report-summary bg-linear-to-r from-report-sub via-report-summary to-report-chip px-5 py-4 @min-[1200px]:min-h-0 @min-[1200px]:flex-1",
            // Ô lời trong khung chung (nền / viền theo token report, bo 8px, chữ 16px); lỗi vẫn giữ viền đỏ của Textarea.
            "[&_textarea]:rounded-lg! [&_textarea]:bg-report-sub! [&_textarea]:px-3! [&_textarea]:py-2.5! [&_textarea]:text-justify [&_textarea]:text-base! [&_textarea]:leading-7! [&_textarea]:text-report-title!",
            "[&_textarea:not([aria-invalid])]:border-report-line! [&_textarea:not([aria-invalid]):focus]:border-report-title! [&_textarea:not([aria-invalid]):focus]:ring-report-title/10!",
            // Ô lời cao theo chữ, tối đa ~6 dòng rồi cuộn; ≥1200px: giãn hết chiều cao khối (khối giãn tới tab dọc), dư thì cuộn trong ô.
            "[&_textarea]:field-sizing-content [&_textarea]:max-h-[190px] [&_textarea]:min-h-16 @min-[1200px]:[&_textarea]:field-sizing-fixed @min-[1200px]:[&_textarea]:max-h-none",
          )}
        >
          <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
            <div className="flex min-w-0 items-center gap-2">
              <BookOpenText className="size-5 shrink-0 text-report-title" aria-hidden />
              <h2 id="gate2-summary" className="shrink-0 text-base leading-7 font-semibold text-report-title">
                Lời diễn giải
              </h2>
              <span className="min-w-0 truncate text-xs text-report-muted">{SUMMARY_LABEL[mode]}</span>
              {!unavailable && (
                <span
                  className={cn(
                    BOXED_TAG,
                    "ml-auto shrink-0 tabular-nums",
                    summaryError !== null ? "border-transparent bg-warning text-white" : "border-report-line bg-report-chip text-report-label",
                  )}
                >
                  {summary.length} / {EDITED_SUMMARY_MAX}
                </span>
              )}
            </div>
            {unavailable && (
              <Banner tone="warning" title="Báo cáo chỉ số / xếp hạng / lọc / xu hướng chưa có lời tự động nên không duyệt được.">
                <p className="text-xs text-fg-subtle">{unavailableHint(regenerable, failedCheck)}</p>
              </Banner>
            )}
            {mode === "required" &&
              (ev.checks.number === "fail" ? (
                <Banner tone="warning" title="Số trong lời diễn giải do AI viết không khớp kết quả, nên đã bị bỏ. Hãy tự viết lời." />
              ) : (
                // summary_text = null khi backend chưa nối bước viết lời (Number check "skipped").
                <Banner tone="info" title="Bản nháp chưa có lời diễn giải tự động. Hãy viết lời dựa trên bảng kết quả trước khi gửi Manager." />
              ))}
            {locked && (
              <Banner
                tone="info"
                title={insights ? "Bản nháp có nhận định kinh doanh nên lời diễn giải không sửa tay được." : "Lời diễn giải do hệ thống viết tự động từ bảng số nên không sửa được."}
              >
                {!insights && (
                  <p className="text-xs text-fg-subtle">
                    Với báo cáo chỉ số / xếp hạng / lọc / xu hướng, backend chỉ nhận đúng bản lời này. Muốn đổi nội dung thì Yêu cầu sửa hoặc Từ chối.
                  </p>
                )}
              </Banner>
            )}
            {!unavailable && (
              <>
                <label htmlFor="edited-summary" className="sr-only">
                  Lời diễn giải
                </label>
                <Textarea
                  id="edited-summary"
                  value={summary}
                  onChange={editSummary}
                  max={EDITED_SUMMARY_MAX}
                  hideCounter
                  fill
                  rows={locked ? Math.min(10, Math.max(3, summary.split("\n").length + 1)) : 5}
                  disabled={locked}
                  invalid={summaryError !== null || (mode === "required" && !summary.trim())}
                />
                {summaryError && (
                  <div role="alert" className="space-y-0.5 text-xs">
                    <p className="font-medium text-danger">✕ Lời đã sửa chưa được chấp nhận: {summaryError}</p>
                    <p className="text-fg-subtle">Bản nháp giữ nguyên. Sửa lại cho khớp bảng kết quả{dirty ? " (hoặc bấm “Bản gốc”)" : ""} rồi Duyệt lại.</p>
                  </div>
                )}
                {/* Chỉ còn nút "Bản gốc" (căn phải) khi lời đã sửa; không sửa thì không có hàng này. */}
                {typeable && dirty && (
                  <div className="flex shrink-0 justify-end text-xs">
                    <button type="button" onClick={() => editSummary(original ?? "")} className="inline-flex items-center gap-1 text-fg-subtle hover:text-fg">
                      <RotateCcw className="size-3.5" aria-hidden />
                      Bản gốc
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        </section>
        {stale && (
          <StaleBanner
            onReload={async () => {
              await reload();
              setStale(false);
            }}
          />
        )}
        {cannotRegenerate && (
          <Banner
            tone="warning"
            // Báo cáo INT-02 không sửa lời được → không hiện message 409 gốc, dùng câu riêng theo mode (issue #77).
            title={fixedSummary ? "Báo cáo này không trình bày lại được." : cannotRegenerate}
            action={
              <Button size="sm" onClick={() => setCannotRegenerate(null)}>
                Đã hiểu
              </Button>
            }
          >
            <p className="text-xs text-fg-subtle">{cannotRegenerateHint(mode)}</p>
          </Banner>
        )}
      </div>
      {/* Tab dọc dưới vạch mảnh, ≥1200px ghim đáy cột trái (khối trên flex-1). Hẹp: sau khối nhận định (order-3). */}
      <div className="order-3 mt-3 px-(--gate-x) @min-[1200px]:mt-0 @min-[1200px]:shrink-0 @min-[1200px]:border-t @min-[1200px]:border-ink-line @min-[1200px]:px-0 @min-[1200px]:pt-4">
        <VerticalPartTabs ticketId={id} part={part} parts={insights ? GATE2_TABS : GATE2_TABS_WITHOUT_INSIGHTS} label="Phần hiển thị của Gate 2" />
      </div>
      </aside>

      {/* Cột phải (rộng): --gate-x = 0 vì cột đã có lề của lưới; hẹp: `contents`, các khối giữ lề --gate-x như cũ. */}
      <div className="contents @min-[1200px]:flex @min-[1200px]:min-h-0 @min-[1200px]:flex-col @min-[1200px]:gap-4 @min-[1200px]:pt-5 @min-[1200px]:[--gate-x:0px]">
      {insights && evidence && (
        <div className="order-2 px-(--gate-x) @min-[1200px]:flex @min-[1200px]:min-h-0 @min-[1200px]:max-h-[55%] @min-[1200px]:flex-none @min-[1200px]:flex-col">
          <BusinessInsightReview
            draft={draft}
            ticketId={id}
            busy={stale || pending !== null}
            onFormChange={setInsightFormOpen}
            onReload={async () => {
              await reload();
              setStale(false);
            }}
            charts={dash.charts}
            onFocus={setInsightFocus}
            onSubmit={(review: InsightReview, feedback, handlers) =>
              send({ action: "revise", insight_review: review, ...(feedback ? { feedback } : {}) }, handlers)
            }
          />
        </div>
      )}

      {/* Vùng nội dung theo tab (bước tour "part-content"). Rộng: nửa dưới cột phải (flex-1 cạnh khối nhận định → 50 / 50), tự cuộn bên trong. */}
      {/* Tab Báo cáo: bảng kết quả trên, bảng thô dưới, cao vừa nội dung, cả vùng cuộn chung (không chia đôi để trống). */}
      <div data-tour="part-content" className={cn("order-4 flex flex-1 flex-col @min-[900px]:min-h-0", report && "@min-[900px]:gap-4")}>
        {(dashboard || evidence) && <DraftDashboard dashboard={dash} rows={ev.rows} aiSuggested={aiSuggested} focus={evidence ? insightFocus : undefined} quick={dashboard} />}
        {/* Bảng thô: chỉ tab Kết quả truy vấn (dưới bảng kết quả). */}
        <EvidenceView ticketId={id} evidence={ev} hidden={!report} compact={report} className={report ? "order-last" : undefined} onPick={setRawPicked} />
        {/* Chỉ ẩn → giữ bảng đang thu gọn. */}
        <GateColumns
          hidden={dashboard || evidence}
          layoutKey="gate2_layout_v2"
          roomy
          // Tab Báo cáo: khối kết quả ~55% chiều cao, bảng giãn kín ô (bỏ self-start / auto-rows-max của BELOW_COLUMN), cột tự cuộn khi dài.
          className={
            !report
              ? undefined
              : rawPicked !== null
                ? // Bảng thô đang mở nguồn gốc → ROAS đã thu: khối chỉ cao bằng thanh tiêu đề, phần còn lại cho bảng thô.
                  "@min-[900px]:min-h-0! @min-[900px]:flex-none! @min-[900px]:pb-0! @min-[900px]:[&>div]:pb-0"
                : "@min-[900px]:min-h-0 @min-[900px]:flex-[55_1_0%]! @min-[900px]:pb-0! @min-[900px]:[&>div]:pb-0 @min-[900px]:[&>div]:auto-rows-fr @min-[900px]:[&>div>*]:self-stretch! @min-[900px]:[&>div>div>*]:self-stretch!"
          }
          only={report ? "right" : undefined}
          // Tab Báo cáo: chỉ cột kết quả; 2 bảng (ROAS + so sánh kỳ) đủ rộng thì cạnh nhau.
          stacked={report && (periods.length === 1 && comparison ? "pair" : true)}
          columnsLabel="Đổi độ rộng cột dữ liệu nguồn và cột kết quả"
          leftDefault={LEFT_DEFAULT}
          left={() => (
            <div className="contents">
              <GateBox
                title="Dữ liệu thô"
                icon={DatabaseZap}
                look="report"
                view={part}
                bodyClassName="divide-y divide-border"
              >
                {ev.domain_results.map((d) => (
                  <RawResult key={d.query_id} r={d} title={rawTitle(d, ev.domain_results)} />
                ))}
              </GateBox>
              <ExecutedPlan ticketId={id} revision={ev.plan_revision} />
            </div>
          )}
          rightDefault={RIGHT_DEFAULT}
          // Nhiều kỳ: mỗi kỳ 1 bảng, cột cuộn.
          fitRight={periods.length <= 1}
          right={(divider) => (
            <div className="contents">
              {periods.length === 0 && (
                <GateBox title="Kết quả" icon={Table2} look="report" clearFab bodyClassName={cn("p-4", TABLE_TEXT)}>
                  {deterministic ? (
                    <MetricResult metricTable={ev.metric_table} trendTable={ev.trend_table} operation={metricOp} />
                  ) : (
                    <ResultSection rows={ev.rows} comparisons={ev.comparisons} emptyTitle={empty.title} emptyHint={empty.hint} />
                  )}
                </GateBox>
              )}
              {/* Kỳ mới nhất đứng đầu và kèm bảng so sánh kỳ. */}
              {periods.map(([period, rows], i) => {
                const threshold = ev.thresholds?.[period];
                return (
                  <Fragment key={period}>
                    <GateBox
                      title={`ROAS theo campaign ${periodTitle(period)}`}
                      icon={Table2}
                      look="report"
                      index={i === 0 ? 0 : i + 1}
                      clearFab
                      fold={report ? rawPicked !== null : undefined}
                      right={
                        <span className={cn(BOXED_BADGE, "border-report-line bg-report-chip text-report-label")}>
                          <Lock className="size-3" aria-hidden />
                          Đã khóa
                        </span>
                      }
                      action={threshold && <FlagPill on={onlyFlagged} onToggle={() => setOnlyFlagged((v) => !v)} />}
                      bodyClassName={TABLE_TEXT}
                    >
                      <RoasTable rows={rows} threshold={threshold} onlyFlagged={onlyFlagged && !!threshold} embedded />
                      {threshold && <ThresholdSentence t={threshold} className="space-y-1 border-t border-report-divider bg-report-sub px-4 py-2.5 text-xs text-report-muted" />}
                    </GateBox>
                    {i === 0 && comparison && (
                      <>
                        {periods.length === 1 && !report && divider(0, "Đổi chiều cao bảng ROAS và bảng so sánh kỳ")}
                        <GateBox
                          title="So sánh kỳ"
                          icon={ArrowLeftRight}
                          look="report"
                          index={1}
                          clearFab
                          aside={<span className="truncate text-xs text-fg-subtle">{comparisonTitle(comparison)}</span>}
                          bodyClassName={cn(TABLE_TEXT, report && "@min-[1100px]:[&_table]:min-w-0")}
                        >
                          <ComparisonTable items={ev.comparisons!} rows={ev.rows} embedded />
                        </GateBox>
                      </>
                    )}
                  </Fragment>
                );
              })}
            </div>
          )}
        />
      </div>
      </div>
      </div>

      <GateActionBar
        approveLabel="Duyệt & gửi"
        approvingLabel="Đang gửi…"
        approveHint={notice ?? undefined}
        canApprove={canApprove}
        disabled={stale}
        pending={pending}
        checks={
          <>
            <Check label="Grain check" v={ev.checks.grain} />
            <Check label="Number check" v={ev.checks.number} />
          </>
        }
        notice={notice}
        onApprove={() =>
          send({
            action: "approve",
            ...(mode === "required" || dirty ? { edited_summary: summary.trim() } : {}),
          })
        }
        onRevise={() => {
          setRefusal(null);
          setDialog("revise");
        }}
        onReject={() => {
          setRefusal(null);
          setDialog("reject");
        }}
      />
      {/* Portal: dialog là `fixed`, không để vùng @container giới hạn. */}
      {createPortal(
        <>
          <DecisionDialog
            kind="revise"
            gate={2}
            open={dialog === "revise"}
            nextRevision={draftRevision !== undefined ? draftRevision + 1 : undefined}
            pending={pending === "revise"}
            refusal={refusal}
            notice={
              (!regenerable || dirty) && (
                <div className="space-y-2">
                  {!regenerable && (
                    <Banner tone="warning" title="Bản nháp này có thể không trình bày lại tự động được.">
                      <p className="text-xs">
                        {failedCheck} không đạt nên hệ thống có thể từ chối yêu cầu sửa. {cannotRegenerateHint(mode)}
                      </p>
                    </Banner>
                  )}
                  {dirty && <Banner tone="info" title="Lời diễn giải bạn đang sửa sẽ bị thay bằng bản trình bày lại." />}
                </div>
              )
            }
            onClose={() => setDialog(null)}
            onSubmit={(fb) => send({ action: "revise", feedback: fb })}
          />
          <DecisionDialog
            kind="reject"
            open={dialog === "reject"}
            pending={pending === "reject"}
            refusal={refusal}
            onClose={() => setDialog(null)}
            onSubmit={(fb) => send({ action: "reject", feedback: fb })}
          />
        </>,
        document.body,
      )}
    </GateFrame>
  );
}

/**
 * Đầu cột trái (mockup kết quả Manager): trạng thái · ưu tiên · giờ tạo | câu hỏi lớn (xuống dòng) | "Đã làm rõ" | phiên bản · người tạo.
 */
function ReportHeader({ ticket, version, clarifications }: { ticket: Ticket; version: string; clarifications?: string[] }) {
  const badge = ticketBadge(ticket.status, "analyst");
  const clarified = clarifications?.filter((c) => c.trim()).join(" · ");
  const dot = (
    <span className="text-ink-muted/60" aria-hidden>
      •
    </span>
  );
  return (
    <header className="space-y-2.5 border-b border-ink-line pb-4">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-muted">
        {badge.label && <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 font-semibold", TONE_CLASS[badge.tone])}>{badge.label}</span>}
        {ticket.priority === "high" && (
          <span className="inline-flex items-center gap-1 rounded-full bg-[#FFEFF1] px-2.5 py-0.5 font-semibold text-[#E11D48] dark:bg-[#F87171]/15 dark:text-[#FCA5A5]">
            <ChevronsUp className="size-3.5" aria-hidden />
            Ưu tiên Cao
          </span>
        )}
        <span className="tabular-nums">
          <span className="sr-only">Tạo lúc </span>
          {formatDateTimeFull(ticket.created_at)}
        </span>
      </p>
      <h1 className="text-[28px] leading-9 font-bold tracking-tight break-words text-accent-strong">{ticket.question}</h1>
      {clarified && (
        <p className="text-xs leading-5 text-ink-muted">
          <span className="font-medium">Đã làm rõ:</span> {clarified}
        </p>
      )}
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted">
        <span className="whitespace-nowrap">{version}</span>
        {dot}
        <span>
          Tạo bởi <b className="font-semibold text-accent-strong">{ticket.created_by}</b>
        </span>
      </p>
    </header>
  );
}

const CHECK_TEXT: Record<CheckResult | "skipped", string> = { pass: "đạt", fail: "không đạt", skipped: "chưa chạy" };

/** Kiểm tra tự động ở góc trái thanh đáy: đạt = xanh, không đạt = nền đỏ + chữ, chưa chạy = xám. */
function Check({ label, v }: { label: string; v: CheckResult | "skipped" }) {
  const Icon = v === "pass" ? CheckCircle2 : v === "fail" ? XCircle : MinusCircle;
  return (
    <span
      className={cn(
        GATE_PILL,
        v === "pass" && "border-success/20 bg-success-soft text-success",
        v === "fail" && "border-danger bg-danger font-semibold text-white",
        v === "skipped" && "border-border bg-canvas text-fg-subtle",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
      <span className={cn(v === "pass" && "sr-only")}>{CHECK_TEXT[v]}</span>
    </span>
  );
}

/** 1 mục dữ liệu thô, mặc định đóng: mũi tên + tên đậm · `right` là trạng thái lỗi. Tiêu đề dính đỉnh khi cuộn. */
function Disclosure({ title, right, children }: { title: string; right?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  // Vừa mở → cuộn mục này lên đầu mảng để thấy được nhiều nội dung nhất (không cuộn cả trang).
  useEffect(() => {
    const el = ref.current;
    const body = el?.parentElement;
    if (open && el && body) body.scrollTop += el.getBoundingClientRect().top - body.getBoundingClientRect().top;
  }, [open]);
  return (
    <div ref={ref}>
      <h3 className="sticky top-0 z-10 bg-surface">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
          className="flex h-7 w-full items-center gap-2.5 px-4 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-600"
        >
          <ChevronRight className={cn("size-4 shrink-0 text-fg-subtle transition-transform motion-reduce:transition-none", open && "rotate-90")} aria-hidden />
          <span className="truncate text-[13px] leading-5 font-semibold text-fg">{title}</span>
          {right && <span className="ml-auto flex shrink-0">{right}</span>}
        </button>
      </h3>
      <div id={id} hidden={!open} className="border-t border-border">
        {open && children}
      </div>
    </div>
  );
}

/** Domain có nhiều bảng thô → thêm kỳ sau tên; không rõ kỳ hoặc trùng kỳ → thêm mã truy vấn. */
function rawTitle(r: DomainResult, all: DomainResult[]): string {
  const name = `Bảng thô ${domainLabel(r.domain)}`;
  const same = all.filter((x) => x.domain === r.domain);
  if (same.length < 2) return name;
  const period = (x: DomainResult) => {
    const col = x.columns.indexOf("period");
    const values = new Set(col < 0 ? [] : x.rows.map((row) => String(row[col])));
    return values.size === 1 ? [...values][0] : null;
  };
  const own = period(r);
  return `${name} · ${own && same.filter((x) => period(x) === own).length === 1 ? own : r.query_id}`;
}

const SourceError = () => <span className={cn(BOX_PILL, "bg-danger-soft text-danger")}>Lỗi nguồn</span>;

function RawResult({ r, title }: { r: DomainResult; title: string }) {
  return (
    <Disclosure title={title} right={r.status === "source_error" && <SourceError />}>
      <RawTable r={r} />
    </Disclosure>
  );
}

/** `large` ("Đối chiếu"): chữ lớn hơn, cột số thẳng hàng với tiêu đề cột. */
function RawTable({ r, large }: { r: DomainResult; large?: boolean }) {
  const pad = large ? "px-3 first:pl-4 last:pr-4" : "px-3";
  const numeric = r.columns.map((_, j) => r.rows.some((row) => cellNumber(row[j]) !== null));
  return (
    <div className="scrollbar-subtle overflow-x-auto">
      <table className={cn("w-full whitespace-nowrap", large ? "text-[13px] leading-5" : "text-xs")}>
        <thead className="bg-canvas text-fg-subtle">
          <tr>
            {r.columns.map((c, j) => (
              <th key={c} scope="col" className={cn(pad, "py-1.5 font-mono font-medium", large && "text-xs", large && numeric[j] ? "text-right" : "text-left")}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.rows.map((row, i) => (
            <tr key={i} className="border-t border-divider">
              {row.map((v, j) => (
                <td key={j} className={cn(pad, "py-1.5 tabular-nums", large && numeric[j] ? "text-right font-mono" : cellNumber(v) !== null && "text-right")}>
                  {formatCell(v)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const SUMMARY_LABEL: Record<SummaryMode, string> = {
  editable: "(sửa được)",
  required: "(bắt buộc)",
  locked: "(tự động, khóa)",
  unavailable: "(chưa có)",
};

/**
 * Hướng dẫn khi draft không trình bày lại được (409), chỉ gợi ý việc UI + backend cho làm (issue #77):
 * INT-02 có lời → Duyệt bản hiện tại hoặc Từ chối; INT-02 chưa có lời → chỉ còn Từ chối; còn lại → tự sửa lời.
 */
function cannotRegenerateHint(mode: SummaryMode): string {
  if (mode === "locked")
    return "Bản nháp hiện tại giữ nguyên. Lời diễn giải do hệ thống viết từ bảng số và đã khớp số liệu nên không cần sửa: bấm Duyệt để gửi Manager, hoặc Từ chối.";
  if (mode === "unavailable")
    return "Bản nháp hiện tại giữ nguyên nhưng chưa có lời diễn giải và không nhập tay được, nên chỉ còn Từ chối.";
  return "Bản nháp hiện tại giữ nguyên. Hãy tự sửa lời diễn giải rồi Duyệt, hoặc Từ chối.";
}

/** INT-02 chưa có lời: backend từ chối mọi lời nhập tay → Yêu cầu sửa nếu còn trình bày lại được, không thì Từ chối (issue #77). */
function unavailableHint(regenerable: boolean, failedCheck: string): string {
  const why = "Lời của loại báo cáo này chỉ do hệ thống viết từ bảng số, không nhập tay được.";
  return regenerable
    ? `${why} Bấm Yêu cầu sửa để hệ thống trình bày lại, hoặc Từ chối.`
    : `${why} ${failedCheck} không đạt nên bản nháp cũng không trình bày lại được: chỉ còn Từ chối.`;
}

/**
 * 422 khi approve do lời diễn giải: `invalid_request` (thiếu lời / số không khớp evidence — PR #48, #50)
 * hoặc `validation` (Pydantic, vd quá 8000 ký tự). Ticket, draft, revision không đổi → sửa lời rồi gửi lại.
 */
function summaryRejected(e: ApiRequestError): boolean {
  return e.status === 422 && (e.body.code === "invalid_request" || e.isValidation);
}

/** Thu gọn sẵn, chỉ tải plan khi mở. */
function ExecutedPlan({ ticketId, revision }: { ticketId: string; revision: number }) {
  const [opened, setOpened] = useState(false);
  const q = usePlan(ticketId, opened);
  return (
    <GateBox
      title="Plan đã chạy"
      icon={ClipboardList}
      look="report"
      index={1}
      defaultOpen={false}
      onOpen={() => setOpened(true)}
      aside={<span className="truncate text-xs text-fg-subtle">Revision {revision} · Đã duyệt ở Gate 1</span>}
      bodyClassName=""
    >
      {q.data ? (
        <div className="space-y-2 bg-canvas p-3">
          <PlanOverview plan={q.data} />
          <div>
            <h3 className="px-1 pt-1 pb-2 text-[13px] leading-5 font-semibold text-fg">Truy vấn ({q.data.queries.length})</h3>
            <QueryBlocks queries={q.data.queries} render={(x) => <QueryRow key={x.query_id} query={x} readonly />} />
          </div>
        </div>
      ) : q.isError ? (
        <p className="px-4 py-3 text-fg-muted">Không tải được plan.</p>
      ) : (
        <div className="px-4 py-3">
          <Skeleton className="h-60 w-full" />
        </div>
      )}
    </GateBox>
  );
}
