# 02 · Kiến trúc ứng dụng

## 1. Cấu trúc thư mục

```
web/
├─ app/
│  ├─ layout.tsx                       # <html>, font, <Providers> (QueryClient, CurrentUser, Toaster)
│  ├─ globals.css                      # Tailwind v4 + @theme token
│  ├─ (app)/
│  │  ├─ layout.tsx                    # App Shell: <Sidebar> + <TopBar> + {children}
│  │  ├─ page.tsx                      # 01 Trang chủ → <ChatScreen sessionId={null} />
│  │  ├─ chat/[sessionId]/page.tsx     # 02/02b/03/04 → <ChatScreen sessionId={id} />
│  │  ├─ catalog/page.tsx              # 05 placeholder "Sắp ra mắt"
│  │  ├─ history/page.tsx              # 06 placeholder
│  │  ├─ admin/page.tsx                # 07 placeholder, redirect "/" nếu owned_domains = []
│  │  └─ not-found.tsx
│  └─ api/                             # BFF (chỉ dùng khi NEXT_PUBLIC_USE_MOCK=0)
│     ├─ _lib/proxy.ts                 # proxyJson(), proxyStream(), gắn X-Demo-User từ cookie
│     ├─ chat/route.ts                 # POST → FastAPI POST /chat
│     ├─ chat/resume/route.ts          # POST → FastAPI POST /chat/resume
│     ├─ conversations/route.ts        # GET
│     ├─ conversations/[id]/route.ts   # GET
│     ├─ domains/status/route.ts       # GET
│     └─ me/route.ts                   # GET
├─ components/                         # xem 04-components.md
│  ├─ shell/  chat/  ui/  common/
├─ hooks/
│  ├─ useTurn.ts                       # reducer lượt hỏi (05-state-va-du-lieu.md)
│  ├─ useCurrentUser.ts
│  ├─ useConversations.ts              # TanStack Query: list + 1 conversation
│  └─ useDomainStatus.ts
├─ lib/
│  ├─ contract.ts                      # = docs/frontend/contract/types.ts
│  ├─ api.ts                           # interface ChatApi + chọn mockApi | httpApi
│  ├─ http-api.ts                      # fetch /api/*, parse SSE, ném ApiRequestError
│  ├─ sse.ts                           # readSse(response, onEvent)
│  ├─ demo-users.ts                    # 3 user giả lập (từ mocks/users.json) + cookie demo_user
│  ├─ format.ts                        # số/ngày kiểu VN
│  ├─ copy.ts                          # nhãn tiếng Việt dùng lại (tiêu đề lỗi, nút…)
│  ├─ turn-selectors.ts                # isLocked(), runnableSubQueries(), canEdit()…
│  └─ mock/
│     ├─ engine.ts                     # luật trong docs/frontend/contract/mocks/README.md
│     ├─ mock-api.ts                   # implements ChatApi bằng engine
│     └─ data/                         # copy docs/frontend/contract/mocks/*
├─ scripts/sync-contract.mjs           # copy types.ts + mocks từ docs/ sang web/lib
└─ tests/                              # vitest + playwright
```

## 2. Route và màn hình

| Route | Màn | Render | Ghi chú |
|---|---|---|---|
| `/` | 01 | `ChatScreen` (client) với `sessionId = null` | Lời chào theo giờ, Composer lớn ở giữa |
| `/chat/[sessionId]` | 02 / 02b / 03 / 04 | `ChatScreen` (client) | Tải `Conversation`, render danh sách `Turn`, Composer dính dưới đáy |
| `/catalog` | 05 | Server | Placeholder. Nhận `?table=` để sau này mở sẵn bảng (thẻ nguồn ở 03 đã link tới) |
| `/history` | 06 | Server | Placeholder |
| `/admin` | 07 | Server + guard client | Chỉ hiện menu khi `owned_domains.length > 0` |

**Gửi câu hỏi đầu tiên từ `/`:** lúc này chưa có `session_id` (backend tạo). `ChatScreen` không chuyển trang ngay mà
render `Turn` tạm (optimistic) ngay trên `/`. Khi nhận được `turn.session_id` (event `turn`, hoặc response snapshot)
thì gọi `window.history.replaceState(null, "", "/chat/" + id)` để đổi URL **không remount**, rồi invalidate query
`conversations` để sidebar có mục mới. Nhờ vậy stepper không bị nháy khi đổi route.

**Mở lại hội thoại** (`/chat/[id]` từ sidebar): `useConversation(id)` tải `Conversation`. Nếu turn cuối có
`status = "awaiting_approval"`, 02b hiện lại (quyết định D2 trong state-machine).

## 3. Server và client component

| Loại | Component |
|---|---|
| Server | `app/layout.tsx`, `(app)/layout.tsx` (khung), các trang placeholder 05/06/07 |
| Client | `Providers`, `Sidebar` (cần user + conversations), `TopBar`, `ChatScreen` và mọi thứ bên trong, `UserSwitcher` |

Không fetch dữ liệu ở server component cho MVP. Lý do: mock chạy trong browser, nên dữ liệu chỉ có ở client.
Khi bỏ mock có thể chuyển `conversations` sang server fetch, nhưng chưa cần.

## 4. Providers

```tsx
// app/providers.tsx ("use client")
<QueryClientProvider client={queryClient}>      // staleTime 30s, retry 1, refetchOnWindowFocus false
  <CurrentUserProvider>                          // đọc cookie demo_user, mặc định "minh"
    <TooltipProvider delayDuration={300}>
      {children}
      <Toaster position="top-right" />
    </TooltipProvider>
  </CurrentUserProvider>
</QueryClientProvider>
```

Đổi user ở `UserSwitcher` thì: ghi cookie `demo_user`, `queryClient.clear()`, `router.push("/")`.
Mock và BFF cùng đọc cookie này nên hai chế độ giống nhau.

## 5. BFF (route handler)

```ts
// app/api/_lib/proxy.ts (server)
export async function proxy(req: NextRequest, path: string) {
  const user = req.cookies.get("demo_user")?.value ?? "minh";
  const wantsStream = req.headers.get("accept")?.includes("text/event-stream");
  const upstream = await fetch(`${process.env.BACKEND_URL}${path}`, {
    method: req.method,
    headers: {
      "content-type": "application/json",
      accept: wantsStream ? "text/event-stream" : "application/json",
      "x-demo-user": user,
    },
    body: req.method === "GET" ? undefined : await req.text(),
    cache: "no-store",
  });
  // SSE: trả thẳng body stream, không buffer
  return new Response(upstream.body, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
  });
}
```

- Route handler đặt `export const dynamic = "force-dynamic"`. Route SSE đặt thêm `export const runtime = "nodejs"`.
- **Không đổi mã HTTP.** 409/422 từ FastAPI đi nguyên về client để `httpApi` ném `ApiRequestError`.
- Backend không trả lời được (network error) thì BFF trả 502 với `ApiError { code: "internal" }`.

## 6. Luồng dữ liệu một lượt hỏi

```mermaid
sequenceDiagram
    participant C as Composer
    participant H as useTurn
    participant A as ChatApi (mock | http)
    participant V as TurnView

    C->>H: send(message, domains)
    H->>H: SEND_START → turn tạm, status=processing, 7 bước pending
    H->>A: send(req, onEvent)
    loop event step (SSE hoặc timer của mock)
        A-->>H: STEP → cập nhật steps[i]
        H-->>V: re-render stepper
    end
    A-->>H: TURN (awaiting_approval | error | done)
    H-->>V: 02b / 04 / 03
    V->>H: approve | edit(feedback) | reject
    H->>A: resume({plan_id, plan_version, action, feedback})
    A-->>H: STEP… rồi TURN (running → done | error | cancelled)
```

Chi tiết reducer, xử lý lỗi HTTP và SSE ở [05-state-va-du-lieu.md](05-state-va-du-lieu.md).
