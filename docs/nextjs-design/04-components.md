# 04 · Component theo màn hình

> Kiểu dữ liệu (`TicketView`, `QueryPlan`, `PreparedQuery`, `DraftReport`, `EvidenceRow`…) lấy từ `lib/contract.ts`.
> Bố cục từng màn: [wireframe.md](../wireframe-ui-flow/wireframe.md) — số mục trong ngoặc `(W 2.2)` là mục của wireframe.

## 1. Cây component

```
app/layout.tsx → Providers
(app)/layout.tsx
├─ TopBar                                        shell/
│  ├─ Logo · ScreenTitle ("Ticket" | "Hàng đợi duyệt")
│  └─ UserSwitcher                               3 user từ users.json (W 0.1)
│
├─ /tickets  → ManagerTicketsScreen              manager/        M1
│  ├─ TicketForm                                 (W 1.1)
│  └─ MyTicketList
│     └─ MyTicketRow × n
│        ├─ TicketStatusBadge
│        └─ RowDetail (theo status)
│           ├─ ClarificationChips                needs_clarification (W 1.2)
│           ├─ RejectReason                      rejected
│           └─ InfoLine                          unsupported · failed
│
├─ /tickets/[id] → PublishedReportScreen         manager/        M2 (W 4)
│  ├─ ReportHeader
│  ├─ SummaryText (readonly)
│  ├─ Uc03StatTiles                              report/
│  ├─ RoasPairChart                              report/
│  ├─ PeriodTabs → RoasTable + ThresholdSentence report/
│  ├─ ComparisonTable?                           report/
│  └─ SourceCards
│
└─ /queue/* → queue/layout.tsx                   analyst/
   ├─ QueuePanel                                 (W 2.1 panel trái)
   │  ├─ QueueFilterChips
   │  └─ QueueItem × n
   └─ /queue/[id] → GateSwitch(ticketId)
      ├─ PlanApprovalScreen        A1            (W 2.1–2.8)
      │  ├─ GateHeader
      │  ├─ ForbiddenPanel?                      403 (W 2.5) — thay toàn bộ phần dưới
      │  ├─ StaleBanner?                         409 (W 2.7)
      │  ├─ TooBroadBanner? · FailedBanner? · VariantNotice?
      │  ├─ PlanSummary · PlanParams · DomainChips · OperationChain
      │  ├─ QueryCard × n   (gom theo kỳ nếu có compare_period, W 2.3)
      │  │  ├─ KindBadge · SqlBlock · DiffBlock? · VariantConfirm?
      │  └─ GateActionBar → ReviseDialog · RejectDialog
      ├─ ReportApprovalScreen      A2            (W 3.1–3.4)
      │  ├─ GateHeader · CheckBadges
      │  ├─ ForbiddenPanel? · StaleBanner?
      │  ├─ SummaryEditor
      │  ├─ PeriodTabs → RoasTable + ThresholdSentence
      │  ├─ ComparisonTable?
      │  ├─ RawResultPanel × n (Collapsible)
      │  ├─ ExecutedPlanPanel (Collapsible, readonly)
      │  └─ GateActionBar → ReviseDialog · RejectDialog
      └─ ReadonlyTicket                          status khác
```

## 2. Shell

| Component | Props | Hành vi |
|---|---|---|
| `TopBar` | — | Tên màn theo vai. Nền `topbar` |
| `UserSwitcher` | — | Nút hiện `user.id`; menu 3 dòng `id · label`. Chọn → ghi `sessionStorage` + cookie, `queryClient.clear()`, `router.push("/")`. Chưa có user → menu tự mở (không đóng được) |
| `TicketStatusBadge` | `{ status: TicketStatus; role: Role; priority?: Priority; locked?: boolean }` | `ticketBadge(status, role)`; `priority = high` thêm "▲ Cao"; `locked` thêm 🔒 |

## 3. M1 — Manager (`components/manager/`)

| Component | Props | Hành vi |
|---|---|---|
| `ManagerTicketsScreen` | — | `useTickets()` (polling) + `useCreateTicket()` |
| `TicketForm` | `{ onSubmit(body: TicketCreate): void; pending: boolean }` | Textarea `question` (1–`QUESTION_MAX`, bộ đếm) · select `grain` (Tháng / Tuần, mặc định Tháng) · input `period_hint` (placeholder + regex theo grain: `^\d{4}-\d{2}$` / `^\d{4}-W\d{2}$`, sai → lỗi tại ô) · radio `priority`. Nút "Gửi ticket" `loading = pending` → nhãn "Đang lập kế hoạch…", khóa form. Thành công → reset form, toast "Đã gửi ticket" |
| `MyTicketList` | `{ items: TicketView[]; loading: boolean }` | Sắp `created_at` giảm dần; lọc theo status (select). Loading → 4 `Skeleton`. Rỗng → `EmptyState` + câu gợi ý UC03 (bấm để điền form) |
| `MyTicketRow` | `{ view: TicketView }` | Câu hỏi (truncate 1 dòng + tooltip) · `formatDateTime(created_at)` · badge. `published` → cả dòng là link `/tickets/{id}` + `›` |
| `ClarificationChips` | `{ ticketId: string; error: ApiError }` | `error.message` + `Chip` × `error.suggestions`, `role="group"`. Bấm → `useClarify(ticketId).mutate({choice})`; chip đó `loading`, chip khác disabled. `409` → toast "Ticket đã được cập nhật" + refetch |
| `RejectReason` | `{ feedback: string }` | "Lý do: …" chữ `fg-subtle` |
| `InfoLine` | `{ status: "unsupported" \| "failed"; error?: ApiError }` | `unsupported` → `error.message`; `failed` → câu cố định "Analyst đang xử lý lỗi, bạn chưa cần làm gì." (không hiện message kỹ thuật, state-machine D9) |

## 4. M2 — Manager (`components/manager/` + `components/report/`)

| Component | Props | Hành vi |
|---|---|---|
| `PublishedReportScreen` | `{ ticketId: string }` | `useTicket(id)`; không phải `published` → `replace("/tickets")`. Đọc **chỉ** `ticket` + `published_report` |
| `ReportHeader` | `{ ticket: Ticket; report: PublishedReport }` | Link "‹ Quay lại danh sách", câu hỏi, badge, "Duyệt bởi {approved_by} · {published_at}" |
| `Uc03StatTiles` | `{ rows: EvidenceRow[]; threshold?: Threshold }` | 3 ô: số dòng `flagged` · `campaigns_with_spend` · `reported_roas_median`. Không có `thresholds` (plan không có `flag_roas_gap`) → ẩn |
| `RoasPairChart` | `{ rows: EvidenceRow[]; median?: number }` | Recharts `BarChart layout="vertical"`, 2 series `reported_roas` / `reconciled_roas`, `ReferenceLine x={median}`. Thứ tự = `sortRows`. `null` → không vẽ thanh. MVP3 |
| `SourceCards` | `{ sources: SourceRef[] }` | 1 thẻ / domain: `DomainChip`, `tables`, `metric_definition`, `template_id`. **Không SQL** |

## 5. Hàng đợi Analyst (`components/analyst/`)

| Component | Props | Hành vi |
|---|---|---|
| `QueuePanel` | — | `useTickets()` (polling). Lọc client theo chip; `sortQueue` (priority high trước, `created_at` cũ trước). Đếm số ticket. Rỗng → "Không còn ticket nào cần xử lý 🎉" |
| `QueueFilterChips` | `{ value: QueueFilter; onChange }` | `gate1` · `gate2` · `failed` · `all`; mặc định "Cần xử lý" = 3 chip đầu. Lưu `localStorage` (try/catch) |
| `QueueItem` | `{ view: TicketView; active: boolean; locked: boolean }` | `Link` tới `/queue/{id}`. Câu hỏi 2 dòng, badge, `created_by`, giờ. `locked` = id có trong `forbiddenSet` của user hiện tại (05 mục 4) |
| `GateSwitch` | `{ ticketId: string }` | `useTicket(id)` → `screenFor("analyst", view)` → A1 / A2 / `ReadonlyTicket`. `404` → `EmptyState` "Không tìm thấy ticket" |
| `ReadonlyTicket` | `{ view: TicketView }` | Câu hỏi + badge + `feedback` / `error.message` / link "Đã publish lúc…" |

## 6. A1 — Gate 1 (`components/analyst/plan/`)

| Component | Props | Hành vi |
|---|---|---|
| `PlanApprovalScreen` | `{ view: TicketView }` | `usePlan(id)` (bị `403` → `ForbiddenPanel`). State cục bộ: `ticked: Set<string>` (reset khi đổi `ticket_id` / `revision`, D6), `dialog: null \| "revise" \| "reject"`, `prefill?: string`, `stale: boolean` |
| `GateHeader` | `{ gate: 1 \| 2; ticket: Ticket; revision?: number; planStatus?: PlanStatus }` | Tiêu đề gate, câu hỏi, người gửi, giờ, priority, "Revision n", badge plan status |
| `ForbiddenPanel` | `{ error: ApiError }` | `Banner danger` icon `ShieldX`: `error.message` + `DomainChip × denied_domains` + "Lần truy cập này đã được ghi audit log". Không render gì khác của Gate |
| `StaleBanner` | `{ onReload(): void }` | `Banner warning` "Kế hoạch đã có bản mới hoặc ticket đã được người khác xử lý." + nút Tải lại. Khi hiện → `GateActionBar` disabled |
| `TooBroadBanner` | `{ error: ApiError; onPick(s: string): void }` | `error.message` + `Chip × suggestions`; bấm chip → mở `ReviseDialog` với `prefill = chip` |
| `FailedBanner` | `{ error: ApiError; revision: number }` | Tiêu đề theo `FAILED_TITLE[error.code]` (`source_error`, `grain_error`) + `error.message` + "Plan revision n đã chạy — chỉ có thể Revise hoặc Reject" |
| `VariantNotice` | `{ count: number }` | `Banner warning` "Kế hoạch có {count} truy vấn do AI chỉnh từ mẫu. Kiểm tra và tick từng truy vấn trước khi Approve." |
| `PlanSummary` | `{ summary: string }` | Văn bản thuần |
| `PlanParams` | `{ params: PlanParams; hasFlag: boolean; hasCompare: boolean }` | Lưới key–value: Grain · Kỳ (`period_start → period_end`) · Kỳ so sánh (nếu `hasCompare`) · Kênh (`null` → "Tất cả") · Attribution · Low ratio (nếu `hasFlag`) · Tiền tệ |
| `OperationChain` | `{ operations: Operation[] }` | Chuỗi `op` nối `→`; `join` hiện `(period × campaign_id, left)`, `ratio` hiện `name`, `compare_period` hiện `(base → target)` |
| `QueryCard` | `{ query: PreparedQuery; defaultOpen: boolean; overBudget?: boolean; ticked?: boolean; onTick?(v: boolean): void; highlight?: boolean }` | Header: `query_id · DomainChip · period` + `KindBadge`. Dòng phụ: `template_id v{template_version} · postgres · ~{formatInt(rows_scanned)} dòng quét` (`overBudget` → đỏ + icon). `variant`: viền cam, `variant_reason`, `DiffBlock` mở sẵn, `SqlBlock` thu gọn, `VariantConfirm`. `highlight` (sau `422`) → viền đỏ + `scrollIntoView` |
| `KindBadge` | `{ kind: QueryKind }` | Mẫu / Biến thể |
| `SqlBlock` | `{ sql: string; defaultOpen: boolean }` | Collapsible "SQL", `<pre>` mono đã format nhẹ, nút Sao chép (`aria-label`) |
| `DiffBlock` | `{ diff: string }` | `parseDiff(diff)` → dòng `{type: "add" \| "del" \| "ctx", text}`; tô theo token diff |
| `VariantConfirm` | `{ checked: boolean; onChange(v: boolean): void; queryId: string }` | Checkbox + label "Tôi đã kiểm tra truy vấn này" |
| `GateActionBar` | `{ approveLabel: string; canApprove: boolean; showApprove: boolean; counter?: string; pending: "approve" \| "revise" \| "reject" \| null; disabled: boolean; onApprove; onRevise; onReject }` | Sticky đáy. `counter` = "Đã kiểm tra x/n biến thể". `pending` → nút đó `loading`, **mọi** nút disabled. `showApprove = false` khi ticket `failed` |
| `ReviseDialog` | `{ open; prefill?: string; nextRevision: number; gate: 1 \| 2; pending: boolean; onSubmit(feedback: string); onClose }` | Textarea bắt buộc ≤ 1000 ký tự; ghi chú "Planner tạo revision {n}, bản cũ thành superseded. Bạn vẫn phải duyệt lại Gate 1." |
| `RejectDialog` | `{ open; pending; onSubmit(feedback: string); onClose }` | Textarea bắt buộc; ghi chú "Manager sẽ thấy lý do này. Ticket kết thúc." |

**Logic Approve ở A1:**

```ts
const variants = variantQueries(plan);                         // kind === "variant"
const canApprove = canApprovePlan(view, ticked) && !stale;
const body: PlanDecision = { action: "approve", revision: plan.revision,
  ...(variants.length ? { confirmed_variants: [...ticked] } : {}) };
```

**Gom thẻ theo kỳ** (`compare_period`): `groupBy(plan.queries, q => q.period)`, kỳ chính (`params.period_start`) trước; mỗi nhóm có nhãn "Kỳ 2026-10".

## 7. A2 — Gate 2 (`components/analyst/report/`) và bảng dùng chung (`components/report/`)

| Component | Props | Hành vi |
|---|---|---|
| `ReportApprovalScreen` | `{ view: TicketView }` | Đọc `view.draft_report` (từ `useTicket`). `draft_report = null` mà status đúng → analyst thiếu quyền (`GET /tickets/{id}` không trả 403, chỉ ẩn field): gọi `usePlan(id)` để lấy `403` có `denied_domains` rồi hiện `ForbiddenPanel`. State: `summary` (khởi tạo `summary_text ?? ""`), `dirty`, `dialog`, `stale` |
| `CheckBadges` | `{ checks: EvidenceBundle["checks"] }` | 2 chip Grain check / Number check: pass / fail / skipped |
| `SummaryEditor` | `{ original: string \| null; value: string; onChange; required: boolean }` | Textarea. `original = null` → `Banner warning` "Số trong lời diễn giải do AI viết không khớp kết quả, nên đã bị bỏ. Hãy tự viết lời." + viền đỏ khi rỗng. Nút "↺ Bản gốc" khi `value ≠ original`. Dòng nhắc "Chỉ sửa lời. Số liệu bên dưới bị khóa." |
| `PeriodTabs` | `{ rows: EvidenceRow[]; thresholds?: Record<string, Threshold>; children(period, rows, threshold) }` | `groupByPeriod(rows)`; 1 kỳ → không hiện tab |
| `RoasTable` | `{ rows: EvidenceRow[]; showFlags: boolean; onlyFlagged?: boolean }` | `<table>` chỉ đọc, tiêu đề có 🔒. Cột: Cờ · Campaign (tooltip `campaign_id`) · Kênh · Chi phí (tr) · DT báo (tr) · DT đối soát (tr) · ROAS báo · ROAS đối soát. Tiền `formatMoneyM` + tooltip `formatMoneyFull`. ROAS `formatRoas`, `null` → "—" + tooltip "Không có chi tiêu, không tính ROAS". `sortRows`: `flagged` trước, rồi `reported_roas` giảm dần. Dòng `flagged` nền `flag-row`; ▲ / ▼ theo `reported_high` / `reconciled_low`; tooltip cờ "Cao: 6,5 ≥ 5,5 · Thấp: 2,6 < 4,55" |
| `ThresholdSentence` | `{ t: Threshold }` | `thresholdSentence(t)` → "Cao = Reported ROAS ≥ 5,5 (trung vị 4 campaign có chi tiêu); Thấp = Reconciled ROAS < 0,7 × Reported ROAS." + chú giải ▲ ▼ ⚑ |
| `ComparisonTable` | `{ items: Comparison[]; nameById: Record<string, string> }` | Campaign · base · target · Chênh (`+0,5 ▲` / `−0,2 ▼`); `null` → "—". Tên campaign tra từ `rows` |
| `RawResultPanel` | `{ result: DomainResult }` | Collapsible "Bảng thô {domain} ({query_id} · {rows.length} dòng · {elapsed_ms} ms)" → bảng `columns × rows` |
| `ExecutedPlanPanel` | `{ ticketId: string; revision: number }` | Collapsible; mở thì `usePlan(id)` (lazy) và render `PlanParams` + `QueryCard` chỉ đọc |

**Logic Approve ở A2:**

```ts
const original = draft.summary_text;                       // string | null
const canApprove = canApproveReport(view, summary) && !stale;
const body: ReportDecision = { action: "approve", revision: draft.evidence.plan_revision,
  ...(original === null || summary.trim() !== original.trim() ? { edited_summary: summary.trim() } : {}) };
```

Sau approve thành công: toast "Đã gửi Manager", ticket thành `published` → `GateSwitch` chuyển `ReadonlyTicket`; `QueuePanel` refetch.

## 8. Trạng thái tải và rỗng

| Chỗ | Đang tải | Lỗi tải |
|---|---|---|
| `MyTicketList`, `QueuePanel` | 4 `Skeleton` dòng | `Banner danger` "Không tải được danh sách" + Thử lại |
| `GateSwitch` / `PublishedReportScreen` | Skeleton header + 2 card | `404` → `EmptyState` "Không tìm thấy ticket"; khác → Banner + Thử lại |
| `usePlan` trong A1 | Skeleton thẻ query | `403` → `ForbiddenPanel`; khác → Banner + Thử lại |
| Mutation đang chạy | Nút `loading`, mọi nút Gate disabled | Theo [05 mục 3](05-state-va-du-lieu.md#3-xử-lý-lỗi-trong-mutation) |
