# 05 · State và lớp dữ liệu

> Nguyên tắc: **state nằm ở server** ([state-machine](../frontend/state-machine.md)). Frontend chỉ có:
> (1) cache dữ liệu server (TanStack Query), (2) state UI cục bộ của từng màn (tick biến thể, ô sửa lời, dialog), (3) user giả lập.
> Không có reducer lượt hỏi như bản 17/11 (`useTurn` bỏ).

## 1. `TicketApi`: ranh giới mock ↔ thật

```ts
// lib/api.ts
import type { TicketCreate, ClarificationAnswer, PlanDecision, ReportDecision,
  TicketView, QueryPlan, TicketStatus, HealthResponse } from "./contract";

export interface TicketApi {
  createTicket(body: TicketCreate): Promise<TicketView>;
  listTickets(status?: TicketStatus): Promise<TicketView[]>;
  getTicket(id: string): Promise<TicketView>;
  clarify(id: string, body: ClarificationAnswer): Promise<TicketView>;
  getPlan(id: string): Promise<QueryPlan>;                      // có thể ném 403 forbidden
  planDecision(id: string, body: PlanDecision): Promise<TicketView>;
  reportDecision(id: string, body: ReportDecision): Promise<TicketView>;
  health(): Promise<HealthResponse>;
}

export const api: TicketApi = process.env.NEXT_PUBLIC_USE_MOCK === "0" ? httpApi : mockApi;
```

```ts
// lib/api-error.ts
export class ApiRequestError extends Error {
  constructor(public status: number, public body: ApiError) { super(body.message); }
  get isForbiddenDomain() { return this.status === 403 && this.body.code === "forbidden"; }
  get isConflict() { return this.status === 409; }
}
```

- **`httpApi`**: `fetch("/api/v1/...")` (BFF gắn header). HTTP ≠ 2xx → đọc body `ApiError` → ném `ApiRequestError`. Timeout 60 s (`AbortSignal.timeout`).
- **`mockApi`**: gọi `lib/mock/engine.ts`, trễ `NEXT_PUBLIC_MOCK_LATENCY_MS`, ném `ApiRequestError` **giống hệt** backend (401 / 403 / 404 / 409 / 422).
  User hiện tại lấy từ `getDemoUser()` (sessionStorage → cookie).

## 2. TanStack Query

### Query

| Hook | Key | Gọi | Tùy chọn |
|---|---|---|---|
| `useTickets(status?)` | `["tickets", userId, status ?? "all"]` | `api.listTickets(status)` | `refetchInterval: NEXT_PUBLIC_POLL_MS` (10 s), `refetchIntervalInBackground: false` |
| `useTicket(id)` | `["ticket", userId, id]` | `api.getTicket(id)` | `refetchInterval: 10 s` khi status chưa kết thúc (để thấy người khác đổi ticket) |
| `usePlan(id, enabled)` | `["plan", userId, id]` | `api.getPlan(id)` | `retry: false` (403 không retry). `enabled` = đang ở A1, hoặc A2 cần lấy `denied_domains` / mở `ExecutedPlanPanel` |
| `useHealth()` | `["health"]` | `api.health()` | `refetchInterval: 60 s`; tùy chọn |

`userId` nằm trong key để đổi user không dùng nhầm cache (đổi user còn `queryClient.clear()`).

### Mutation

| Hook | Gọi | Thành công | Lỗi (mục 3) |
|---|---|---|---|
| `useCreateTicket()` | `api.createTicket` | `setQueryData(["ticket", u, id], view)`; invalidate `["tickets"]`; toast "Đã gửi ticket" | 422 → lỗi tại form |
| `useClarify(id)` | `api.clarify` | `setQueryData` + invalidate `["tickets"]` | 409 → toast + refetch; 422 → toast |
| `usePlanDecision(id)` | `api.planDecision` | `setQueryData(["ticket"…], view)`; `removeQueries(["plan", u, id])` (plan đổi revision / approved); invalidate `["tickets"]` | 403 → `ForbiddenPanel` · 409 → `StaleBanner` · 422 → highlight biến thể |
| `useReportDecision(id)` | `api.reportDecision` | như trên; toast "Đã gửi Manager" khi approve | 403 · 409 · 422 (`edited_summary` rỗng) |

Không optimistic update: mọi kết quả đến từ `TicketView` server trả về (request đồng bộ).
`GateSwitch` đọc `["ticket", u, id]` nên tự đổi màn (A1 → A2, A1 → banner `failed`, A2 → chỉ đọc) ngay khi `setQueryData`.

## 3. Xử lý lỗi trong mutation

```ts
// hooks/mutations.ts
function onGateError(e: unknown, ui: GateUi) {
  if (!(e instanceof ApiRequestError)) return toast.error("Đã có lỗi hệ thống");
  switch (e.status) {
    case 401: clearDemoUser(); return openUserSwitcher();
    case 403: if (e.isForbiddenDomain) { markForbidden(ticketId); return ui.showForbidden(e.body); }
              toast.error("Bạn không có quyền thực hiện thao tác này"); return goHomeForRole();
    case 404: return ui.showNotFound();
    case 409: return ui.setStale(true);                      // banner + Tải lại
    case 422: return e.body.code === "missing_variant_confirmation"   // mã do A chốt; fallback: luôn highlight biến thể chưa tick
                ? ui.highlightUnticked() : toast.error(e.body.message);
    default:  return toast.error(e.body.message ?? "Đã có lỗi hệ thống");
  }
}
```

| Mã | Màn | Hiển thị | State sau đó |
|---|---|---|---|
| `401` | Mọi | Mở `UserSwitcher` | Xóa user |
| `403 forbidden` | A1 / A2 | `ForbiddenPanel` thay panel Gate | Thêm id vào `forbiddenSet[userId]` → 🔒 ở `QueueItem` |
| `403` khác | Mọi | Toast, về màn mặc định của vai | — |
| `404` | M2, Gate | `EmptyState` "Không tìm thấy ticket" | — |
| `409` | M1 chip, A1, A2 | M1: toast + refetch · Gate: `StaleBanner`, nút disabled | `Tải lại` → `invalidate(["ticket"…], ["plan"…])`, `setStale(false)`, reset tick |
| `422` | M1 form, A1, A2 | Form: lỗi tại ô · A1: highlight thẻ biến thể chưa tick · khác: toast | Không đổi |
| `5xx` / `502` / timeout | Mọi | Toast `message`; giữ form / Gate nguyên trạng để bấm lại | Không đổi |

`forbiddenSet`: `Map<userId, Set<ticketId>>` trong module `lib/forbidden.ts` + `sessionStorage` (try/catch). Chỉ là gợi ý UI; ticket không đổi trạng thái.

## 4. Selector dùng chung (`lib/ticket-selectors.ts`, `lib/evidence.ts`)

```ts
export const screenFor = (role: Role, v: TicketView) =>
  role === "manager" ? (v.ticket.status === "published" ? "M2" : "M1")
                     : GATE_BY_STATUS[v.ticket.status] ?? "readonly";

export const variantQueries = (p: QueryPlan) => p.queries.filter(q => q.kind === "variant");
export const hasOp = (p: QueryPlan, op: Operation["op"]) => p.operations.some(o => o.op === op);

export const canApprovePlan = (v: TicketView, ticked: Set<string>) =>
  v.ticket.status === "awaiting_plan_approval" && !!v.plan &&
  (v.plan.status === "awaiting_approval" ||
   (v.plan.status === "awaiting_variant_approval" && variantQueries(v.plan).every(q => ticked.has(q.query_id))));

export const canApproveReport = (v: TicketView, summary: string) =>
  v.ticket.status === "awaiting_report_review" && !!v.draft_report && summary.trim().length > 0;

export const sortQueue = (xs: TicketView[]) => [...xs].sort((a, b) =>
  prio(b.ticket.priority) - prio(a.ticket.priority) || a.ticket.created_at.localeCompare(b.ticket.created_at));

// lib/evidence.ts
export const sortRows = (rows: EvidenceRow[]) => [...rows].sort((a, b) =>
  Number(!!b.flagged) - Number(!!a.flagged) || (b.reported_roas ?? -1) - (a.reported_roas ?? -1));
export const groupByPeriod = (rows: EvidenceRow[]) => Map<string, EvidenceRow[]>;
export const thresholdSentence = (t: Threshold) =>
  `Cao = Reported ROAS ≥ ${formatRoas(t.reported_roas_median)} (trung vị ${t.campaigns_with_spend} campaign có chi tiêu); ` +
  `Thấp = Reconciled ROAS < ${formatRoas(t.low_ratio)} × Reported ROAS.`;
export const parseDiff = (diff: string) => diff.split("\n").map(l =>
  ({ type: l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : "ctx", text: l.slice(1) }));
```

Viết test Vitest cho **mọi** selector trên: đây là nơi dễ sai nhất (nút Approve bật nhầm, cờ sắp sai, câu ngưỡng sai số).
Fixture lấy từ `lib/mock/data/scenarios/*.json`.

## 5. State UI cục bộ

| Màn | State | Reset khi |
|---|---|---|
| M1 | Form (`question`, `grain`, `period_hint`, `priority`), lỗi tại ô | Gửi thành công |
| A1 | `ticked: Set<string>`, `dialog`, `prefill`, `stale`, `highlightIds` | Đổi `ticket_id` hoặc `plan.revision` (`key={id + revision}` trên `PlanApprovalScreen`) |
| A2 | `summary`, `dirty`, `dialog`, `stale`, `onlyFlagged` | Đổi `ticket_id` hoặc `report_id`. Rời màn khi `dirty` → `confirm("Bỏ thay đổi lời diễn giải?")` |
| Hàng đợi | Bộ lọc chip | Lưu `localStorage` |

## 6. Mock engine (`lib/mock/engine.ts`)

Làm đúng luật trong [mocks/README.md](../frontend/contract/mocks/README.md#luật-của-mock-engine-weblibmockenginets). Bổ sung để khớp thiết kế app:

1. **Hàm thuần:** `buildPlan(scenarioId)`, `applyPlanPatch`, `applyDraftPatch`, `decidePlan(state, user, body)`, `decideReport(...)` nhận `now()` từ ngoài → test Vitest không cần timer.
2. **Bỏ dấu khi so khớp** `match`: `s.normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/đ/g, "d").toLowerCase()`.
3. **Quyền xem:** hàm `viewFor(user, ticket)` là chỗ **duy nhất** lọc field (manager → chỉ `ticket`, `published_report`, `error`; analyst thiếu quyền → `plan = draft_report = null`). Có test.
4. **Seed:** 8 ticket từ `seed-tickets.json`, dựng đồng bộ khi module load. `created_by = mgr_01` → `mgr_01` thấy cả 8 ở M1.
5. **Lưu trữ:** `Map<ticket_id, MockTicket>` + `audit: AuditEntry[]` ở module scope. Reload là reset.
6. **Dev panel** (chỉ khi mock): nút nổi góc phải dưới — đổi user, ép kịch bản cho ticket kế tiếp, "Giả lập Analyst khác vừa revise" (tăng revision của ticket đang mở → lần bấm sau gặp `409`), chỉnh latency, "Reset seed".
7. **Mock ↔ type:** test Vitest parse mọi JSON trong `lib/mock/data` và chạy qua engine tới trạng thái cuối, kiểm shape bằng type guard.
