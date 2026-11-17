# 05 · State và lớp dữ liệu

## 1. `ChatApi`: ranh giới mock ↔ thật

```ts
// lib/api.ts
import type { AgentEvent, ChatRequest, Conversation, ConversationSummary,
  DomainStatus, ResumeRequest, Turn, User, ApiErrorCode } from "./contract";

export interface ChatApi {
  me(): Promise<User>;
  domainsStatus(): Promise<DomainStatus[]>;
  conversations(): Promise<ConversationSummary[]>;
  conversation(sessionId: string): Promise<Conversation>;
  /** Gọi onEvent cho từng event `step`, resolve bằng Turn cuối (cũng là event `turn`). */
  send(req: ChatRequest, onEvent: (e: AgentEvent) => void, signal?: AbortSignal): Promise<Turn>;
  resume(req: ResumeRequest, onEvent: (e: AgentEvent) => void, signal?: AbortSignal): Promise<Turn>;
}

export class ApiRequestError extends Error {
  constructor(public status: number, public code: ApiErrorCode, message: string) { super(message); }
}

export const api: ChatApi =
  process.env.NEXT_PUBLIC_USE_MOCK === "0" ? httpApi : mockApi;
```

- **`httpApi`**: `fetch("/api/...")`. HTTP ≠ 2xx → đọc `ApiError` → ném `ApiRequestError`.
  Chế độ snapshot: gọi `onEvent({type:"turn", turn})` một lần rồi resolve.
  Chế độ SSE (`NEXT_PUBLIC_STREAM=1`): đọc stream bằng `readSse()`, resolve khi gặp event `turn`.
- **`mockApi`**: dùng `lib/mock/engine.ts`, phát event `step` bằng `setTimeout` (`NEXT_PUBLIC_MOCK_STEP_MS`),
  ném `ApiRequestError` giống hệt backend (409 `plan_stale`, 422 `edit_limit_reached`…).

### Đọc SSE từ POST

`EventSource` chỉ hỗ trợ GET, nên đọc thủ công:

```ts
// lib/sse.ts
export async function readSse(res: Response, onEvent: (e: AgentEvent) => void): Promise<Turn> {
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "", last: Turn | null = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i); buf = buf.slice(i + 2);
      const data = block.split("\n").filter(l => l.startsWith("data:")).map(l => l.slice(5).trim()).join("\n");
      if (!data) continue;
      const evt = JSON.parse(data) as AgentEvent;
      onEvent(evt);
      if (evt.type === "turn") last = evt.turn;
    }
  }
  if (!last) throw new ApiRequestError(500, "internal", "Stream kết thúc mà không có event turn");
  return last;
}
```

## 2. `useTurn`: reducer của trang hội thoại

Quản lý **danh sách turn của 1 session** (không chỉ 1 turn) vì trang hội thoại hiện nhiều turn.

```ts
// hooks/useTurn.ts
type ChatState = {
  sessionId: string | null;
  turns: Turn[];
  inFlight: null | { kind: "send" | "resume"; turnId: string };
  stale: Record<string, true>;              // turn_id gặp 409 plan_stale → hiện PlanStaleNotice
};

type ChatAction =
  | { type: "LOAD"; conversation: Conversation }
  | { type: "SEND_START"; tempTurn: Turn }                    // turn tạm: id "tmp_…", status processing, 7 bước pending
  | { type: "RESUME_START"; turnId: string; action: PlanAction; feedback?: string }
  | { type: "STEP"; turnId: string; step: Step }
  | { type: "TURN"; turn: Turn }                              // thay toàn bộ turn (snapshot)
  | { type: "REQUEST_DONE" }
  | { type: "PLAN_STALE"; turnId: string };
```

Luật chính của reducer:

| Action | Xử lý |
|---|---|
| `SEND_START` | Thêm `tempTurn` vào cuối, `inFlight = {send, tmp id}` |
| `STEP` | Tìm turn theo `turnId`; **nếu không thấy và turn cuối có id `tmp_…` thì gán vào turn cuối** (event step đầu tiên của SSE đã có `turn_id` thật). Thay `steps[i]` có cùng `step.id` |
| `TURN` | Thay turn có cùng `turn_id`, hoặc thay turn `tmp_…` cuối cùng. Cập nhật `sessionId` nếu đang `null` |
| `RESUME_START` | Đặt `status`: `approve` → `running`, `edit` → `processing` (bước 1–4 về `pending`), `reject` → giữ nguyên chờ server. Đây là optimistic, `TURN` sau đó sẽ ghi đè |
| `PLAN_STALE` | `stale[turnId] = true` |

Hàm hook trả ra:

```ts
function useTurn(sessionId: string | null): {
  state: ChatState;
  locked: boolean;          // turn cuối ∈ {processing, awaiting_approval, running} hoặc inFlight (D1)
  send(message: string, domains: DomainId[]): Promise<void>;
  actionsFor(turn: Turn): TurnActions;   // approve / edit / reject / ask / retry
}
```

- `send` → `SEND_START` → `api.send(...)` với `onEvent` dispatch `STEP`/`TURN` → khi xong: nếu URL đang là `/` thì
  `history.replaceState` sang `/chat/{session_id}`, rồi `queryClient.invalidateQueries(["conversations"])`.
- `approve/edit/reject` → `RESUME_START` → `api.resume({session_id, turn_id, plan_id, plan_version, action, feedback})`.
- `ask(prompt)` = `send(prompt, domains hiện tại)`. `retry()` = `send(turn.question, turn.domains)`.
- Hủy request khi rời trang: `AbortController` trong `useEffect` cleanup. **Không** hủy turn ở backend (kế hoạch vẫn chờ duyệt, D2).

### Xử lý lỗi HTTP (`ApiRequestError`)

| `code` | Xử lý trong `useTurn` | UI |
|---|---|---|
| `plan_stale` (409) | `PLAN_STALE` | `PlanStaleNotice` thay `PlanReview`, nút [Hỏi lại] |
| `turn_not_awaiting` (409) | Tải lại `conversation(sessionId)` → `LOAD` | Toast "Kế hoạch đã được xử lý ở nơi khác" |
| `edit_limit_reached` (422) | Không đổi state | Nút Sửa disabled, toast |
| `validation` (422) | Không đổi state, gỡ turn tạm nếu là `send` | Toast lỗi |
| `unauthorized` (401) | Xóa cookie `demo_user` | Toast + về `/` |
| `internal` (500/502) / lỗi mạng | `send`: biến turn tạm thành `status: "error"`, `error: {kind:"internal"}`. `resume`: giữ 02b | `ErrorCard internal` + [Thử lại], hoặc toast khi resume |

Lỗi **nghiệp vụ** (forbidden, too_broad…) không phải exception: chúng đến trong `Turn.status = "error"` với HTTP 200.

## 3. Selector dùng chung (`lib/turn-selectors.ts`)

```ts
export const isLocked = (t?: Turn) => !!t && ["processing", "awaiting_approval", "running"].includes(t.status);
export const canEdit = (t: Turn) => t.edits_used < MAX_PLAN_EDITS;
export const blockedSubQueries = (p: QueryPlan) => p.sub_queries.filter(q => q.blocked);
export const willJoin = (p: QueryPlan) =>
  !!p.join && new Set(runnableSubQueries(p).map(q => q.domain)).size >= 2;
export const approveLabel = (p: QueryPlan) => {
  const b = blockedSubQueries(p).length;
  return b === 0 ? "Approve — chạy truy vấn"
                 : `Chỉ chạy phần được phép (${p.sub_queries.length - b}/${p.sub_queries.length})`;
};
```

Viết test Vitest cho từng selector, vì đây là chỗ dễ sai nhất của ADR-002.

## 4. TanStack Query

| Hook | Key | Gọi | Invalidate khi |
|---|---|---|---|
| `useCurrentUser` | `["me", demoUser]` | `api.me()` | Đổi user |
| `useConversations` | `["conversations", demoUser]` | `api.conversations()` | Sau `send`, sau `resume` (đổi `last_status` → badge) |
| `useConversation(id)` | `["conversation", id]` | `api.conversation(id)` | Chỉ dùng để `LOAD` lần đầu. Sau đó `useTurn` là nguồn sự thật |
| `useDomainStatus` | `["domains-status"]` | `api.domainsStatus()` | `refetchInterval: 60_000` |

## 5. Mock engine (`lib/mock/engine.ts`)

Làm đúng luật trong [mocks/README.md](../frontend/contract/mocks/README.md#luật-của-mock-engine-weblibmockenginets). Bổ sung để khớp thiết kế app:

1. **Seed:** khi khởi động, dựng 3 `Conversation` đầy đủ từ `seed-conversations.json`. Mỗi seed chạy đồng bộ (không timer)
   kịch bản `scenario` tới `final_status`: `done` → đủ 7 bước + `answer`, `awaiting_approval` → bước 1–4 + `plan`,
   `error` → theo `fails_at`. Chỉ gán seed cho user **minh** (user khác thấy "Gần đây" rỗng), để Lan không thấy hội thoại liên domain.
2. **User hiện tại:** đọc cookie `demo_user`, lấy `allowed_domains` từ `demo-users.ts`.
3. **Kịch bản RBAC tự động** (`partial-precheck`, `forbidden-precheck`) áp sau khi đã chọn kịch bản, theo ADR-002.
4. **Lưu trữ:** `Map<sessionId, Conversation>` ở module scope. Reload trang là mất (giống MemorySaver), seed dựng lại.
5. **Dev panel** (chỉ khi `NEXT_PUBLIC_USE_MOCK=1`): nút nổi góc phải dưới, chọn user, ép kịch bản cho câu hỏi kế tiếp,
   nút "Giả lập mất state" (lần resume kế tiếp trả 409 `plan_stale`), chỉnh tốc độ bước.
6. **Hàm thuần:** tách `runSteps(turn, from, to, scenario)` thành hàm thuần (nhận `now()` từ ngoài) để test Vitest không cần timer.
