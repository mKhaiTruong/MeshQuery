# 01 · Stack và quy ước code

## 1. Stack

| Hạng mục | Chọn | Ghi chú |
|---|---|---|
| Framework | **Next.js 15 (App Router)**, React 19, TypeScript `strict` | Thư mục `web/` ở gốc repo (đã có) |
| Style | **Tailwind CSS v4** (`@theme` trong `app/globals.css`) | Token ở [03-design-system.md](03-design-system.md) |
| Primitive UI | Tự viết trong `components/ui/` (Button, Badge, Chip, Collapsible, Dialog, Tooltip, Textarea, Skeleton) | Nếu Dialog / Tooltip tự viết khó đạt accessibility → `npx shadcn@latest add dialog tooltip` |
| Icon | **lucide-react** (đã cài) | `Ticket`, `ListChecks`, `ShieldX`, `Flag`, `GitCompare`, `Lock`, `RefreshCw`, `AlertTriangle` |
| Fetch + cache | **TanStack Query v5** (đã cài) | Query + mutation cho mọi endpoint `/tickets*` |
| Biểu đồ | **Recharts** (đã cài) | Chỉ 1 biểu đồ: thanh ngang cặp đôi Reported vs Reconciled ROAS ở M2 (MVP3) |
| Diff SQL | Tự render từ `diff_from_template` (unified diff: dòng `+` / `-` / ` `) | Không cần thư viện diff, backend đã sinh sẵn |
| SQL hiển thị | `<pre>` + format nhẹ (xuống dòng trước `FROM`, `WHERE`, `GROUP BY`, `JOIN`) | Không cần highlighter cho MVP |
| Markdown | Bỏ `react-markdown` | `summary_text`, `error.message` là văn bản thuần (contract) |
| Font | **Be Vietnam Pro** qua `next/font/google` | Giữ từ bản 17/11 |
| Test | **Vitest** (selector, format, mock engine), **Playwright** (luồng 2 vai, nếu kịp) | Cần `npm i -D vitest` |
| Lint / format | ESLint (config Next) + Prettier | `npm run lint`, `npm run typecheck` trong CI |

Gỡ / thêm so với `web/package.json` hiện tại:

```bash
cd web
npm uninstall react-markdown
npm i -D vitest @testing-library/react @testing-library/jest-dom jsdom prettier
```

## 2. Biến môi trường

| Biến | Phạm vi | Mặc định | Ý nghĩa |
|---|---|---|---|
| `NEXT_PUBLIC_USE_MOCK` | client | `1` | `1` = `mockApi` trong browser · `0` = gọi `/api/v1/*` qua BFF |
| `NEXT_PUBLIC_MOCK_LATENCY_MS` | client | `800` | Độ trễ giả của mock cho request đồng bộ (thấy spinner) |
| `NEXT_PUBLIC_POLL_MS` | client | `10000` | Chu kỳ polling `GET /tickets` |
| `BACKEND_URL` | server | `http://localhost:8000` | BFF proxy sang FastAPI |

Bỏ so với bản 17/11: `NEXT_PUBLIC_STREAM` (không SSE), `NEXT_PUBLIC_MOCK_STEP_MS` (không stepper).
File `web/.env.example` liệt kê đủ 4 biến. Không commit `.env.local`.

## 3. Quy ước

- **Hợp đồng:** `web/lib/contract.ts` là **bản copy nguyên văn** của [types.ts](../frontend/contract/types.ts), copy bằng `npm run sync:contract`
  (copy cả mock sang `web/lib/mock/data/`). Không sửa tay trong `web/`. Thứ tự đổi: `api_contract.md` → `types.ts` → sync.
- **Tên file:** component `PascalCase.tsx`, hook `useXxx.ts`, còn lại `kebab-case.ts`. Mỗi component 1 file.
- **Thư mục component theo màn:** `components/manager/` (M1, M2), `components/analyst/` (hàng đợi, A1, A2), `components/report/` (bảng ROAS, ngưỡng, so sánh — dùng chung A2 và M2), `components/shell/`, `components/ui/`.
- **Server vs client:** mặc định server component; `"use client"` chỉ ở component có state / event / hook ([02 mục 4](02-kien-truc-app.md#4-server-và-client-component)).
- **Không gọi `fetch` trong component.** Mọi I/O qua `lib/api.ts` và hook trong `hooks/`.
- **Không tự format số trong component.** Dùng `lib/format.ts`:
  `formatMoneyM(650000000) → "650"` (triệu), `formatMoneyFull(650000000) → "650.000.000 ₫"`, `formatRoas(6.5) → "6,5"`, `formatRoas(null) → "—"`,
  `formatInt(58210) → "58.210"`, `formatDateTime(iso) → "09:12 21/11"`.
- **Domain:** nhãn lấy từ `DOMAINS[id].label`, màu từ token `--color-domain-*`. Không viết cứng "Sales" trong component.
- **Nhãn trạng thái:** lấy từ `TICKET_BADGE[status][role]` trong `lib/copy.ts` (khớp [wireframe mục 0.2](../wireframe-ui-flow/wireframe.md#02-badge-trạng-thái-ticket)).
- **Quyền xem:** component Manager **không bao giờ** đọc `plan` / `draft_report` (dù mock có trả nhầm). Test bằng Vitest cho `mockApi` (mục quyền xem).
- **Accessibility:** nút chỉ có icon có `aria-label`. Banner lỗi `role="alert"`; chip clarification `role="group"` + `aria-label`.
  Ô tick biến thể là `<input type="checkbox">` thật có `<label>`. Bảng số dùng `<table>` + `<th scope>`.
- **Commit:** Conventional Commits (`feat(web): …`). Không bỏ qua hook (`--no-verify`).
