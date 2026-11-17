# 01 · Stack và quy ước code

## 1. Stack

| Hạng mục | Chọn | Ghi chú |
|---|---|---|
| Framework | **Next.js 15 (App Router)**, React 19, TypeScript `strict` | Thư mục `web/` ở gốc repo |
| Style | **Tailwind CSS v4** (`@theme` trong `app/globals.css`) | Token ở [03-design-system.md](03-design-system.md) |
| Primitive UI | **shadcn/ui** (Radix): Button, DropdownMenu, Tooltip, Tabs, Collapsible, Textarea, Badge, Skeleton, Sonner (toast) | Chỉ `add` component nào dùng tới |
| Icon | **lucide-react** | Icon màn 01 trên Figma là bộ lucide (`MessageSquare`, `LayoutGrid`, `History`, `Sparkles`, `Database`, `Send`) |
| Biểu đồ | **Recharts** | Chỉ cần `BarChart` (grouped) và `LineChart` theo `ChartSpec` |
| Fetch GET | **TanStack Query v5** | `me`, `conversations`, `conversation`, `domains/status` |
| State lượt hỏi | `useReducer` trong `hooks/useTurn.ts` | Không thêm thư viện state |
| Markdown | `react-markdown` (không bật HTML thô) | `answer.text`, `error.message` là markdown ngắn |
| Font | **Be Vietnam Pro** qua `next/font/google` | Dấu tiếng Việt đẹp, dáng geometric gần màn 01. **Cần đối chiếu lại với Figma** |
| Test | **Vitest** (reducer, mock engine, format), **Playwright** (10 kịch bản E2E, nếu kịp) | |
| Lint/format | ESLint (config Next) + Prettier | `npm run lint` chạy trong CI |

Khởi tạo:

```bash
npx create-next-app@latest web --ts --tailwind --app --no-src-dir --import-alias "@/*" --eslint
cd web
npx shadcn@latest init
npx shadcn@latest add button dropdown-menu tooltip tabs collapsible textarea badge skeleton sonner
npm i @tanstack/react-query recharts lucide-react react-markdown
npm i -D vitest @testing-library/react @testing-library/jest-dom jsdom prettier
```

## 2. Biến môi trường

| Biến | Phạm vi | Mặc định | Ý nghĩa |
|---|---|---|---|
| `NEXT_PUBLIC_USE_MOCK` | client | `1` | `1` = `mockApi` trong browser, `0` = gọi `/api/*` |
| `NEXT_PUBLIC_STREAM` | client | `0` | `1` = gửi `Accept: text/event-stream` (SSE), `0` = snapshot JSON |
| `BACKEND_URL` | server | `http://localhost:8000` | Route handler BFF proxy sang FastAPI |
| `NEXT_PUBLIC_MOCK_STEP_MS` | client | `600` | Thời gian mỗi bước của mock engine |

File `web/.env.example` liệt kê đủ 4 biến. Không commit `.env.local`.

## 3. Quy ước

- **Hợp đồng:** `web/lib/contract.ts` là **bản copy nguyên văn** của [types.ts](../frontend/contract/types.ts).
  Không sửa tay trong `web/`. Muốn đổi thì sửa `docs/frontend/contract/types.ts` trước rồi copy lại
  (có script `npm run sync:contract`).
- **Tên file:** component `PascalCase.tsx`, hook `useXxx.ts`, còn lại `kebab-case.ts`. Mỗi component 1 file.
- **Server vs client:** mặc định là server component. Chỉ đặt `"use client"` ở component có state, event hoặc hook
  (chi tiết ở [02-kien-truc-app.md mục 3](02-kien-truc-app.md#3-server-và-client-component)).
- **Không gọi `fetch` trong component.** Mọi I/O đi qua `lib/api.ts` (lượt hỏi) hoặc hook TanStack Query trong `hooks/`.
- **Không tự format số trong component.** Dùng `lib/format.ts` (`formatNumber(1047.1) → "1.047,1"`, `formatDateTime`).
  Riêng `Highlight.value` backend đã format sẵn, hiển thị nguyên văn.
- **Domain:** luôn lấy nhãn và engine từ `DOMAINS[domainId]` trong contract, màu từ token `--color-domain-*`.
  Không viết cứng "Bán ô tô" trong component.
- **Accessibility:** mọi nút chỉ có icon phải có `aria-label`. Stepper dùng `aria-live="polite"`.
  Card lỗi dùng `role="alert"` (trừ `clarify`, dùng `role="status"`).
- **Commit:** Conventional Commits (`feat(web): …`, `fix(web): …`). Không bỏ qua hook (`--no-verify`).
