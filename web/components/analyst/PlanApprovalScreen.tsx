"use client";
import { useEffect, useState } from "react";
import { Gauge, ServerCrash, Unlink } from "lucide-react";
import type { ApiError, PlanDecision, QueryPlan, TicketView } from "@/lib/contract";
import { usePlan } from "@/hooks/tickets";
import { usePlanDecision, useReloadTicket } from "@/hooks/mutations";
import { useDemoUser } from "@/hooks/useDemoUser";
import { ApiRequestError } from "@/lib/api-error";
import { markForbidden } from "@/lib/forbidden";
import { toast } from "@/lib/toast";
import { canApprovePlan, hasOp, variantQueries } from "@/lib/ticket-selectors";
import { groupQueries } from "@/lib/evidence";
import { FAILED_TITLE } from "@/lib/copy";
import { Banner, Button, Chip, SectionTitle, Skeleton } from "@/components/ui";
import { DecisionDialog, ForbiddenPanel, GateActionBar, GateHeader, StaleBanner, dialogError, type Pending } from "./GateCommon";
import { PlanDetails, QueryCard } from "./PlanParts";

/** Ngưỡng hiển thị est_cost đỏ khi plan too_broad (ngưỡng thật do Validator backend quyết). */
const OVER_BUDGET_ROWS = 1_000_000;

/** A1 — Gate 1 (W 2.1–2.8). */
export function PlanApprovalScreen({ view }: { view: TicketView }) {
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  const planQ = usePlan(id);
  const forbidden = planQ.error instanceof ApiRequestError && planQ.error.isForbiddenDomain ? planQ.error.body : null;

  useEffect(() => {
    if (forbidden && user) markForbidden(user.id, id);
  }, [forbidden, user, id]);

  return (
    <div className="flex min-h-full flex-col">
      <div className="mx-auto w-full max-w-5xl flex-1 space-y-5 px-6 py-6">
        <GateHeader gate={1} ticket={view.ticket} revision={planQ.data?.revision} planStatus={planQ.data?.status} />
        {forbidden ? (
          <ForbiddenPanel error={forbidden} />
        ) : planQ.isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : planQ.isError || !planQ.data ? (
          <Banner tone="danger" title="Không tải được kế hoạch" action={<Button size="sm" onClick={() => planQ.refetch()}>Thử lại</Button>}>
            {planQ.error instanceof Error && planQ.error.message}
          </Banner>
        ) : null}
      </div>
      {!forbidden && planQ.data && <PlanBody key={`${id}-${planQ.data.revision}`} view={view} plan={planQ.data} />}
    </div>
  );
}

function PlanBody({ view, plan }: { view: TicketView; plan: QueryPlan }) {
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  const decide = usePlanDecision(id);
  const reload = useReloadTicket(id);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [dialog, setDialog] = useState<"revise" | "reject" | null>(null);
  const [prefill, setPrefill] = useState<string | undefined>();
  const [stale, setStale] = useState(false);
  const [forbidden, setForbidden] = useState<ApiError | null>(null);
  const [highlight, setHighlight] = useState<Set<string>>(new Set());
  const [pending, setPending] = useState<Pending>(null);
  // 422 của lần revise trước (Planner không dựng được plan mới từ feedback) → hiện trong dialog.
  const [refusal, setRefusal] = useState<ApiError | null>(null);

  const openRevise = (fill?: string) => {
    setPrefill(fill);
    setRefusal(null);
    setDialog("revise");
  };

  const failed = view.ticket.status === "failed";
  const variants = variantQueries(plan);
  const canApprove = canApprovePlan(view, plan, ticked) && !stale;
  const groups = hasOp(plan, "compare_period") ? groupQueries(plan.queries) : [["", plan.queries] as const];

  const send = (body: PlanDecision) => {
    setPending(body.action);
    decide.mutate(body, {
      onSettled: () => setPending(null),
      onSuccess: (v) => {
        setDialog(null);
        setRefusal(null);
        if (body.action === "revise") {
          const next = v.plan?.revision ?? plan.revision + 1;
          if (v.plan?.status === "too_broad") toast(`Đã tạo revision ${next} nhưng kế hoạch mới vẫn quá rộng — hãy thu hẹp thêm`, "danger");
          else toast(`Đã tạo revision ${next} — kiểm tra lại rồi Approve`, "success");
        }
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
        if (e.status === 409) return setStale(true);
        if (e.status === 422 && body.action === "approve" && variants.length) {
          const miss = new Set(variants.filter((q) => !ticked.has(q.query_id)).map((q) => q.query_id));
          setHighlight(miss);
          document.getElementById(`q-${[...miss][0]}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
          return toast(e.message, "danger");
        }
        toast(e.message, "danger");
      },
    });
  };

  if (forbidden)
    return (
      <div className="mx-auto w-full max-w-5xl px-6 pb-6">
        <ForbiddenPanel error={forbidden} />
      </div>
    );

  return (
    <>
      <div className="mx-auto w-full max-w-5xl flex-1 space-y-5 px-6 pb-6">
        {stale && (
          <StaleBanner
            onReload={async () => {
              await reload();
              setStale(false);
            }}
          />
        )}
        {plan.status === "too_broad" && (
          <Banner tone="danger" icon={<Gauge className="size-4" aria-hidden />} title={view.error?.message ?? "Kế hoạch quá rộng — ước tính quét vượt ngưỡng cho phép."}>
            {view.error?.suggestions && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-fg-subtle">Gợi ý thu hẹp:</span>
                {view.error.suggestions.map((s) => (
                  <Chip key={s} onClick={() => openRevise(s)}>
                    {s}
                  </Chip>
                ))}
              </div>
            )}
            <p className="text-xs text-fg-subtle">Hãy Revise (thu hẹp kỳ / kênh) hoặc Reject.</p>
          </Banner>
        )}
        {failed && view.error && (
          <Banner
            tone="danger"
            icon={view.error.code === "grain_error" ? <Unlink className="size-4" aria-hidden /> : <ServerCrash className="size-4" aria-hidden />}
            title={`Lỗi khi chạy (${view.error.code}) — ${FAILED_TITLE[view.error.code] ?? ""}`}
          >
            <p>{view.error.message}</p>
            <p className="text-xs text-fg-subtle">Plan revision {plan.revision} đã chạy — chỉ có thể Revise (tạo plan mới) hoặc Reject.</p>
          </Banner>
        )}
        {plan.status === "awaiting_variant_approval" && (
          <Banner tone="warning" title={`Kế hoạch có ${variants.length} truy vấn do AI chỉnh từ mẫu.`}>
            Kiểm tra thay đổi và tick từng truy vấn trước khi Approve. Không có nút duyệt hàng loạt.
          </Banner>
        )}

        <PlanDetails plan={plan} />

        <div>
          <SectionTitle>Truy vấn ({plan.queries.length})</SectionTitle>
          <div className="space-y-4">
            {groups.map(([period, qs]) => (
              <div key={period || "all"} className="space-y-3">
                {period && <div className="text-xs font-semibold text-fg-subtle">Kỳ {period}</div>}
                {qs.map((q, i) => (
                  <QueryCard
                    key={q.query_id}
                    query={q}
                    defaultOpen={i === 0 && period === groups[0][0]}
                    overBudget={plan.status === "too_broad" && q.est_cost.rows_scanned > OVER_BUDGET_ROWS}
                    ticked={ticked.has(q.query_id)}
                    highlight={highlight.has(q.query_id)}
                    readonly={failed}
                    onTick={(v) => {
                      const next = new Set(ticked);
                      if (v) next.add(q.query_id);
                      else next.delete(q.query_id);
                      setTicked(next);
                      if (v) setHighlight((h) => new Set([...h].filter((x) => x !== q.query_id)));
                    }}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>

      <GateActionBar
        approveLabel="Approve & chạy"
        canApprove={canApprove}
        showApprove={!failed}
        disabled={stale}
        pending={pending}
        counter={variants.length > 0 && `Đã kiểm tra ${variants.filter((q) => ticked.has(q.query_id)).length}/${variants.length} biến thể`}
        onApprove={() =>
          send({ action: "approve", revision: plan.revision, ...(variants.length ? { confirmed_variants: [...ticked] } : {}) })
        }
        onRevise={() => openRevise()}
        onReject={() => {
          setRefusal(null);
          setDialog("reject");
        }}
      />

      <DecisionDialog
        kind="revise"
        gate={1}
        open={dialog === "revise"}
        prefill={prefill}
        nextRevision={plan.revision + 1}
        pending={pending === "revise"}
        refusal={refusal}
        onClose={() => setDialog(null)}
        onSubmit={(fb) => send({ action: "revise", revision: plan.revision, feedback: fb })}
      />
      <DecisionDialog
        kind="reject"
        open={dialog === "reject"}
        pending={pending === "reject"}
        refusal={refusal}
        onClose={() => setDialog(null)}
        onSubmit={(fb) => send({ action: "reject", revision: plan.revision, feedback: fb })}
      />
    </>
  );
}
