# 03 · Design system

> Màu lấy mẫu trực tiếp từ ảnh màn 01 ([01-home-chat.png](../wireframe-ui-flow/images/01-home-chat.png)).
> Mã màu là **gần đúng** (ảnh nén). Khi có quyền xem code Figma Make thì thay bằng giá trị gốc, giữ nguyên **tên token**.
> Màu domain và màu trạng thái là **đề xuất mới** (Figma chưa có), nhóm có thể đổi.

## 1. Token (Tailwind v4 `@theme`)

```css
/* app/globals.css */
@import "tailwindcss";

@theme {
  /* Nền & chữ — từ màn 01 */
  --color-sidebar:          #101a34;  /* nền sidebar navy */
  --color-sidebar-hover:    #1b2948;  /* nút "+ Cuộc trò chuyện mới" */
  --color-sidebar-active:   #22304e;  /* mục menu đang chọn */
  --color-sidebar-muted:    #8a94a8;  /* chữ phụ trong sidebar (HÔM NAY, role) */
  --color-sidebar-fg:       #e6ebf2;  /* chữ chính trong sidebar */

  --color-canvas:           #f8f9fb;  /* nền vùng nội dung */
  --color-surface:          #ffffff;  /* card, top bar, ô nhập */
  --color-border:           #e7eaee;  /* viền ô tìm kiếm, card */
  --color-divider:          #f2f4f7;

  --color-fg:               #17213b;  /* tiêu đề "Chào buổi chiều, Minh." */
  --color-fg-muted:         #788298;  /* "Bạn muốn tìm hiểu điều gì?" */
  --color-fg-subtle:        #5b6478;  /* đoạn mô tả */

  /* Thương hiệu — mint/teal (logo, viền mục active, chấm trạng thái) */
  --color-brand-50:         #e6fdf9;  /* nền ô icon ✦ */
  --color-brand-200:        #8fecde;
  --color-brand-400:        #67ddcd;  /* viền trái mục active */
  --color-brand-600:        #2a9d8f;  /* eyebrow "TRỢ LÝ DỮ LIỆU DOANH NGHIỆP" */
  --color-brand-700:        #1f7a70;

  --color-primary:          #172846;  /* nút gửi ➤, nút Approve */
  --color-primary-fg:       #ffffff;

  /* Domain (đề xuất) — dùng cho badge domain, series biểu đồ, cột bảng */
  --color-domain-car:       #3563e9;  /* Bán ô tô */
  --color-domain-car-soft:  #e8eefd;
  --color-domain-ride:      #e8862a;  /* Dịch vụ gọi xe */
  --color-domain-ride-soft: #fdf1e5;

  /* Trạng thái (đề xuất) */
  --color-success:          #2fb37f;  /* = chấm "nguồn hoạt động" #5ed8a6 đậm hơn để đủ tương phản */
  --color-success-soft:     #e7f7f0;
  --color-warning:          #b7791f;
  --color-warning-soft:     #fdf6e3;
  --color-danger:           #d14343;
  --color-danger-soft:      #fdecec;
  --color-info:             #2f6fb3;
  --color-info-soft:        #e9f2fb;

  /* Hình khối */
  --radius-sm: 6px;
  --radius-md: 10px;   /* chip, nút */
  --radius-lg: 14px;   /* card, ô nhập lớn */
  --radius-xl: 18px;   /* ô icon ✦ */
  --shadow-card: 0 1px 2px rgb(16 26 52 / 0.04), 0 4px 16px rgb(16 26 52 / 0.06);

  --font-sans: var(--font-be-vietnam), ui-sans-serif, system-ui, sans-serif;
  --font-mono: ui-monospace, "JetBrains Mono", Menlo, monospace;
}
```

Hàm tiện ích: `domainColor(id: DomainId)` trả `{ fg, soft }` để component không phải `switch` theo domain.

## 2. Typography

| Vai trò | Class | Dùng ở |
|---|---|---|
| Display | `text-5xl font-bold tracking-tight text-fg` | Lời chào màn 01 |
| Display phụ | `text-5xl font-medium text-fg-muted` | "Bạn muốn tìm hiểu điều gì?" |
| Eyebrow | `text-xs font-semibold uppercase tracking-[0.12em] text-brand-600` | "TRỢ LÝ DỮ LIỆU DOANH NGHIỆP" |
| Tiêu đề card | `text-base font-semibold text-fg` | "Kế hoạch truy vấn · v1", tiêu đề lỗi |
| Body | `text-sm text-fg` (leading-6) | Câu trả lời, mô tả câu con |
| Phụ | `text-xs text-fg-muted` | Chi tiết bước, thời gian, nhãn bộ lọc |
| Code | `font-mono text-xs` | SQL |
| Số liệu lớn | `text-2xl font-semibold tabular-nums` | Highlight tile ở 03 |

## 3. Layout

| Vùng | Kích thước |
|---|---|
| Sidebar | `w-64` (256 px), cố định, nền `sidebar`. Dưới `lg` (1024 px) thành drawer |
| Top bar | `h-16`, nền `surface`, viền dưới `divider` |
| Cột nội dung hội thoại | `max-w-3xl mx-auto px-6`. Card kết quả 03 được rộng tới `max-w-4xl` |
| Composer trang chủ | `max-w-3xl`, giữa màn hình. Composer trang hội thoại: dính đáy (`sticky bottom-0`) |
| Khoảng cách | Thang 4 px của Tailwind. Giữa các turn `gap-8`, trong card `p-5`, giữa khối trong card `space-y-4` |

## 4. Ngôn ngữ hình ảnh theo trạng thái

| Ngữ cảnh | Màu | Icon lucide |
|---|---|---|
| Bước `done` | `success` | `CheckCircle2` |
| Bước `running` | `brand-600` | `Loader2` (spin) |
| Bước `pending` | `fg-muted` | `Circle` |
| Bước `failed` | `danger` | `XCircle` |
| Bước `skipped` | `fg-muted` gạch ngang | `MinusCircle` |
| Điểm dừng HITL ⏸ | `warning` | `PauseCircle` |
| Câu con ⛔ blocked | nền `canvas`, viền `danger-soft`, chữ `fg-muted` | `ShieldX` |
| Badge READ-ONLY | `info-soft` / `info` | `Lock` |
| Badge "Chờ duyệt" (sidebar) | `warning-soft` / `warning` | — |
| Lỗi 04 | theo bảng màu trong [mvp-wireframes mục 7](../frontend/mvp-wireframes.md#7-04-lỗi-một-khung-chung-nội-dung-đổi-theo-kind) | `AlertTriangle` / `ShieldAlert` / `HelpCircle` |

## 5. Primitive dùng chung (`components/ui/`)

shadcn sinh sẵn: `Button` (variant `primary | secondary | ghost | danger`), `Badge`, `DropdownMenu`, `Tooltip`, `Tabs`,
`Collapsible`, `Textarea`, `Skeleton`, `Sonner`.

Tự viết thêm (`components/common/`):

| Component | Mô tả |
|---|---|
| `DomainBadge` | Chấm màu + nhãn domain + engine (MySQL/Postgres) tùy chọn |
| `Chip` | Nút bo tròn dùng cho `Suggestion` (clarify / too_broad / out_of_scope) |
| `Markdown` | Bọc `react-markdown`, chỉ cho `strong`, `em`, `p`, `ul`, `ol`, `li`, `code` |
| `SqlBlock` | `<pre>` + nút copy + badge READ-ONLY, thu gọn mặc định |
| `ResultTable` | Bảng từ `ResultTable`, header tô màu theo `column.domain`, số căn phải + `formatNumber` |
| `EmptyState` | Dùng cho trang placeholder "Sắp ra mắt" |
