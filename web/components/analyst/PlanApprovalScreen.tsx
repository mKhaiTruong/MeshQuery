"use client";
import { useEffect, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Gauge, Sparkles } from "lucide-react";
import type { ApiError, PlanDecision, PreparedQuery, QueryPlan, TicketView } from "@/lib/contract";
import type { usePlan } from "@/hooks/tickets";
import { usePlanDecision, useReloadTicket } from "@/hooks/mutations";
import { useDemoUser } from "@/hooks/useDemoUser";
import { ApiRequestError } from "@/lib/api-error";
import { markForbidden } from "@/lib/forbidden";
import { setGatePart, useGatePart, useScrollToPart } from "@/lib/gate-part";
import { toast } from "@/lib/toast";
import { canApprovePlan, hasOp, variantQueries } from "@/lib/ticket-selectors";
import { groupQueries } from "@/lib/evidence";
import { FAILED_TITLE, PLAN_STATUS_LABEL, TONE_CLASS, domainLabel } from "@/lib/copy";
import { cn } from "@/lib/cn";
import { Banner, Button, Chip, Skeleton } from "@/components/ui";
import { DecisionDialog, ForbiddenPanel, GATE_PILL, GateActionBar, GateFrame, GateTicketBar, StaleBanner, dialogError, type Pending } from "./GateCommon";
import { GateBox, GateColumns, autoBoxes, ratioBoxes } from "./GateBoxes";
import { GATE1_TABS, PartTabs } from "@/components/shell/PartTabs";
import { PlanOverview, PlanParams, PlanSummary, QueryBlocks, QueryRow } from "./PlanParts";

/** Ngưỡng hiển thị est_cost đỏ khi plan too_broad (ngưỡng thật do Validator backend quyết). */
const OVER_BUDGET_ROWS = 1_000_000;

/** Câu mẫu "Yêu cầu sửa" theo loại plan: những câu Planner hiểu được (backend `plan_revision.py`, PR #81, #85, #86). */
function reviseExamples(plan: QueryPlan): string[] {
  const examples = ["Chỉ lấy TikTok", "Loại thêm Facebook", "Không loại Facebook nữa"];
  // So sánh kỳ và xu hướng cần nhiều kỳ → nêu một tháng là chưa đủ rõ.
  if (!hasOp(plan, "compare_period") && !hasOp(plan, "trend_analysis")) examples.push("Đổi kỳ sang tháng 9/2026");
  if (hasOp(plan, "flag_roas_gap")) examples.push("Ngưỡng 80%");
  if (hasOp(plan, "rank_metric")) examples.push("Lấy top 5");
  if (plan.operations.some((o) => o.op === "filter_metric" && o.args.unit === "VND")) examples.push("Ngưỡng 300 triệu");
  return examples;
}

/** A1 — Gate 1 (W 2.1–2.8). GateSwitch tải plan trước rồi mới mở màn này → mọi khối hiện ra trong một lượt. */
export function PlanApprovalScreen({ view, planQ, entering }: { view: TicketView; planQ: ReturnType<typeof usePlan>; entering: boolean }) {
  const id = view.ticket.ticket_id;
  const { user } = useDemoUser();
  const forbidden = planQ.error instanceof ApiRequestError && planQ.error.isForbiddenDomain ? planQ.error.body : null;

  useEffect(() => {
    if (forbidden && user) markForbidden(user.id, id);
  }, [forbidden, user, id]);
  // Mở ticket → "Kế hoạch"; rời ticket → "Toàn bộ". Trước khi vẽ → không nháy "Toàn bộ".
  useLayoutEffect(() => {
    setGatePart(id, "plan");
    return () => setGatePart(id, "all");
  }, [id]);

  return (
    <GateFrame contained className={entering ? "gate-enter" : undefined}>
      <div className="shrink-0 space-y-3 px-(--gate-x) pt-2">
        <GateTicketBar ticket={view.ticket} clarifications={view.clarifications} version={planQ.data && `Revision ${planQ.data.revision}`} />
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
    </GateFrame>
  );
}

/** Nhãn trạng thái plan ở góc trái thanh đáy. */
function PlanStatus({ status }: { status: QueryPlan["status"] }) {
  const tone = status === "too_broad" ? "failed" : status === "awaiting_variant_approval" ? "clarify" : "gate1";
  return <span className={cn(GATE_PILL, "border-transparent", TONE_CLASS[tone])}>{PLAN_STATUS_LABEL[status] ?? status}</span>;
}

/** Cột trái chưa kéo: bảng cuối nhận phần trống và co trước khi thiếu chỗ. */
const LEFT_DEFAULT = autoBoxes([1], [1]);
const RIGHT_DEFAULT = ratioBoxes([58, 42]);

/** Truy vấn gây lỗi: contract không có query_id trong lỗi → tìm mã truy vấn, không có thì tên domain, trong câu báo lỗi. */
function failedQueries(queries: PreparedQuery[], error: ApiError | null | undefined): PreparedQuery[] {
  if (!error) return [];
  const words = new Set(error.message.toLowerCase().split(/[^\p{L}\p{N}_]+/u));
  const byId = queries.filter((q) => words.has(q.query_id.toLowerCase()));
  return byId.length ? byId : queries.filter((q) => words.has(domainLabel(q.domain).toLowerCase()));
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

  // Phần đang xem, chọn ở thanh tab dưới thanh ticket.
  const part = useGatePart(id);
  const top = useScrollToPart(part);

  const openRevise = (fill?: string) => {
    setPrefill(fill);
    setRefusal(null);
    setDialog("revise");
  };

  const failed = view.ticket.status === "failed";
  const variants = variantQueries(plan);
  const canApprove = canApprovePlan(view, plan, ticked) && !stale;
  // Biến thể (do AI tạo) chưa tick xác nhận → icon Sparkles cam trên tab "Truy vấn"; tick đủ thì mất.
  const pendingVariants = failed ? 0 : variants.filter((q) => !ticked.has(q.query_id)).length;
  // Truy vấn cần kiểm tra đứng trước; trong mỗi nhóm, plan so sánh kỳ xếp kỳ mới nhất trước.
  const byPeriod = hasOp(plan, "compare_period") ? groupQueries(plan.queries).flatMap(([, qs]) => qs) : plan.queries;
  const queries = [...byPeriod.filter((q) => q.kind === "variant"), ...byPeriod.filter((q) => q.kind !== "variant")];
  const fit = new Set(queries.map((q) => q.domain)).size <= 2;
  const broken = failed ? failedQueries(queries, view.error) : [];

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
          else toast(`Đã tạo revision ${next} — kiểm tra lại rồi Duyệt`, "success");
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
          if (part === "plan") setGatePart(id, "queries");
          // Đợi phần truy vấn hiện ra rồi mới cuộn tới.
          requestAnimationFrame(() => document.getElementById(`q-${[...miss][0]}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
          return toast(e.message, "danger");
        }
        toast(e.message, "danger");
      },
    });
  };

  if (forbidden)
    return (
      <div className="px-(--gate-x) py-3">
        <ForbiddenPanel error={forbidden} />
      </div>
    );

  return (
    <>
      {/* Tóm tắt: khối rộng toàn khung ngay dưới thanh đầu, mọi phần (kể cả chỉ xem truy vấn) đều hiện; thanh tab ngay dưới (như màn kết quả). */}
      {/* Khe: Tóm tắt → Tham số 24px (gap 12 + mt-3), các banner 12px; Tham số → hàng cột dưới 24px (pb-[18px] + pt-1.5 của GateColumns). */}
      <div ref={top} className="flex shrink-0 flex-col gap-3 px-(--gate-x) pt-5 pb-[18px]">
        <PlanSummary plan={plan} />
        <div className="mt-6 flex">
          <PartTabs
            ticketId={id}
            part={part}
            parts={GATE1_TABS}
            label="Phần hiển thị của Gate 1"
            badges={pendingVariants ? { queries: { icon: Sparkles, label: `có ${pendingVariants} biến thể cần duyệt`, title: "Có biến thể AI cần duyệt" } } : undefined}
          />
        </div>
        {/* Tham số: rộng toàn khung dưới Tóm tắt; thuộc phần "Kế hoạch" → ẩn khi chỉ xem truy vấn (chỉ ẩn, giữ thu / mở). */}
        <PlanParams plan={plan} hidden={part === "queries"} className="mt-3" />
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
            <p className="text-xs text-fg-subtle">Hãy Yêu cầu sửa (thu hẹp kỳ / kênh) hoặc Từ chối.</p>
          </Banner>
        )}
        {failed && view.error && (
          <div role="alert">
            <GateBox title="Lỗi khi chạy" icon={AlertTriangle} tone="red" bodyClassName="px-4 py-2">
              <p className="font-semibold">
                {view.error.code}
                {FAILED_TITLE[view.error.code] && ` — ${FAILED_TITLE[view.error.code]}`}
              </p>
              <p>{view.error.message}</p>
              <p className="text-xs leading-5 text-fg-subtle">Plan revision {plan.revision} đã chạy — chỉ có thể Yêu cầu sửa (tạo plan mới) hoặc Từ chối.</p>
            </GateBox>
          </div>
        )}
      </div>

      {/* Vùng nội dung theo tab (bước tour "part-content"). Khung flex cột trong suốt: không đổi bố cục bên trong. */}
      <div data-tour="part-content" className="flex flex-1 flex-col @min-[900px]:min-h-0">
        <GateColumns
          // Kích thước kéo khi chỉ xem truy vấn lưu riêng → không đổi kích thước ở "Toàn bộ".
          // v3: cột trái chỉ còn "Các bước" (Tóm tắt, Tham số nằm rộng phía trên) → không đọc tỉ lệ đã lưu của bản cũ.
          layoutKey={part === "queries" ? "gate1_queries_layout_v3" : "gate1_layout_v3"}
          only={part === "plan" ? "left" : part === "queries" ? "right" : undefined}
          columnsLabel="Đổi độ rộng cột kế hoạch và cột truy vấn"
          leftDefault={LEFT_DEFAULT}
          left={() => (
            <PlanOverview plan={plan} boxed />
          )}
          rightDefault={RIGHT_DEFAULT}
          fitRight={fit}
          // Mỗi domain 1 bảng.
          right={(divider) => (
            <QueryBlocks
              queries={queries}
              boxed
              divider={fit ? (i) => divider(i, "Đổi chiều cao 2 bảng truy vấn") : undefined}
              render={(q, i) => {
                const overBudget = plan.status === "too_broad" && q.est_cost.rows_scanned > OVER_BUDGET_ROWS;
                return (
                  <QueryRow
                    key={q.query_id}
                    query={q}
                    boxed
                    // 1–2 bảng: bảng nào cũng mở sẵn truy vấn đầu. Nhiều hơn: chỉ mở truy vấn cần kiểm tra (không có thì mở truy vấn đầu).
                    defaultOpen={
                      q.kind === "variant" ||
                      overBudget ||
                      broken.includes(q) ||
                      (fit ? queries.findIndex((x) => x.domain === q.domain) === i : variants.length === 0 && i === 0)
                    }
                    overBudget={overBudget}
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
                );
              }}
            />
          )}
        />
      </div>

      <GateActionBar
        approveLabel="Duyệt & chạy"
        approveHint={
          stale
            ? "Bản đang xem đã cũ, cần tải lại"
            : plan.status === "too_broad"
              ? "Kế hoạch quá rộng, hãy Yêu cầu sửa hoặc Từ chối"
              : "Tick đủ các biến thể để Duyệt"
        }
        canApprove={canApprove}
        showApprove={!failed}
        disabled={stale}
        pending={pending}
        checks={<PlanStatus status={plan.status} />}
        onApprove={() =>
          send({ action: "approve", revision: plan.revision, ...(variants.length ? { confirmed_variants: [...ticked] } : {}) })
        }
        onRevise={() => openRevise()}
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
            gate={1}
            open={dialog === "revise"}
            prefill={prefill}
            nextRevision={plan.revision + 1}
            examples={reviseExamples(plan)}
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
        </>,
        document.body,
      )}
    </>
  );
}
