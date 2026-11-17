# 04 · Component theo màn hình

> Kiểu dữ liệu (`Turn`, `QueryPlan`, `SubQuery`, `Answer`, `TurnError`…) lấy từ `lib/contract.ts`.
> Wireframe ASCII tương ứng: [mvp-wireframes.md](../frontend/mvp-wireframes.md).

## 1. Cây component

```
(app)/layout.tsx
├─ Sidebar                                   shell/
│  ├─ Logo
│  ├─ NewChatButton                          → router.push("/")
│  ├─ NavMenu                                Trò chuyện · Khám phá dữ liệu · Lịch sử truy vấn · [Quản trị domain]
│  ├─ RecentList                             nhóm HÔM NAY / HÔM QUA / CŨ HƠN, badge Chờ duyệt / ⚠
│  ├─ DataSourceStatus                       chấm xanh/vàng/đỏ từ /domains/status
│  └─ UserSwitcher                           thẻ người dùng + menu chọn user demo
├─ TopBar                                    Breadcrumb · SearchButton(⌘K, disabled) · HelpButton · Avatar
└─ {page}
   └─ ChatScreen(sessionId | null)           chat/
      ├─ Greeting                            chỉ khi chưa có turn nào (màn 01)
      ├─ TurnList
      │  └─ TurnView(turn) × n
      │     ├─ QuestionBubble
      │     ├─ AgentStepper                  progress/
      │     ├─ PlanReview | PlanSummary      plan/      (awaiting_approval | đã duyệt)
      │     ├─ AnswerCard                    answer/    (done)
      │     ├─ ErrorCard                     error/     (error)
      │     └─ CancelledNote                            (cancelled)
      └─ Composer
         ├─ DomainSelect                     🔒 domain chưa được cấp (ADR-002)
         └─ SendButton
```

## 2. Shell

| Component | Props | Hành vi |
|---|---|---|
| `Sidebar` | — | Lấy user từ `useCurrentUser`, list từ `useConversations()` |
| `NavMenu` | `{ showAdmin: boolean }` | Mục active: viền trái `brand-400`, nền `sidebar-active`. `showAdmin = user.owned_domains.length > 0` |
| `RecentList` | `{ items: ConversationSummary[]; activeId?: string }` | Nhóm theo ngày của `updated_at`. `last_status = awaiting_approval` → badge **Chờ duyệt**. `error` → icon ⚠. Truncate 1 dòng + tooltip |
| `DataSourceStatus` | `{ statuses: DomainStatus[] }` | Đều `ok` → "Tất cả nguồn dữ liệu hoạt động". Có lỗi → liệt kê domain `degraded/down` |
| `UserSwitcher` | — | Menu 3 user (`lib/demo-users.ts`), mỗi dòng: tên · role · số domain được cấp. Đổi user → cookie + `queryClient.clear()` + về `/` |
| `TopBar` | `{ title?: string }` | Breadcrumb `Workspace / {title ?? "Phân tích kinh doanh"}`. Trang hội thoại truyền `conversation.title` |

## 3. Màn 01 và Composer

| Component | Props | Hành vi |
|---|---|---|
| `Greeting` | `{ userName: string }` | "Chào buổi sáng / chiều / tối" theo giờ máy (5–11 / 11–18 / còn lại), tên = từ cuối của `user.name` |
| `Composer` | `{ variant: "hero" \| "docked"; locked: boolean; lockHint?: string; defaultValue?: string; onSend(message: string, domains: DomainId[]): void }` | `Enter` gửi, `Shift+Enter` xuống dòng. 1–5000 ký tự. `locked` → disable + hiện `lockHint` ("Duyệt hoặc hủy kế hoạch trước") |
| `DomainSelect` | `{ user: User; value: DomainId[]; onChange(v: DomainId[]): void }` | Mục "Tất cả nguồn được cấp" = `user.allowed_domains`. Domain không được cấp: disabled + 🔒 + tooltip "Bạn chưa được cấp quyền domain này". Lựa chọn nhớ trong `localStorage` (bọc try/catch) |

## 4. Trang hội thoại: `TurnView`

```tsx
function TurnView({ turn, actions }: { turn: Turn; actions: TurnActions }) {
  return (
    <article aria-labelledby={`q-${turn.turn_id}`}>
      <QuestionBubble id={`q-${turn.turn_id}`} text={turn.question} domains={turn.domains} />
      <AgentStepper steps={turn.steps} status={turn.status} />
      {turn.plan && turn.status === "awaiting_approval" && <PlanReview turn={turn} actions={actions} />}
      {turn.plan && turn.decision?.action === "approve" && <PlanSummary plan={turn.plan} decision={turn.decision} />}
      {turn.status === "done" && turn.answer && <AnswerCard answer={turn.answer} turnId={turn.turn_id} />}
      {turn.status === "error" && turn.error && <ErrorCard error={turn.error} onSuggestion={actions.ask} onRetry={actions.retry} />}
      {turn.status === "cancelled" && <CancelledNote />}
    </article>
  );
}

interface TurnActions {
  approve(): void;
  edit(feedback: string): void;
  reject(): void;
  ask(prompt: string): void;     // chip gợi ý → câu hỏi mới (D9)
  retry(): void;                 // gửi lại turn.question (Thử lại / Hỏi lại khi plan_stale)
}
```

### 4.1 `AgentStepper` (02)

| Props | `{ steps: Step[]; status: TurnStatus; durationMs?: number }` |
|---|---|

- 7 dòng theo `STEPS`, giữa bước 4 và 5 có vạch **⏸ Chờ bạn duyệt kế hoạch** (sáng màu `warning` khi `awaiting_approval`).
- Mỗi dòng: icon trạng thái + nhãn + `step.detail` (chữ phụ).
- Khi `status ∈ {done, cancelled, error}` → thu gọn 1 dòng "✓ 7 bước · 3,2 s ▸" (bấm để mở). `error` mặc định **mở**
  để thấy bước `failed`.
- `aria-live="polite"` trên bước đang `running`.

### 4.2 `PlanReview` (02b) — quan trọng nhất

| Props | `{ turn: Turn; actions: TurnActions }` |
|---|---|

| Khối | Nội dung |
|---|---|
| Header | "Kế hoạch truy vấn · v{plan.version}" · badge "Chưa truy vấn nào được chạy". v ≥ 2 → badge "đã áp dụng góp ý: {feedback_applied}" |
| `SubQueryCard` × n | Xem bảng dưới |
| `JoinKeyBadge` | `{ plan }`. `runnableSubQueries(plan)` có ≥ 2 domain → "⇄ Ghép theo: tháng × region_code". Ít hơn → "Không ghép: chỉ còn 1 domain được phép ({label})" |
| `BudgetBar` | `{ budget }` → "Ngân sách: {used} / {limit} truy vấn", thanh tiến độ |
| Nút | Approve · Sửa · Reject (bảng dưới) |
| `EditFeedbackForm` | Mở trong card khi bấm Sửa. Textarea bắt buộc, ≤ 500 ký tự, đếm ký tự, [Gửi góp ý — lập lại kế hoạch] [Hủy] |

`SubQueryCard` — `{ subQuery: SubQuery; index: number; highlightFilters?: string[] }`:

| Trạng thái | Hiển thị |
|---|---|
| Bình thường | `DomainBadge` + engine · mô tả · Chỉ số (ⓘ tooltip = `definition`) · Lọc (chip, highlight nếu mới thêm sau Sửa) · Bảng · `SqlBlock` thu gọn nếu có `sql` (D10) |
| `blocked` (ADR-002) | Nền `canvas`, viền `danger-soft`, nhãn **⛔ Không có quyền** · mô tả · `blocked.message` · "Liên hệ: {owner.name} (Domain Owner) · Đã ghi audit log #{audit_id}". **Không** hiện SQL/bảng/bộ lọc |

Nút hành động:

| Nút | Nhãn | Disabled khi |
|---|---|---|
| Approve | "✓ Approve — chạy truy vấn", hoặc **"✓ Chỉ chạy phần được phép ({runnable}/{total})"** nếu có câu con blocked | Đang gửi request |
| Sửa | "✎ Sửa (còn {3 − edits_used} lần)" | `edits_used ≥ MAX_PLAN_EDITS` (tooltip D4) hoặc đang gửi |
| Reject | "✕ Reject" | Đang gửi |

Bấm bất kỳ nút nào → **disable cả 3 ngay lập tức** (D6) cho tới khi có kết quả.

`PlanSummary` — sau khi Approve: "✓ Đã duyệt kế hoạch v{version} lúc {HH:mm} ▸", mở ra thì thấy lại các `SubQueryCard` (chỉ đọc).

`PlanStaleNotice` — thay `PlanReview` khi resume trả 409 `plan_stale`: "Kế hoạch không còn hiệu lực" + [Hỏi lại] (`actions.retry`).

### 4.3 `AnswerCard` (03)

| Props | `{ answer: Answer; turnId: string }` |
|---|---|

Thứ tự khối, theo [mvp-wireframes mục 6](../frontend/mvp-wireframes.md#6-03-kết-quả):

1. Dòng meta: "Số liệu lúc {data_as_of}" · badge **Từ cache** nếu `from_cache`.
2. `SkippedDomainsBanner` nếu `skipped_domains?.length` (ADR-002): banner vàng "Đã bỏ qua domain {labels} do chưa được cấp quyền."
   `WarningsBanner` cho `warnings` còn lại (bỏ dòng trùng ý với skipped).
3. `Markdown` cho `answer.text`.
4. `HighlightTiles` — `{ items: Highlight[] }`, 2–4 ô, viền trên theo màu domain.
5. `ResultTabs` — Tabs [Biểu đồ | Bảng]. Không có `chart` → chỉ Bảng.
   - `ResultChart` — `{ spec: ChartSpec; table: ResultTable }`. Recharts, màu series theo `series.domain`, trục Y có `y_unit`, số kiểu VN.
   - `ResultTable` — xem design system.
6. `SourceChips` — `{ sources: SourceRef[] }`, mỗi chip link `/catalog?table={table}`.
7. `MetricDefinitions` — Collapsible "Định nghĩa chỉ số ({n})".
8. `QueriesPanel` — Collapsible "Xem truy vấn SQL ({n}) [READ-ONLY]", mỗi query: domain, `row_count`, `duration_ms`, `SqlBlock`.
9. Footer: `FeedbackBar` (👍/👎, MVP chỉ UI) · `ExportCsvButton` — `{ table: ResultTable; filename: string }`, xuất phía client, BOM UTF-8 để Excel đọc đúng dấu.

### 4.4 `ErrorCard` (04)

| Props | `{ error: TurnError; onSuggestion(prompt: string): void; onRetry(): void }` |
|---|---|

Khung chung: icon + tiêu đề + `Markdown(message)` + khối riêng + hành động. Màu và tiêu đề lấy từ map `ERROR_UI[kind]`
trong `lib/copy.ts` (theo [mvp-wireframes mục 7](../frontend/mvp-wireframes.md#7-04-lỗi-một-khung-chung-nội-dung-đổi-theo-kind)).
Khối riêng là 1 component nhỏ cho mỗi `kind`, `switch` có `never` check để TypeScript báo khi thêm kind mới:

| `kind` | Component khối riêng | Hành động |
|---|---|---|
| `clarify` | — (style trung tính, `role="status"`) | `Chip` × `options` |
| `unsafe_request` | — | — |
| `out_of_scope` | `SupportedDomains` | `Chip` × `suggestions` |
| `too_broad` | `BudgetBar` (vượt → màu `warning`, vd 9/4) | `Chip` × `suggestions` |
| `forbidden` | `ForbiddenDetail`: domain bị chặn, "Đã ghi audit log #{audit_id}", owner | — |
| `source_unavailable` | `RawResultTabs` (`partial_results`) | [Thử lại] |
| `grain_check_failed` | `RawResultTabs` (tab theo domain, không join) + "Đã thử {attempts} lần" | [⬇ CSV] mỗi tab |
| `number_check_failed` | `RawResultTabs` | [⬇ CSV] |
| `internal` | `trace_id` (copy được) | [Thử lại] |

`RawResultTabs` — `{ results: RawResult[] }`: mỗi tab 1 domain gồm `ResultTable` + `SqlBlock` + nguồn + nút CSV.

## 5. Trang placeholder (05 / 06 / 07)

`EmptyState` với icon, tiêu đề màn, câu "Sắp ra mắt sau MVP", và 1 dòng mô tả lấy từ [wireframe.md](../wireframe-ui-flow/wireframe.md).
`/admin`: nếu user không có `owned_domains` thì `redirect("/")` phía client.

## 6. Trạng thái tải và rỗng

| Chỗ | Đang tải | Lỗi tải |
|---|---|---|
| `RecentList` | 4 dòng `Skeleton` | "Không tải được lịch sử" + [Thử lại] |
| `/chat/[id]` | Skeleton bubble + card | 404 → "Không tìm thấy hội thoại" + nút về Trang chủ |
| `DataSourceStatus` | Chấm xám | Chấm xám + "Không rõ trạng thái nguồn" |
