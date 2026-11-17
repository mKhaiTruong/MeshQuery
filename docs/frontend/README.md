# Frontend: tiền xử lý trước khi code Next.js

Toàn bộ quyết định và hợp đồng cần có **trước** khi dựng Next.js. Đọc theo thứ tự:

| # | File | Trả lời câu hỏi |
|---|---|---|
| 0 | [ADR-001](adr/001-hitl-plan-review.md), [ADR-002](adr/002-rbac-precheck-before-plan-review.md) | HITL là gì? Kiểm tra quyền ở đâu? |
| 1 | [state-machine.md](state-machine.md) | Một lượt hỏi có những trạng thái nào, UI hiển thị gì ở từng trạng thái? |
| 2 | [api-contract.md](api-contract.md) + [contract/types.ts](contract/types.ts) | Frontend và backend trao đổi dữ liệu gì, qua endpoint nào? |
| 3 | [mvp-wireframes.md](mvp-wireframes.md) | 02b / 03 / 04 trông thế nào? Hôm nay làm gì, để sau những gì? |
| 4 | [contract/mocks/](contract/mocks/) | Dữ liệu giả + luật mock engine để test HITL không cần backend |
| 5 | [../nextjs-design/](../nextjs-design/README.md) | **Thiết kế app Next.js**: stack, route, design system, component, state, kế hoạch triển khai (lịch mới thay mục "Kế hoạch 2 ngày" dưới đây) |

## Kế hoạch 2 ngày

**16/11: Next.js + mock HITL**
1. `npx create-next-app@latest web --ts --tailwind --app --no-src-dir --import-alias "@/*"`
2. Copy `contract/types.ts` → `web/lib/contract.ts`, copy `contract/mocks/` → `web/lib/mock/data/`.
3. Viết `web/lib/mock/engine.ts` theo luật trong [mocks/README.md](contract/mocks/README.md).
4. Dựng App Shell → 01 → `useTurn` (reducer theo state machine) → 02 / 02b → 03 → 04.
5. Tự test đủ 10 kịch bản + mở lại hội thoại đang chờ duyệt (seed `s_seed_02`).

**17/11: Backend + tích hợp**
1. Backend làm theo mục 3 của [api-contract.md](api-contract.md) (Pydantic khớp `types.ts`).
2. Frontend đổi `NEXT_PUBLIC_USE_MOCK=0`, nghĩa là `lib/api.ts` gọi `/api/*` (Next.js route handler proxy sang FastAPI).
3. Chạy lại đủ 10 kịch bản trên backend thật.

## Cấu trúc Next.js (cập nhật theo các quyết định)

```
web/
├─ app/
│  ├─ layout.tsx
│  ├─ (app)/
│  │  ├─ layout.tsx                 # App Shell: Sidebar + TopBar
│  │  ├─ page.tsx                   # 01 Trang chủ
│  │  ├─ chat/[sessionId]/page.tsx  # 02 / 02b / 03 / 04 theo Turn.status
│  │  ├─ catalog/page.tsx           # 05 placeholder
│  │  ├─ history/page.tsx           # 06 placeholder
│  │  └─ admin/page.tsx             # 07 placeholder (chỉ hiện nếu owned_domains ≠ [])
│  └─ api/                          # BFF: dùng thật từ 17/11
│     ├─ chat/route.ts              # → FastAPI POST /chat
│     ├─ chat/resume/route.ts       # → FastAPI POST /chat/resume
│     ├─ conversations/route.ts
│     └─ me/route.ts
├─ components/
│  ├─ shell/     Sidebar, RecentList (+badge Chờ duyệt), DataSourceStatus, UserSwitcher, TopBar
│  ├─ chat/      Composer, DomainSelect (🔒), Greeting, TurnView (switch theo status)
│  │  ├─ progress/  AgentStepper
│  │  ├─ plan/      PlanReview, SubQueryCard (+ trạng thái ⛔ blocked), JoinKeyBadge, BudgetBar, EditFeedbackForm
│  │  ├─ answer/    AnswerCard, HighlightTiles, ResultChart, ResultTable, SourceChips,
│  │  │             MetricDefinitions, SqlBlock, FeedbackBar, ExportCsvButton
│  │  └─ error/     ErrorCard (khung) + 1 component nhỏ cho mỗi ErrorKind, RawResultTabs
│  └─ ui/        Button, Badge, Chip, Collapsible…
├─ lib/
│  ├─ contract.ts                   # = docs/frontend/contract/types.ts
│  ├─ api.ts                        # interface ChatApi { send, resume, … } → mockApi | httpApi
│  ├─ mock/engine.ts, mock/data/    # chỉ dùng khi NEXT_PUBLIC_USE_MOCK=1
│  └─ format.ts                     # số kiểu VN (1.047,1), ngày giờ
└─ hooks/
   ├─ useTurn.ts                    # reducer: event step | turn, gọi send/resume
   └─ useCurrentUser.ts
```

Điểm mấu chốt để ngày 17/11 không phải sửa component: **component chỉ biết `Turn`**. Mọi khác biệt mock/thật nằm trong `lib/api.ts`.
