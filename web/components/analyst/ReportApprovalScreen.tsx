"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, MinusCircle, RotateCcw, XCircle } from "lucide-react";
import type { ApiError, CheckResult, DomainResult, ReportDecision, TicketView } from "@/lib/contract";
import { usePlan } from "@/hooks/tickets";
import { useReloadTicket, useReportDecision } from "@/hooks/mutations";
import { useDemoUser } from "@/hooks/useDemoUser";
import { ApiRequestError, notImplementedMessage } from "@/lib/api-error";
import { markForbidden } from "@/lib/forbidden";
import { toast } from "@/lib/toast";
import { canApproveReport } from "@/lib/ticket-selectors";
import { cellNumber, formatCell } from "@/lib/format";
import { domainLabel } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { Banner, Button, Collapsible, SectionTitle, Skeleton, Textarea } from "@/components/ui";
import { ResultSection } from "@/components/report/ResultSection";
import { DecisionDialog, ForbiddenPanel, GateActionBar, GateHeader, StaleBanner, type Pending } from "./GateCommon";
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
  const dirty = original !== null && summary.trim() !== original.trim();

  // Cảnh báo khi rời trang với lời đã sửa (D7)
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const send = (body: ReportDecision) => {
    setPending(body.action);
    decide.mutate(body, {
      onSettled: () => setPending(null),
      onSuccess: () => {
        setDialog(null);
        if (body.action === "revise") toast("Đã gửi góp ý — ticket quay lại Gate 1", "success");
        if (body.action === "reject") toast("Đã từ chối ticket — Manager sẽ thấy lý do", "info");
      },
      onError: (e) => {
        setDialog(null);
        if (!(e instanceof ApiRequestError)) return toast("Đã có lỗi hệ thống", "danger");
        if (e.isForbiddenDomain) {
          if (user) markForbidden(user.id, id);
          return setForbidden(e.body);
        }
        if (e.status === 409) return setStale(true);
        if (e.status === 501) return toast(notImplementedMessage(e), "info");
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

        <div>
          {original === null && (
            <div className="mb-2">
              {ev.checks.number === "fail" ? (
                <Banner tone="warning" title="Số trong lời diễn giải do AI viết không khớp kết quả, nên đã bị bỏ. Hãy tự viết lời." />
              ) : (
                // summary_text = null khi backend chưa nối bước viết lời (Number check "skipped").
                <Banner tone="info" title="Bản nháp chưa có lời diễn giải tự động. Hãy viết lời dựa trên bảng số bên dưới trước khi gửi Manager." />
              )}
            </div>
          )}
          <SectionTitle
            right={
              dirty && (
                <button type="button" onClick={() => setSummary(original ?? "")} className="inline-flex items-center gap-1 text-xs text-fg-subtle hover:text-fg">
                  <RotateCcw className="size-3.5" aria-hidden />
                  Bản gốc
                </button>
              )
            }
          >
            Lời diễn giải {original === null ? "(bắt buộc)" : "(sửa được)"}
          </SectionTitle>
          <Textarea value={summary} onChange={setSummary} rows={5} invalid={original === null && !summary.trim()} />
          <p className="mt-1 text-xs text-warning">⚠ Chỉ sửa lời. Số liệu bên dưới bị khóa và không đổi được.</p>
        </div>

        <ResultSection
          rows={ev.rows}
          thresholds={ev.thresholds}
          comparisons={ev.comparisons}
          emptyHint="Bước đối soát Marketing ↔ Sales chưa chạy, nên chưa có Reported / Reconciled ROAS. Kết quả thật của từng domain nằm ở bảng thô bên dưới."
        />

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
        counter={dirty ? "Lời diễn giải đã sửa — sẽ gửi kèm edited_summary" : null}
        onApprove={() =>
          send({
            action: "approve",
            revision: ev.plan_revision,
            ...(original === null || dirty ? { edited_summary: summary.trim() } : {}),
          })
        }
        onRevise={() => setDialog("revise")}
        onReject={() => setDialog("reject")}
      />
      <DecisionDialog
        kind="revise"
        open={dialog === "revise"}
        nextRevision={ev.plan_revision + 1}
        pending={pending === "revise"}
        onClose={() => setDialog(null)}
        onSubmit={(fb) => send({ action: "revise", revision: ev.plan_revision, feedback: fb })}
      />
      <DecisionDialog
        kind="reject"
        open={dialog === "reject"}
        pending={pending === "reject"}
        onClose={() => setDialog(null)}
        onSubmit={(fb) => send({ action: "reject", revision: ev.plan_revision, feedback: fb })}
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
