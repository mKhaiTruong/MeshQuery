"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, MinusCircle, RotateCcw, XCircle } from "lucide-react";
import type { ApiError, CheckResult, DomainResult, ReportDecision, TicketView } from "@/lib/contract";
import { EDITED_SUMMARY_MAX } from "@/lib/contract";
import { usePlan } from "@/hooks/tickets";
import { useReloadTicket, useReportDecision } from "@/hooks/mutations";
import { useDemoUser } from "@/hooks/useDemoUser";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api-error";
import { markForbidden } from "@/lib/forbidden";
import { toast } from "@/lib/toast";
import { canApproveReport, canRegenerateReport, reportSummaryMode, type SummaryMode } from "@/lib/ticket-selectors";
import { cellNumber, formatCell } from "@/lib/format";
import { domainLabel } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { Banner, Button, Collapsible, SectionTitle, Skeleton, Textarea } from "@/components/ui";
import { ResultSection } from "@/components/report/ResultSection";
import { MetricResult } from "@/components/report/MetricResult";
import { isDeterministicReport, metricOperation } from "@/lib/metric";
import { emptyResultCopy } from "@/lib/evidence";
import { DecisionDialog, ForbiddenPanel, GateActionBar, GateHeader, StaleBanner, dialogError, type Pending } from "./GateCommon";
import { PlanDetails, QueryCard } from "./PlanParts";

/** A2 — Gate 2 (W 3.1–3.4). */
export function ReportApprovalScreen({ view }: { view: TicketView }) {
  const draft = view.draft_report;
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  // GET /tickets/{id} không trả 403 mà chỉ ẩn draft_report → gọi /plan để lấy 403 + denied_domains.
  const planQ = usePlan(id, !draft);
  const forbidden = planQ.error instanceof ApiRequestError && planQ.error.isForbiddenDomain ? planQ.error.body : null;

  useEffect(() => {
    if (forbidden && user) markForbidden(user.id, id);
  }, [forbidden, user, id]);

  if (!draft)
    return (
      <div className="mx-auto w-full max-w-5xl space-y-5 px-6 py-6">
        <GateHeader gate={2} ticket={view.ticket} />
        {forbidden ? <ForbiddenPanel error={forbidden} /> : <Skeleton className="h-24 w-full" />}
      </div>
    );
  return <ReportBody view={view} />;
}

function ReportBody({ view }: { view: TicketView }) {
  const draft = view.draft_report!;
  const ev = draft.evidence;
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  const decide = useReportDecision(id);
  const reload = useReloadTicket(id);
  const original = draft.summary_text;
  const [summary, setSummary] = useState(original ?? "");
  const [dialog, setDialog] = useState<"revise" | "reject" | null>(null);
  const [stale, setStale] = useState(false);
  const [forbidden, setForbidden] = useState<ApiError | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  // 422 của lần revise trước (feedback mơ hồ / Planner không hiểu) → hiện trong dialog.
  const [refusal, setRefusal] = useState<ApiError | null>(null);
  // 409 khi revise mà draft không tạo lại được (khác 409 lệch revision → StaleBanner).
  const [cannotRegenerate, setCannotRegenerate] = useState<string | null>(null);
  // 422 khi approve (PR #48 / #50): edited_summary sai số so với evidence (`invalid_request`) hoặc sai schema
  // (`validation`). Hiện ngay dưới ô lời diễn giải, giữ chữ Analyst đã sửa; gõ tiếp thì xóa lỗi.
  const [summaryError, setSummaryError] = useState<string | null>(null);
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
  const approveNote = dirty
    ? "Lời diễn giải đã sửa — sẽ gửi kèm edited_summary"
    : unavailable
      ? "Không Approve được: báo cáo chưa có lời tự động"
      : null;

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

  const send = (body: Omit<ReportDecision, "revision" | "report_revision">) => {
    // revision = plan đã sinh draft; report_revision = draft đang xem → không duyệt nhầm draft cũ (lệch → 409).
    const full: ReportDecision = {
      ...body,
      revision: ev.plan_revision,
      ...(draftRevision !== undefined ? { report_revision: draftRevision } : {}),
    };
    setPending(body.action);
    decide.mutate(full, {
      onSettled: () => setPending(null),
      onSuccess: () => {
        // Toast revise nằm ở useReportDecision (màn này remount ngay sau revise).
        setDialog(null);
        setRefusal(null);
        if (body.action === "reject") toast("Đã từ chối ticket — Manager sẽ thấy lý do", "info");
      },
      onError: (e) => {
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
        if (body.action === "approve" && summaryRejected(e)) return setSummaryError(e.message);
        toast(e.message, "danger");
      },
    });
  };

  if (forbidden)
    return (
      <div className="mx-auto w-full max-w-5xl space-y-5 px-6 py-6">
        <GateHeader gate={2} ticket={view.ticket} />
        <ForbiddenPanel error={forbidden} />
      </div>
    );

  return (
    <div className="flex min-h-full flex-col">
      <div className="mx-auto w-full max-w-5xl flex-1 space-y-5 px-6 py-6">
        <GateHeader
          gate={2}
          ticket={view.ticket}
          revision={ev.plan_revision}
          draftRevision={draftRevision}
          extra={
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-fg-subtle">Kiểm tra:</span>
              <Check label="Grain check" v={ev.checks.grain} />
              <Check label="Number check" v={ev.checks.number} />
            </div>
          }
        />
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

        <div>
          {unavailable && (
            <div className="mb-2">
              <Banner tone="warning" title="Báo cáo chỉ số / xếp hạng / lọc / xu hướng chưa có lời tự động nên không duyệt được.">
                <p className="text-xs text-fg-subtle">{unavailableHint(regenerable, failedCheck)}</p>
              </Banner>
            </div>
          )}
          {mode === "required" && (
            <div className="mb-2">
              {ev.checks.number === "fail" ? (
                <Banner tone="warning" title="Số trong lời diễn giải do AI viết không khớp kết quả, nên đã bị bỏ. Hãy tự viết lời." />
              ) : (
                // summary_text = null khi backend chưa nối bước viết lời (Number check "skipped").
                <Banner tone="info" title="Bản nháp chưa có lời diễn giải tự động. Hãy viết lời dựa trên bảng số bên dưới trước khi gửi Manager." />
              )}
            </div>
          )}
          {locked && (
            <div className="mb-2">
              <Banner
                tone="info"
                title="Lời diễn giải do hệ thống viết tự động từ bảng số nên không sửa được."
              >
                <p className="text-xs text-fg-subtle">
                  Với báo cáo chỉ số / xếp hạng / lọc / xu hướng, backend chỉ nhận đúng bản lời này. Muốn đổi nội dung thì Revise hoặc Reject.
                </p>
              </Banner>
            </div>
          )}
          <SectionTitle
            right={
              dirty && (
                <button type="button" onClick={() => editSummary(original ?? "")} className="inline-flex items-center gap-1 text-xs text-fg-subtle hover:text-fg">
                  <RotateCcw className="size-3.5" aria-hidden />
                  Bản gốc
                </button>
              )
            }
          >
            Lời diễn giải {SUMMARY_LABEL[mode]}
          </SectionTitle>
          {!unavailable && (
            <Textarea
              id="edited-summary"
              value={summary}
              onChange={editSummary}
              max={EDITED_SUMMARY_MAX}
              rows={locked ? Math.min(10, Math.max(3, summary.split("\n").length + 1)) : 5}
              disabled={locked}
              invalid={summaryError !== null || (mode === "required" && !summary.trim())}
            />
          )}
          {summaryError && (
            <div role="alert" className="mt-1 space-y-0.5 text-xs">
              <p className="font-medium text-danger">✕ Lời đã sửa chưa được chấp nhận: {summaryError}</p>
              <p className="text-fg-subtle">Bản nháp giữ nguyên. Sửa lại cho khớp bảng số bên dưới{dirty ? " (hoặc bấm “Bản gốc”)" : ""} rồi Approve lại.</p>
            </div>
          )}
          {typeable && <p className="mt-1 text-xs text-warning">⚠ Chỉ sửa lời. Số liệu bên dưới bị khóa và không đổi được.</p>}
        </div>

        {deterministic ? (
          <MetricResult metricTable={ev.metric_table} trendTable={ev.trend_table} operation={metricOp} />
        ) : (
          <ResultSection
            rows={ev.rows}
            thresholds={ev.thresholds}
            comparisons={ev.comparisons}
            emptyTitle={empty.title}
            emptyHint={empty.hint}
          />
        )}

        <div className="space-y-3 border-t border-divider pt-4">
          {ev.domain_results.map((d) => (
            <RawResult key={d.query_id} r={d} />
          ))}
          <ExecutedPlan ticketId={id} />
        </div>
      </div>

      <GateActionBar
        approveLabel="Approve & gửi"
        canApprove={canApproveReport(view, summary) && !stale}
        disabled={stale}
        pending={pending}
        counter={approveNote}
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
                    {failedCheck} không đạt nên hệ thống có thể từ chối Revise. {cannotRegenerateHint(mode)}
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
    </div>
  );
}

function Check({ label, v }: { label: string; v: CheckResult | "skipped" }) {
  const Icon = v === "pass" ? CheckCircle2 : v === "fail" ? XCircle : MinusCircle;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium",
        v === "pass" && "bg-success-soft text-success",
        v === "fail" && "bg-danger-soft text-danger",
        v === "skipped" && "bg-divider text-fg-muted",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
    </span>
  );
}

function RawResult({ r }: { r: DomainResult }) {
  return (
    <Collapsible title={`Bảng thô ${domainLabel(r.domain)} (${r.query_id} · ${r.rows.length} dòng · ${r.elapsed_ms} ms)`}>
      <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
        <table className="w-full text-xs">
          <thead className="bg-canvas text-fg-subtle">
            <tr>
              {r.columns.map((c) => (
                <th key={c} scope="col" className="px-3 py-1.5 text-left font-mono font-medium">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.rows.map((row, i) => (
              <tr key={i} className="border-t border-divider">
                {row.map((v, j) => (
                  <td key={j} className={cn("px-3 py-1.5 tabular-nums", cellNumber(v) !== null && "text-right")}>
                    {formatCell(v)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Collapsible>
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
 * INT-02 có lời → Approve bản hiện tại hoặc Reject; INT-02 chưa có lời → chỉ còn Reject; còn lại → tự sửa lời.
 */
function cannotRegenerateHint(mode: SummaryMode): string {
  if (mode === "locked")
    return "Bản nháp hiện tại giữ nguyên. Lời diễn giải do hệ thống viết từ bảng số và đã khớp số liệu nên không cần sửa: bấm Approve để gửi Manager, hoặc Reject.";
  if (mode === "unavailable")
    return "Bản nháp hiện tại giữ nguyên nhưng chưa có lời diễn giải và không nhập tay được, nên chỉ còn Reject.";
  return "Bản nháp hiện tại giữ nguyên. Hãy tự sửa lời diễn giải rồi Approve, hoặc Reject.";
}

/** INT-02 chưa có lời: backend từ chối mọi lời nhập tay → Revise nếu còn trình bày lại được, không thì Reject (issue #77). */
function unavailableHint(regenerable: boolean, failedCheck: string): string {
  const why = "Lời của loại báo cáo này chỉ do hệ thống viết từ bảng số, không nhập tay được.";
  return regenerable
    ? `${why} Bấm Revise để hệ thống trình bày lại, hoặc Reject.`
    : `${why} ${failedCheck} không đạt nên bản nháp cũng không trình bày lại được: chỉ còn Reject.`;
}

/**
 * 422 khi approve do lời diễn giải: `invalid_request` (thiếu lời / số không khớp evidence — PR #48, #50)
 * hoặc `validation` (Pydantic, vd quá 8000 ký tự). Ticket, draft, revision không đổi → sửa lời rồi gửi lại.
 */
function summaryRejected(e: ApiRequestError): boolean {
  return e.status === 422 && (e.body.code === "invalid_request" || e.isValidation);
}

function ExecutedPlan({ ticketId }: { ticketId: string }) {
  const [open, setOpen] = useState(false);
  const q = usePlan(ticketId, open);
  return (
    <Collapsible title="Plan đã chạy" onOpen={() => setOpen(true)}>
      {q.isLoading ? (
        <Skeleton className="h-24 w-full" />
      ) : q.data ? (
        <div className="space-y-3 rounded-[var(--radius-md)] border border-border p-4">
          <PlanDetails plan={q.data} />
          {q.data.queries.map((x) => (
            <QueryCard key={x.query_id} query={x} defaultOpen={false} readonly />
          ))}
        </div>
      ) : (
        <p className="text-sm text-fg-muted">Không tải được plan.</p>
      )}
    </Collapsible>
  );
}
