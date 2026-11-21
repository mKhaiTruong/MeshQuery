# 03 · Design system

> Màu nền / chữ / thương hiệu giữ từ ảnh Figma màn 01 bản 17/11 ([01-home-chat.png](../wireframe-ui-flow/images/01-home-chat.png)) — mã **gần đúng**.
> Màu domain, trạng thái ticket, Mẫu / Biến thể, cờ ROAS là **đề xuất mới** theo [wireframe.md](../wireframe-ui-flow/wireframe.md); nhóm có thể đổi, giữ nguyên **tên token**.

## 1. Token (Tailwind v4 `@theme`)

```css
/* app/globals.css */
@import "tailwindcss";

@theme {
  /* Nền & chữ — từ Figma 01 */
  --color-topbar:           #101a34;  /* top bar navy (thay sidebar cũ) */
  --color-topbar-fg:        #e6ebf2;
  --color-topbar-muted:     #8a94a8;
  --color-canvas:           #f8f9fb;
  --color-surface:          #ffffff;
  --color-border:           #e7eaee;
  --color-divider:          #f2f4f7;
  --color-fg:               #17213b;
  --color-fg-muted:         #788298;
  --color-fg-subtle:        #5b6478;

  /* Thương hiệu */
  --color-brand-50:         #e6fdf9;
  --color-brand-400:        #67ddcd;  /* viền trái thẻ hàng đợi đang mở */
  --color-brand-600:        #2a9d8f;
  --color-primary:          #172846;  /* nút Approve, Gửi ticket */
  --color-primary-fg:       #ffffff;

  /* Domain */
  --color-domain-marketing:      #7c3aed;
  --color-domain-marketing-soft: #f1ebfe;
  --color-domain-sales:          #0e9f6e;
  --color-domain-sales-soft:     #e3f6ef;

  /* Trạng thái ticket (wireframe mục 0.2) */
  --color-st-clarify:       #b7791f;  --color-st-clarify-soft: #fdf6e3;   /* vàng */
  --color-st-gate1:         #2f6fb3;  --color-st-gate1-soft:   #e9f2fb;   /* xanh dương */
  --color-st-gate2:         #6d4bd1;  --color-st-gate2-soft:   #efeafd;   /* tím */
  --color-st-published:     #2fb37f;  --color-st-published-soft: #e7f7f0; /* xanh lá */
  --color-st-closed:        #6b7280;  --color-st-closed-soft:  #f1f2f4;   /* xám: rejected, unsupported */
  --color-st-failed:        #d14343;  --color-st-failed-soft:  #fdecec;   /* đỏ */

  /* Ngữ nghĩa chung */
  --color-warning:          #b7791f;  --color-warning-soft: #fdf6e3;
  --color-danger:           #d14343;  --color-danger-soft:  #fdecec;
  --color-info:             #2f6fb3;  --color-info-soft:    #e9f2fb;
  --color-success:          #2fb37f;  --color-success-soft: #e7f7f0;

  /* Gate 1: Mẫu / Biến thể + diff */
  --color-kind-template:    #5b6478;  --color-kind-template-soft: #f2f4f7;
  --color-kind-variant:     #c2410c;  --color-kind-variant-soft:  #fff1e7;
  --color-diff-add:         #e6f7ec;  --color-diff-add-fg: #166534;
  --color-diff-del:         #fdecec;  --color-diff-del-fg: #991b1b;

  /* Cờ UC03 */
  --color-flag-row:         #fff5f5;  /* nền dòng flagged */
  --color-flag:             #d14343;  /* ⚑, ▼ reconciled_low */
  --color-high:             #2f6fb3;  /* ▲ reported_high */
  --color-series-reported:  #94a3b8;  /* biểu đồ M2: Reported ROAS */
  --color-series-reconciled:#172846;  /* Reconciled ROAS */

  /* Hình khối */
  --radius-sm: 6px;  --radius-md: 10px;  --radius-lg: 14px;
  --shadow-card: 0 1px 2px rgb(16 26 52 / 0.04), 0 4px 16px rgb(16 26 52 / 0.06);
  --font-sans: var(--font-be-vietnam), ui-sans-serif, system-ui, sans-serif;
  --font-mono: ui-monospace, "JetBrains Mono", Menlo, monospace;
}
```

Hàm tiện ích trong `lib/copy.ts`:
- `domainStyle(id: DomainId) → { fg, soft, label }`
- `ticketBadge(status: TicketStatus, role: Role) → { label, tone }` với `tone ∈ clarify | gate1 | gate2 | published | closed | failed`

| `Ticket.status` | `tone` |
|---|---|
| `needs_clarification` | `clarify` |
| `awaiting_plan_approval` | `gate1` |
| `awaiting_report_review` | `gate2` |
| `published` | `published` |
| `rejected`, `unsupported` | `closed` |
| `failed` | `failed` |

## 2. Typography

| Vai trò | Class | Dùng ở |
|---|---|---|
| Tiêu đề màn | `text-lg font-semibold text-fg` | "GATE 1 · Duyệt kế hoạch truy vấn", "Gửi câu hỏi cho đội Analyst" |
| Câu hỏi gốc | `text-base font-medium text-fg` (trong dấu ❝ ❞) | Đầu A1 / A2 / M2 |
| Tiêu đề khối | `text-sm font-semibold text-fg uppercase tracking-wide` | "Tham số", "Truy vấn (2)", "Nguồn dữ liệu" |
| Body | `text-sm text-fg leading-6` | `summary`, `summary_text` |
| Phụ | `text-xs text-fg-muted` | Người gửi, giờ, `template_id` v, `est_cost` |
| Code | `font-mono text-xs leading-5` | SQL, diff |
| Số trong bảng | `text-sm tabular-nums text-right` | Tiền, ROAS |
| Số lớn | `text-2xl font-semibold tabular-nums` | Thẻ số ở M2 |

## 3. Layout

| Vùng | Kích thước |
|---|---|
| Top bar | `h-14`, nền `topbar`, chữ `topbar-fg`. Trái: logo + tên màn; phải: `UserSwitcher` |
| Manager (M1, M2) | 1 cột `max-w-4xl mx-auto px-6 py-6`. M2 bảng được rộng tới `max-w-5xl` |
| Analyst (`/queue`) | 2 cột: `QueuePanel` `w-80` cố định, cuộn riêng · panel Gate `flex-1 min-w-0`, cuộn riêng, `max-w-5xl` |
| Thanh nút Gate | `sticky bottom-0`, nền `surface`, viền trên `border`, `py-3 px-6`, nút căn phải |
| Dưới 1024 px | `QueuePanel` thành drawer mở bằng nút "Hàng đợi (n)" |
| Khoảng cách | Card `p-5 rounded-lg shadow-card`, giữa khối `space-y-5`, trong card `space-y-3` |

## 4. Ngôn ngữ hình ảnh

| Ngữ cảnh | Style | Icon lucide |
|---|---|---|
| Badge trạng thái ticket | Nền `st-*-soft`, chữ `st-*`, `rounded-md px-2 py-0.5 text-xs font-medium` | — |
| Ưu tiên cao | Chữ `danger`, "▲ Cao" | `ChevronsUp` |
| Thẻ hàng đợi đang mở | Viền trái 3 px `brand-400`, nền `canvas` | — |
| Ticket đã bị 403 với user này | Icon khóa `fg-muted` cạnh badge | `Lock` |
| Badge **Mẫu** | `kind-template-soft` / `kind-template` | `FileCode2` |
| Badge **Biến thể** + viền thẻ | `kind-variant-soft` / `kind-variant`, viền thẻ 1.5 px `kind-variant` | `GitBranch` |
| Diff dòng `+` / `-` | Nền `diff-add` / `diff-del`, chữ `diff-*-fg`, tiền tố `+` / `−` | — |
| `est_cost` vượt ngưỡng (`too_broad`) | Chữ `danger` + icon | `AlertTriangle` |
| Banner chặn (`403`, `too_broad`, `failed`) | Nền `danger-soft`, viền trái 3 px `danger`, `role="alert"` | `ShieldX` (403) · `Gauge` (too_broad) · `ServerCrash` / `Unlink` (source / grain) |
| Banner cảnh báo (`409`, biến thể, Number check fail) | Nền `warning-soft`, viền trái `warning` | `RefreshCw` (409) · `AlertTriangle` |
| Banner thông tin | Nền `info-soft` | `Info` |
| Check pass / fail / skipped | Chip `success` ✓ / `danger` ✕ / `fg-muted` – | `CheckCircle2` / `XCircle` / `MinusCircle` |
| Dòng `flagged` | Nền `flag-row`, cột Cờ có ⚑ màu `flag` | `Flag` |
| `reported_high` / `reconciled_low` | ▲ màu `high` sau số Reported · ▼ màu `flag` sau số Reconciled | — |
| Số bị khóa | Tiêu đề bảng có 🔒 + tooltip "Số liệu do hệ thống tính, không sửa được" | `Lock` |
| Chip lựa chọn (clarification, too_broad) | `rounded-full border px-3 py-1 text-sm`, hover nền `brand-50` | — |

## 5. Primitive dùng chung (`components/ui/`)

| Component | Mô tả |
|---|---|
| `Button` | Variant `primary \| secondary \| ghost \| danger`; prop `loading` (spinner + `aria-busy`, tự `disabled`) |
| `Badge` | Prop `tone` (theo bảng mục 1) |
| `Chip` | Nút bo tròn; prop `selected`, `loading` |
| `Banner` | Prop `tone: danger \| warning \| info`, `icon`, `title`, `children`, `action?` |
| `Card`, `Collapsible`, `Dialog`, `Tooltip`, `Textarea` (có bộ đếm ký tự), `Skeleton` | Primitive cơ bản |
| `DomainChip` | Chấm màu + `DOMAINS[id].label` |
| `EmptyState` | Icon + câu + hành động (hàng đợi rỗng, M1 chưa có ticket) |
