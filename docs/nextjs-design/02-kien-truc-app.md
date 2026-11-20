# 02 · Kiến trúc ứng dụng

## 1. Cấu trúc thư mục

```
web/
├─ app/
│  ├─ layout.tsx                        # <html>, font, <Providers> (QueryClient, DemoUser, Toaster)
│  ├─ globals.css                       # Tailwind v4 + @theme token
│  ├─ page.tsx                          # "/" → redirect theo vai (client): manager → /tickets, analyst → /queue
│  ├─ (app)/
│  │  ├─ layout.tsx                     # App shell: <TopBar> + {children}
│  │  ├─ tickets/
│  │  │  ├─ page.tsx                    # M1 — Manager: form + "Ticket của tôi"
│  │  │  └─ [ticketId]/page.tsx         # M2 — PublishedReport (status ≠ published → về /tickets)
│  │  ├─ queue/
│  │  │  ├─ layout.tsx                  # Analyst 2 cột: <QueuePanel> trái + {children} phải
│  │  │  ├─ page.tsx                    # Panel phải trống: "Chọn một ticket bên trái để duyệt"
│  │  │  └─ [ticketId]/page.tsx         # A1 | A2 | chỉ đọc — chọn theo ticket.status (GateSwitch)
│  │  └─ not-found.tsx
│  ├─ dev/gallery/page.tsx              # Chỉ khi NEXT_PUBLIC_USE_MOCK=1: mọi trạng thái của mọi màn cạnh nhau
│  └─ api/                              # BFF (chỉ dùng khi NEXT_PUBLIC_USE_MOCK=0)
│     ├─ _lib/proxy.ts                  # proxy(req, path): gắn X-Role/X-User từ cookie demo_user
│     ├─ v1/[...path]/route.ts          # GET/POST mọi /api/v1/* → FastAPI /api/v1/*
│     └─ health/route.ts                # GET → FastAPI /health
├─ components/                          # xem 04-components.md
│  ├─ shell/  manager/  analyst/  report/  ui/
├─ hooks/
│  ├─ useDemoUser.tsx                   # context user giả lập + đổi user
│  ├─ tickets.ts                        # useTickets, useTicket, usePlan
│  └─ mutations.ts                      # useCreateTicket, useClarify, usePlanDecision, useReportDecision
├─ lib/
│  ├─ contract.ts                       # = docs/frontend/contract/types.ts (sync, không sửa tay)
│  ├─ api.ts                            # interface TicketApi + chọn mockApi | httpApi
│  ├─ http-api.ts                       # fetch /api/v1/*, ném ApiRequestError
│  ├─ api-error.ts                      # class ApiRequestError
│  ├─ demo-users.ts                     # đọc mock/data/users.json + cookie demo_user
│  ├─ ticket-selectors.ts               # screenFor, canApprovePlan, variantQueries, sortQueue…
│  ├─ evidence.ts                       # sortRows, thresholdSentence, groupByPeriod, parseDiff
│  ├─ format.ts                         # số / tiền / ROAS / ngày kiểu VN
│  ├─ copy.ts                           # nhãn badge, tiêu đề banner lỗi, nút
│  └─ mock/
│     ├─ engine.ts                      # luật trong docs/frontend/contract/mocks/README.md
│     ├─ mock-api.ts                    # implements TicketApi bằng engine
│     └─ data/                          # copy docs/frontend/contract/mocks/* (sync)
├─ scripts/sync-contract.mjs            # copy types.ts + mocks từ docs/ (giữ nguyên script hiện có)
└─ tests/                               # vitest (+ playwright nếu kịp)
```

## 2. Route và màn hình

| Route | Vai | Màn | Ghi chú |
|---|---|---|---|
| `/` | — | — | Redirect theo `user.role`. Chưa chọn user → mở menu chọn user |
| `/tickets` | manager | **M1** | Form gửi ticket + danh sách `GET /tickets` (server chỉ trả ticket của `X-User`). Chip clarification nằm trong dòng ticket |
| `/tickets/[ticketId]` | manager | **M2** | `GET /tickets/{id}` → `published_report`. Status khác `published` → `router.replace("/tickets")`. `404` → "Không tìm thấy ticket" |
| `/queue` | analyst | Hàng đợi + panel trống | `QueuePanel` ở `queue/layout.tsx` nên **không remount** khi đổi ticket |
| `/queue/[ticketId]` | analyst | **A1** / **A2** / chỉ đọc | `GateSwitch` đọc `ticket.status`: `awaiting_plan_approval` / `failed` → A1 · `awaiting_report_review` → A2 · khác → `ReadonlyTicket` |
| `/dev/gallery` | — | Tất cả | Render từng màn bằng fixture từ `lib/mock/data`, để review UI nhanh |

**Guard vai** (client, trong `(app)/layout.tsx`): user `manager` vào `/queue/*` → `/tickets`; `analyst` vào `/tickets/*` → `/queue`.
Đây chỉ là tiện ích UI — quyền thật do backend (`403` sai role, `404` ticket người khác).

Màn target (T1 Catalog, T2 Lịch sử, T3 Quản trị domain) **không có route** trong MVP.

## 3. Luồng chính UC03 qua route

```mermaid
sequenceDiagram
    actor M as mgr_01 (tab 1)
    actor A as ana_all (tab 2)
    participant UI as Next.js
    participant API as TicketApi (mock | http)

    M->>UI: /tickets · Gửi ticket
    UI->>API: createTicket()
    API-->>UI: TicketView (awaiting_plan_approval)
    UI-->>M: dòng mới đầu danh sách, badge "Chờ duyệt kế hoạch"
    Note over A,UI: polling 10 s → ticket mới vào hàng đợi
    A->>UI: /queue/{id}
    UI->>API: getTicket(id) + getPlan(id)
    API-->>UI: QueryPlan (2 Mẫu)
    UI-->>A: A1
    A->>UI: Approve & chạy
    UI->>API: planDecision({approve, revision: 1})
    API-->>UI: TicketView (awaiting_report_review + draft_report)
    UI-->>A: GateSwitch → A2 (cùng URL)
    A->>UI: Approve & gửi
    UI->>API: reportDecision({approve, revision: 1})
    API-->>UI: TicketView (published)
    Note over M,UI: polling → badge "Đã có kết quả"
    M->>UI: /tickets/{id}
    UI-->>M: M2
```

Demo 2 vai trên 1 máy: mở 2 tab. Cookie `demo_user` dùng chung giữa các tab → **mock** đọc user từ `sessionStorage` (mỗi tab 1 user), fallback cookie.
Ở chế độ thật (BFF), dùng 2 trình duyệt / 1 tab ẩn danh, hoặc đổi user bằng menu.

## 4. Server và client component

| Loại | Component |
|---|---|
| Server | `app/layout.tsx`, `(app)/layout.tsx` (khung), `queue/page.tsx` (panel trống), `not-found.tsx` |
| Client | `Providers`, `TopBar` (+ `UserSwitcher`), mọi màn M1 / M2 / A1 / A2, `QueuePanel` |

Không fetch ở server component: mock chạy trong browser, header giả lập nằm ở client.

## 5. Providers

```tsx
// app/providers.tsx ("use client")
<QueryClientProvider client={queryClient}>   // staleTime 5s, retry: (n, e) => !(e instanceof ApiRequestError) && n < 1, refetchOnWindowFocus true
  <DemoUserProvider>                          // user từ sessionStorage → cookie demo_user; null = chưa chọn
    {children}
    <Toaster position="top-right" />
  </DemoUserProvider>
</QueryClientProvider>
```

Đổi user ở `UserSwitcher`: ghi `sessionStorage` + cookie `demo_user`, `queryClient.clear()`, `router.push("/")` (redirect theo vai).

## 6. BFF (route handler)

```ts
// app/api/_lib/proxy.ts (server)
import users from "@/lib/mock/data/users.json";

export async function proxy(req: NextRequest, path: string) {
  const id = req.cookies.get("demo_user")?.value;
  const user = users.find((u) => u.id === id);
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (user) { headers["x-role"] = user.role; headers["x-user"] = user.id; }   // không có → backend trả 401

  try {
    const upstream = await fetch(`${process.env.BACKEND_URL}${path}${req.nextUrl.search}`, {
      method: req.method,
      headers,
      body: req.method === "GET" ? undefined : await req.text(),
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
    return new Response(upstream.body, {
      status: upstream.status,                                               // giữ nguyên 401/403/404/409/422
      headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ code: "bad_gateway", message: "Không kết nối được backend" }, { status: 502 });
  }
}

// app/api/v1/[...path]/route.ts
export const dynamic = "force-dynamic";
const handler = (req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) =>
  params.then((p) => proxy(req, `/api/v1/${p.path.join("/")}`));
export { handler as GET, handler as POST };
```

- **Không đổi mã HTTP, không đổi body.** `httpApi` tự ném `ApiRequestError`.
- Ở chế độ BFF, cookie là nguồn user (route handler không đọc được `sessionStorage`) → 1 tab = 1 user.

## 7. Một hành động = 1 mutation

```mermaid
sequenceDiagram
    participant C as Component (A1)
    participant M as usePlanDecision
    participant A as TicketApi
    participant QC as QueryClient

    C->>M: mutate({action: approve, revision, confirmed_variants})
    M-->>C: isPending → khóa nút, spinner
    M->>A: planDecision(id, body)
    alt 200
        A-->>M: TicketView
        M->>QC: setQueryData(["ticket", id]) + invalidate ["tickets"], ["plan", id]
        QC-->>C: re-render → GateSwitch đổi sang A2 / banner failed
    else 403 / 409 / 422
        A-->>M: ApiRequestError
        M-->>C: onError → banner (403, 409) / highlight (422)
    end
```

Chi tiết hook, key, xử lý lỗi ở [05-state-va-du-lieu.md](05-state-va-du-lieu.md).
