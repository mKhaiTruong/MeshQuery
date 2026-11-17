/**
 * Mock engine — mô phỏng backend theo luật trong docs/frontend/contract/mocks/README.md
 * và ADR-002 (2b). Chạy trong browser, lưu session trong Map ở module scope
 * (reload trang là mất, giống MemorySaver).
 */
import {
  DOMAINS,
  MAX_PLAN_EDITS,
  STEPS,
  type AgentEvent,
  type Answer,
  type ChatRequest,
  type Conversation,
  type ConversationSummary,
  type DomainId,
  type Filter,
  type QueryPlan,
  type ResumeRequest,
  type Step,
  type StepId,
  type Turn,
  type TurnError,
  type User,
} from "../contract";
import { ApiRequestError } from "../api-error";
import { getDemoUser } from "../demo-users";
import { normalizeVi } from "../format";

import happy from "./data/scenarios/happy-cross-domain.json";
import unsafe from "./data/scenarios/unsafe-request.json";
import clarify from "./data/scenarios/clarify.json";
import outOfScope from "./data/scenarios/out-of-scope.json";
import tooBroad from "./data/scenarios/too-broad.json";
import forbidden from "./data/scenarios/forbidden-precheck.json";
import partial from "./data/scenarios/partial-precheck.json";
import sourceUnavailable from "./data/scenarios/source-unavailable.json";
import grain from "./data/scenarios/grain-check-failed.json";
import numberCheck from "./data/scenarios/number-check-failed.json";
import seedsJson from "./data/seed-conversations.json";

/* ───────────── Kiểu của file kịch bản (chỉ dùng cho mock) ───────────── */

interface Scenario {
  id: string;
  description: string;
  match: string[];
  fails_at: StepId | null;
  plan_ref?: string;
  plan?: QueryPlan | null;
  plan_after_edit?: { add_filter_to_all: Filter };
  step_details: Partial<Record<StepId, string>>;
  answer?: Answer | null;
  error?: TurnError | null;
}

interface PartialTemplate extends Scenario {
  block_template: { reason: "forbidden"; message: string; audit_id: string };
  owners: Record<DomainId, { domain: DomainId; name: string }>;
  partial_answers: Record<DomainId, Answer>;
}

const S = (x: unknown) => x as Scenario;
export const SCENARIOS: Record<string, Scenario> = Object.fromEntries(
  [happy, unsafe, clarify, outOfScope, tooBroad, forbidden, partial, sourceUnavailable, grain, numberCheck].map((s) => [
    (s as Scenario).id,
    S(s),
  ]),
);
const PARTIAL = partial as unknown as PartialTemplate;

/** Thứ tự so khớp từ khóa: kịch bản cụ thể trước, happy-cross-domain là mặc định. */
const MATCH_ORDER = [
  "source-unavailable",
  "grain-check-failed",
  "number-check-failed",
  "forbidden-precheck",
  "unsafe-request",
  "clarify",
  "out-of-scope",
  "too-broad",
  "happy-cross-domain",
];

/** Kịch bản cho Dev panel ép chọn (template RBAC tự áp theo user nên không liệt kê partial). */
export const FORCEABLE_SCENARIOS = MATCH_ORDER.map((id) => ({ id, description: SCENARIOS[id].description }));

/* ───────────── Dev controls ───────────── */

export const devState = {
  forceScenario: null as string | null,
  simulateStale: false,
  stepMs: Number(process.env.NEXT_PUBLIC_MOCK_STEP_MS) || 600,
};

/* ───────────── Lưu trữ ───────────── */

type Mode = "normal" | "partial" | "forbidden";
interface TurnCtx {
  scenarioId: string;
  mode: Mode;
  blocked: DomainId[];
}

const sessions = new Map<string, { owner: string; conv: Conversation }>();
const ctxByTurn = new Map<string, TurnCtx>();
let seeded = false;

const clone = <T>(x: T): T => structuredClone(x);
const nowIso = () => new Date().toISOString();
const rid = (p: string) => `${p}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const stepDelay = () => devState.stepMs * (0.7 + Math.random() * 0.6);

const BEFORE: StepId[] = ["intent", "catalog", "plan", "precheck"];
const AFTER: StepId[] = ["execute", "merge", "write"];

function freshSteps(): Step[] {
  return STEPS.map((s) => ({ id: s.id, status: "pending" }));
}

/* ───────────── Chọn kịch bản + RBAC ───────────── */

function pickScenario(message: string): string {
  if (devState.forceScenario) {
    const id = devState.forceScenario;
    devState.forceScenario = null;
    return id;
  }
  const n = normalizeVi(message);
  for (const id of MATCH_ORDER) {
    if (SCENARIOS[id].match.some((k) => n.includes(normalizeVi(k)))) return id;
  }
  return "happy-cross-domain";
}

function basePlan(s: Scenario): QueryPlan | null {
  return s.plan ?? (s.plan_ref ? (SCENARIOS[s.plan_ref].plan ?? null) : null);
}

/** ADR-002 (2b): so domain của từng câu con với allowed_domains. */
function resolveCtx(scenarioId: string, user: User): TurnCtx {
  const s = SCENARIOS[scenarioId];
  const plan = basePlan(s);
  if (scenarioId === "forbidden-precheck") return { scenarioId, mode: "forbidden", blocked: ["car_sales"] };
  // Kịch bản dừng trước khi có plan (unsafe / clarify / out_of_scope / too_broad) không cần RBAC.
  if (!plan) return { scenarioId, mode: "normal", blocked: [] };
  const planDomains = [...new Set(plan.sub_queries.map((q) => q.domain))];
  const blocked = planDomains.filter((d) => !user.allowed_domains.includes(d));
  if (blocked.length === 0) return { scenarioId, mode: "normal", blocked };
  if (blocked.length === planDomains.length) return { scenarioId, mode: "forbidden", blocked };
  return { scenarioId, mode: "partial", blocked };
}

function detailsFor(ctx: TurnCtx): Partial<Record<StepId, string>> {
  const s = SCENARIOS[ctx.scenarioId];
  const ref = s.plan_ref ? SCENARIOS[s.plan_ref].step_details : {};
  const base = { ...ref, ...s.step_details };
  if (ctx.mode === "partial") return { ...base, ...PARTIAL.step_details };
  if (ctx.mode === "forbidden") {
    const f = SCENARIOS["forbidden-precheck"].step_details;
    return { ...base, ...f, precheck: `Thiếu quyền domain ${labels(ctx.blocked)}` };
  }
  return base;
}

function failsAtFor(ctx: TurnCtx): StepId | null {
  if (ctx.mode === "partial") return null;
  if (ctx.mode === "forbidden") return "precheck";
  return SCENARIOS[ctx.scenarioId].fails_at;
}

const labels = (ds: DomainId[]) => ds.map((d) => DOMAINS[d].label).join(", ");
const auditId = () => `aud_${new Date().toISOString().slice(0, 10).replace(/-/g, "")}_${Math.floor(Math.random() * 9000 + 1000)}`;

function errorFor(ctx: TurnCtx): TurnError {
  if (ctx.mode === "forbidden") {
    const tpl = clone(SCENARIOS["forbidden-precheck"].error!) as Extract<TurnError, { kind: "forbidden" }>;
    if (ctx.scenarioId === "forbidden-precheck") return { ...tpl, audit_id: auditId() };
    return {
      ...tpl,
      forbidden_domains: ctx.blocked,
      owners: ctx.blocked.map((d) => PARTIAL.owners[d]),
      audit_id: auditId(),
      message: `Bạn chưa được cấp quyền truy vấn domain **${labels(ctx.blocked)}**, nên câu hỏi này không được thực hiện. Không có truy vấn nào được chạy.`,
    };
  }
  return clone(SCENARIOS[ctx.scenarioId].error!);
}

function buildPlan(ctx: TurnCtx, turnId: string): QueryPlan {
  const plan = clone(basePlan(SCENARIOS[ctx.scenarioId])!);
  plan.plan_id = `p_${turnId}`;
  plan.version = 1;
  plan.created_at = nowIso();
  if (ctx.mode === "partial") {
    for (const q of plan.sub_queries) {
      if (!ctx.blocked.includes(q.domain)) continue;
      q.blocked = {
        reason: "forbidden",
        message: PARTIAL.block_template.message.replace("{domain_label}", DOMAINS[q.domain].label),
        audit_id: auditId(),
        owner: PARTIAL.owners[q.domain],
      };
      delete q.sql;
      q.tables = [];
      q.filters = [];
    }
    plan.budget = { ...plan.budget, used: plan.sub_queries.filter((q) => !q.blocked).length };
  }
  return plan;
}

function answerFor(ctx: TurnCtx, plan: QueryPlan): Answer {
  let a: Answer;
  if (ctx.mode === "partial") {
    const remaining = plan.sub_queries.find((q) => !q.blocked)!.domain;
    a = clone(PARTIAL.partial_answers[remaining]);
  } else {
    const s = SCENARIOS[ctx.scenarioId];
    a = clone((s.answer ?? (s.plan_ref ? SCENARIOS[s.plan_ref].answer : null))!);
  }
  a.data_as_of = nowIso();
  return a;
}

/* ───────────── Chạy các bước ───────────── */

type Emit = (e: AgentEvent) => void;

async function runSteps(turn: Turn, ids: StepId[], failsAt: StepId | null, details: Partial<Record<StepId, string>>, emit: Emit) {
  for (const id of ids) {
    const step = turn.steps.find((s) => s.id === id)!;
    step.status = "running";
    step.started_at = nowIso();
    delete step.detail;
    emit({ type: "step", turn_id: turn.turn_id, step: clone(step) });
    await sleep(stepDelay());
    step.ended_at = nowIso();
    step.detail = details[id];
    if (id === failsAt) {
      step.status = "failed";
      emit({ type: "step", turn_id: turn.turn_id, step: clone(step) });
      const idx = STEPS.findIndex((s) => s.id === id);
      for (const later of turn.steps.slice(idx + 1)) {
        later.status = "skipped";
        emit({ type: "step", turn_id: turn.turn_id, step: clone(later) });
      }
      return false;
    }
    step.status = "done";
    emit({ type: "step", turn_id: turn.turn_id, step: clone(step) });
  }
  return true;
}

/* ───────────── Seed ───────────── */

const SEED_QUESTIONS: Record<string, string> = {
  s_seed_01: "So sánh doanh thu bán ô tô và gọi xe theo khu vực trong quý II",
  s_seed_02: "Hiệu quả kinh doanh quý II của bán ô tô và gọi xe theo khu vực",
  s_seed_03: "Doanh thu từng ngày từ 2020 của tất cả các mảng",
};

function ensureSeed() {
  if (seeded) return;
  seeded = true;
  type Seed = { session_id: string; title: string; scenario: string; final_status: Turn["status"]; updated_at: string };
  for (const seed of seedsJson as Seed[]) {
    const ctx: TurnCtx = { scenarioId: seed.scenario, mode: "normal", blocked: [] };
    const details = detailsFor(ctx);
    const end = Date.parse(seed.updated_at);
    const turnId = `t_${seed.session_id}`;
    const turn: Turn = {
      turn_id: turnId,
      session_id: seed.session_id,
      question: SEED_QUESTIONS[seed.session_id] ?? seed.title,
      domains: ["car_sales", "ride_hailing"],
      status: seed.final_status,
      steps: freshSteps(),
      edits_used: 0,
      created_at: new Date(end - 8000).toISOString(),
      updated_at: seed.updated_at,
    };
    const failsAt = failsAtFor(ctx);
    const lastIdx =
      seed.final_status === "awaiting_approval" ? 3 : failsAt ? STEPS.findIndex((s) => s.id === failsAt) : STEPS.length - 1;
    turn.steps.forEach((st, i) => {
      if (i > lastIdx) {
        st.status = seed.final_status === "error" ? "skipped" : "pending";
        return;
      }
      st.started_at = new Date(end - 7000 + i * 900).toISOString();
      st.ended_at = new Date(end - 7000 + i * 900 + 700).toISOString();
      st.detail = details[st.id];
      st.status = seed.final_status === "error" && i === lastIdx ? "failed" : "done";
    });
    if (seed.final_status !== "error") {
      turn.plan = buildPlan(ctx, turnId);
      turn.plan.created_at = new Date(end - 4000).toISOString();
    }
    if (seed.final_status === "done") {
      turn.decision = { action: "approve", at: new Date(end - 3500).toISOString() };
      turn.answer = { ...answerFor(ctx, turn.plan!), data_as_of: seed.updated_at };
    }
    if (seed.final_status === "error") turn.error = errorFor(ctx);
    ctxByTurn.set(turnId, ctx);
    sessions.set(seed.session_id, {
      owner: "minh",
      conv: { session_id: seed.session_id, title: seed.title, turns: [turn], created_at: turn.created_at, updated_at: seed.updated_at },
    });
  }
}

/* ───────────── API công khai của engine ───────────── */

function currentUser(): User {
  return getDemoUser();
}

function findSession(sessionId: string) {
  ensureSeed();
  const s = sessions.get(sessionId);
  if (!s || s.owner !== currentUser().id) throw new ApiRequestError(404, "not_found", "Không tìm thấy hội thoại");
  return s;
}

export function listConversations(): ConversationSummary[] {
  ensureSeed();
  const me = currentUser().id;
  return [...sessions.values()]
    .filter((s) => s.owner === me)
    .map(({ conv }) => ({
      session_id: conv.session_id,
      title: conv.title,
      last_status: conv.turns[conv.turns.length - 1]?.status ?? "done",
      updated_at: conv.updated_at,
    }))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

export function getConversation(sessionId: string): Conversation {
  return clone(findSession(sessionId).conv);
}

function touch(conv: Conversation, turn: Turn) {
  turn.updated_at = nowIso();
  conv.updated_at = turn.updated_at;
}

export async function send(req: ChatRequest, onEvent: Emit): Promise<Turn> {
  ensureSeed();
  const user = currentUser();
  const message = req.message.trim();
  if (!message || message.length > 5000) throw new ApiRequestError(422, "validation", "Câu hỏi phải có 1–5000 ký tự");

  let entry = req.session_id ? findSession(req.session_id) : undefined;
  if (!entry) {
    const sid = rid("s");
    entry = {
      owner: user.id,
      conv: { session_id: sid, title: message.length > 60 ? message.slice(0, 57) + "…" : message, turns: [], created_at: nowIso(), updated_at: nowIso() },
    };
    sessions.set(sid, entry);
  }
  const { conv } = entry;
  const last = conv.turns[conv.turns.length - 1];
  if (last && ["processing", "awaiting_approval", "running"].includes(last.status)) {
    throw new ApiRequestError(409, "turn_not_awaiting", "Lượt hỏi trước chưa kết thúc");
  }

  const ctx = resolveCtx(pickScenario(message), user);
  const turn: Turn = {
    turn_id: rid("t"),
    session_id: conv.session_id,
    question: message,
    domains: req.domains.length ? req.domains : user.allowed_domains,
    status: "processing",
    steps: freshSteps(),
    edits_used: 0,
    created_at: nowIso(),
    updated_at: nowIso(),
  };
  conv.turns.push(turn);
  ctxByTurn.set(turn.turn_id, ctx);
  touch(conv, turn);
  onEvent({ type: "turn", turn: clone(turn) });

  const ok = await runSteps(turn, BEFORE, failsAtFor(ctx), detailsFor(ctx), onEvent);
  if (ok) {
    turn.status = "awaiting_approval";
    turn.plan = buildPlan(ctx, turn.turn_id);
  } else {
    turn.status = "error";
    turn.error = errorFor(ctx);
  }
  touch(conv, turn);
  const snapshot = clone(turn);
  onEvent({ type: "turn", turn: snapshot });
  return snapshot;
}

export async function resume(req: ResumeRequest, onEvent: Emit): Promise<Turn> {
  await sleep(150);
  const { conv } = findSession(req.session_id);
  const turn = conv.turns.find((t) => t.turn_id === req.turn_id);
  if (!turn) throw new ApiRequestError(404, "not_found", "Không tìm thấy lượt hỏi");
  if (turn.status !== "awaiting_approval") throw new ApiRequestError(409, "turn_not_awaiting", "Lượt hỏi không còn chờ duyệt");
  if (devState.simulateStale) {
    devState.simulateStale = false;
    // Giả lập checkpointer mất state: lượt hỏi không resume được nữa.
    turn.status = "cancelled";
    for (const st of turn.steps) if (st.status === "pending") st.status = "skipped";
    touch(conv, turn);
    throw new ApiRequestError(409, "plan_stale", "Kế hoạch không còn hiệu lực (giả lập mất state)");
  }
  if (!turn.plan || turn.plan.plan_id !== req.plan_id || turn.plan.version !== req.plan_version) {
    throw new ApiRequestError(409, "plan_stale", "plan_id / plan_version không khớp");
  }
  const ctx = ctxByTurn.get(turn.turn_id)!;
  const details = detailsFor(ctx);

  if (req.action === "reject") {
    turn.decision = { action: "reject", at: nowIso() };
    turn.status = "cancelled";
    for (const st of turn.steps) if (st.status === "pending") st.status = "skipped";
    touch(conv, turn);
    const snap = clone(turn);
    onEvent({ type: "turn", turn: snap });
    return snap;
  }

  if (req.action === "edit") {
    const feedback = (req.feedback ?? "").trim();
    if (!feedback || feedback.length > 500) throw new ApiRequestError(422, "validation", "Góp ý bắt buộc, tối đa 500 ký tự");
    if (turn.edits_used >= MAX_PLAN_EDITS) throw new ApiRequestError(422, "edit_limit_reached", "Đã sửa tối đa 3 lần");
    turn.edits_used += 1;
    turn.decision = { action: "edit", feedback, at: nowIso() };
    turn.status = "processing";
    for (const st of turn.steps) {
      st.status = "pending";
      delete st.detail;
      delete st.started_at;
      delete st.ended_at;
    }
    touch(conv, turn);
    onEvent({ type: "turn", turn: clone(turn) });

    const prev = turn.plan;
    const editDetails = { ...details, plan: `${details.plan ?? "Lập lại kế hoạch"} · đã áp dụng góp ý` };
    await runSteps(turn, BEFORE, null, editDetails, onEvent);
    const next = clone(prev);
    next.version = prev.version + 1;
    next.feedback_applied = feedback;
    next.created_at = nowIso();
    const extra = SCENARIOS["happy-cross-domain"].plan_after_edit?.add_filter_to_all;
    if (extra) {
      for (const q of next.sub_queries) {
        if (q.blocked || q.filters.some((f) => f.field === extra.field)) continue;
        q.filters.push(clone(extra));
      }
    }
    turn.plan = next;
    turn.status = "awaiting_approval";
    touch(conv, turn);
    const snap = clone(turn);
    onEvent({ type: "turn", turn: snap });
    return snap;
  }

  // approve
  turn.decision = { action: "approve", at: nowIso() };
  turn.status = "running";
  touch(conv, turn);
  onEvent({ type: "turn", turn: clone(turn) });
  const failsAt = failsAtFor(ctx);
  const ok = await runSteps(turn, AFTER, failsAt && AFTER.includes(failsAt) ? failsAt : null, details, onEvent);
  if (ok) {
    turn.status = "done";
    turn.answer = answerFor(ctx, turn.plan);
  } else {
    turn.status = "error";
    turn.error = errorFor(ctx);
  }
  touch(conv, turn);
  const snap = clone(turn);
  onEvent({ type: "turn", turn: snap });
  return snap;
}
