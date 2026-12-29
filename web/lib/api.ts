import type {
  ClarificationAnswer,
  HealthResponse,
  InsightEvidence,
  PlanDecision,
  QueryPlan,
  ReportDecision,
  TicketCreate,
  TicketStatus,
  TicketView,
} from "./contract";
import { ApiRequestError, toApiError } from "./api-error";
import { getDemoUser, getDemoUserId, setDemoUserId } from "./demo-users";
import { getToken, LOGOUT_EVENT, setToken } from "./auth-token";

/** Ranh giới mock ↔ thật. Component chỉ biết TicketApi. */
export interface TicketApi {
  /** `idempotencyKey`: cùng key + cùng body → backend trả lại ticket đã tạo, không chạy Planner lần 2. */
  createTicket(body: TicketCreate, idempotencyKey?: string): Promise<TicketView>;
  listTickets(status?: TicketStatus): Promise<TicketView[]>;
  getTicket(id: string): Promise<TicketView>;
  clarify(id: string, body: ClarificationAnswer): Promise<TicketView>;
  getPlan(id: string): Promise<QueryPlan>;
  planDecision(id: string, body: PlanDecision): Promise<TicketView>;
  reportDecision(id: string, body: ReportDecision): Promise<TicketView>;
  /** Business Insights (issue #146): claim đã kiểm của draft đang chờ Gate 2, để Analyst đối chiếu trước khi xác minh. */
  getInsightEvidence(id: string): Promise<InsightEvidence>;
  /** Manager xoá ticket của mình (History trên /manager). Mới có ở mock; backend chưa có API. */
  deleteTicket(id: string): Promise<void>;
  health(): Promise<HealthResponse>;
}

export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK !== "0";

/* ───────── httpApi: fetch /api/v1/* qua BFF ───────── */

async function request(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  // Gửi user của TAB này (sessionStorage) cho BFF. Cookie demo_user dùng chung mọi tab nên
  // mở 2 tab Manager / Analyst song song sẽ gửi nhầm user nếu chỉ dựa vào cookie.
  const userId = getDemoUserId();
  const token = getToken();
  try {
    res = await fetch(path, {
      ...init,
      headers: {
        ...(init?.headers as Record<string, string> | undefined),
        "content-type": init?.body instanceof Blob ? "application/octet-stream" : "application/json",
        ...(userId ? { "x-demo-user": userId } : {}),
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
  } catch {
    throw new ApiRequestError(502, { code: "bad_gateway", message: "Không kết nối được backend" });
  }
  if (res.status === 401 && typeof window !== "undefined") {
    // Token thiếu / hết hạn (backend AUTH_MODE=jwt) → đăng xuất tab này, DemoUserProvider đưa về màn đăng nhập.
    setToken(null);
    setDemoUserId(null);
    window.dispatchEvent(new Event(LOGOUT_EVENT));
  }
  if (!res.ok && res.status !== 304) {
    const body: unknown = await res.json().catch(() => null);
    throw new ApiRequestError(res.status, toApiError(res.status, body));
  }
  return res;
}

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await request(path, init);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Danh sách tải lần trước + dấu của nó (`ETag`). */
let held: { path: string; etag: string; views: TicketView[] } | null = null;

/** Tải danh sách; server báo không đổi (304) thì trả lại đúng mảng cũ → React Query không so, màn hình không vẽ lại. */
async function pollList(path: string): Promise<TicketView[]> {
  const had = held?.path === path ? held : null; // giữ riêng: lượt hỏi khác có thể thay `held` trong lúc chờ
  const res = await request(path, had ? { headers: { "if-none-match": had.etag } } : undefined);
  if (res.status === 304 && had) return had.views;
  const views = (await res.json()) as TicketView[];
  const etag = res.headers.get("etag");
  held = etag ? { path, etag, views } : null;
  return views;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const httpApi: TicketApi = {
  createTicket: (b, key) =>
    call("/api/v1/tickets", { ...post(b), ...(key ? { headers: { "idempotency-key": key } } : {}) }),
  listTickets: (s) => pollList(`/api/v1/tickets${s ? `?status=${s}` : ""}`),
  getTicket: (id) => call(`/api/v1/tickets/${id}`),
  clarify: (id, b) => call(`/api/v1/tickets/${id}/clarification`, post(b)),
  getPlan: (id) => call(`/api/v1/tickets/${id}/plan`),
  planDecision: (id, b) => call(`/api/v1/tickets/${id}/plan/decision`, post(b)),
  reportDecision: (id, b) => call(`/api/v1/tickets/${id}/report/decision`, post(b)),
  getInsightEvidence: (id) => call(`/api/v1/tickets/${id}/report/insights/evidence`),
  deleteTicket: (id) =>
    call<void>(`/api/v1/tickets/${id}`, { method: "DELETE" }).catch((e: unknown) => {
      if (!(e instanceof ApiRequestError && e.status === 404)) throw e; // đã xoá ở tab khác: coi như xong
    }),
  health: () => call("/api/health"),
};

/* ───────── mockApi: engine trong browser ───────── */

const LATENCY = Number(process.env.NEXT_PUBLIC_MOCK_LATENCY_MS ?? 800);
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Ép kịch bản cho ticket kế tiếp (Dev panel). */
let forcedScenario: string | null = null;
export function forceNextScenario(id: string | null) {
  forcedScenario = id;
}
export function getForcedScenario() {
  return forcedScenario;
}

async function mock<T>(slow: boolean, fn: (e: typeof import("./mock/engine")["engine"]) => T): Promise<T> {
  const { engine } = await import("./mock/engine");
  await sleep(slow ? LATENCY : 120);
  return fn(engine);
}

export const mockApi: TicketApi = {
  createTicket: (b) =>
    mock(true, (e) => {
      const f = forcedScenario ?? undefined;
      forcedScenario = null;
      return e.createTicket(getDemoUser(), b, f);
    }),
  listTickets: async (s) => {
    const { refillGate1 } = await import("./mock/refill");
    return mock(false, (e) => (refillGate1(getDemoUser()), e.listTickets(getDemoUser(), s)));
  },
  getTicket: (id) => mock(false, (e) => e.getTicket(getDemoUser(), id)),
  clarify: (id, b) => mock(true, (e) => e.clarify(getDemoUser(), id, b)),
  getPlan: (id) => mock(false, (e) => e.getPlan(getDemoUser(), id)),
  planDecision: (id, b) => mock(b.action === "approve" || b.action === "revise", (e) => e.planDecision(getDemoUser(), id, b)),
  // verify / edit / remove không gọi LLM → nhanh; regenerate và revise thường mới chậm như LLM.
  reportDecision: (id, b) =>
    mock(b.action === "revise" && (!b.insight_review || b.insight_review.action === "regenerate"), (e) => e.reportDecision(getDemoUser(), id, b)),
  getInsightEvidence: (id) => mock(false, (e) => e.getInsightEvidence(getDemoUser(), id)),
  deleteTicket: (id) => mock(false, (e) => e.deleteTicket(getDemoUser(), id)),
  health: async () => ({ status: "ok" }),
};

export const api: TicketApi = USE_MOCK ? mockApi : httpApi;
