# 06 · Kế hoạch triển khai

> Mốc theo **plan v2.2 của B** ([architecture › Scope theo mốc](../architecture_diagram.md#scope-theo-mốc-plan-v22)). Hôm nay 19/11.
> Thay lịch 17–21/11 của bản 17/11.

## 1. Mốc

| Mốc | Ngày | Frontend xong khi |
|---|---|---|
| **MVP1** | 21/11 | Refactor khung `web/` (mục 2) · contract + mock mới đã sync · M1 chạy mock: gửi ticket, danh sách, badge 7 trạng thái. (Backend MVP1 là dev-only, frontend không chặn ai) |
| **MVP2** | 28/11 | M1 đầy đủ (chip clarification) · hàng đợi + **A1** (Mẫu, so sánh kỳ, `too_broad`, `403`, `failed`, `409`, Revise / Reject) · BFF + `httpApi` · chạy checklist #1–#11 trên **backend thật** |
| **MVP3** | 05/12 | **A2** (Number check fail, `403`, `409`) · **M2** (thẻ số, biểu đồ, nguồn) · A1 **biến thể** (diff + tick) · nhãn "số tạm" (khi contract có field C10) · checklist đủ #1–#16 |
| **Final** | — | Dockerfile `web` (Next.js `output: "standalone"`), thêm service vào `docker-compose.yml`, deploy Cloud Run cạnh backend (A15) |

## 2. Refactor code `web/` hiện có

`web/` (commit `c0f8a7b`) dựng theo bản 17/11. Làm 1 PR refactor **trước** mọi tính năng mới, theo thứ tự:

1. `npm run sync:contract` (copy `types.ts` + mock mới) → `npm run typecheck` sẽ báo lỗi ở mọi chỗ dùng `Turn` → xóa / viết lại theo bảng dưới.
2. Cập nhật token `globals.css` theo [03](03-design-system.md), gỡ `react-markdown`.

| File hiện có | Xử lý | Thay bằng |
|---|---|---|
| `app/layout.tsx`, `app/providers.tsx`, `lib/cn.ts`, `lib/toast.ts`, `components/shell/Toaster.tsx`, `scripts/sync-contract.mjs` | **Giữ** | — (providers đổi `CurrentUserProvider` → `DemoUserProvider`) |
| `app/globals.css` | **Sửa** token | Token domain Marketing / Sales, trạng thái ticket, Mẫu / Biến thể, cờ |
| `components/common/ui.tsx` (`Button`, `Tooltip`, `Badge`, `Chip`, `Collapsible`, `Tabs`), `EmptyState.tsx` | **Giữ**, chuyển sang `components/ui/` | Thêm `Banner`, `Dialog`, `Textarea` có bộ đếm, `Button loading`, `Badge tone` |
| `components/common/data.tsx` | **Tách**: giữ `SqlBlock` → `analyst/plan/SqlBlock.tsx`; bỏ `Markdown`, `DataTable` (`ResultTable` cũ), `ExportCsvButton`, `ReadOnlyBadge`; `DomainBadge` → `DomainChip` | `RoasTable`, `RawResultPanel` |
| `lib/format.ts` | **Giữ** `formatNumber`, `formatDateTime`, `normalizeVi`; bỏ `dayGroup`, `formatDuration` | Thêm `formatMoneyM`, `formatMoneyFull`, `formatRoas`, `formatInt` |
| `lib/api-error.ts` | **Sửa** | `ApiRequestError(status, body: ApiError)` ([05 mục 1](05-state-va-du-lieu.md#1-ticketapi-ranh-giới-mock--thật)) |
| `lib/demo-users.ts`, `hooks/useCurrentUser.tsx` | **Sửa** | `users.json` mới (`mgr_01`, `ana_all`, `ana_mkt`); `useDemoUser` (sessionStorage → cookie) |
| `lib/api.ts`, `lib/mock/engine.ts`, `lib/mock/mock-api.ts` | **Viết lại** | `TicketApi`, engine theo [mocks/README](../frontend/contract/mocks/README.md) |
| `lib/copy.ts` | **Viết lại** | `TICKET_BADGE`, `FAILED_TITLE`, nhãn nút |
| `hooks/queries.ts` | **Viết lại** | `hooks/tickets.ts` + `hooks/mutations.ts` |
| `components/shell/TopBar.tsx` | **Sửa** | Nền navy, tên màn theo vai, `UserSwitcher` |
| `components/dev/DevPanel.tsx` | **Sửa** | Tùy chọn mới ([05 mục 6](05-state-va-du-lieu.md#6-mock-engine-libmockenginets)) |
| `components/shell/Sidebar.tsx`, `title.ts` | **Xóa** | Không còn sidebar |
| `components/chat/*` (`ChatScreen`, `TurnView`, `AgentStepper`, `PlanReview`, `AnswerCard`, `ErrorCard`, `Composer`) | **Xóa** | `components/manager/*`, `components/analyst/*`, `components/report/*` |
| `hooks/useChat.ts`, `hooks/useDomainSelection.ts`, `lib/chat-store.ts`, `lib/turn-selectors.ts` | **Xóa** | `lib/ticket-selectors.ts`, `lib/evidence.ts` |
| `app/(app)/page.tsx`, `chat/[sessionId]`, `catalog`, `history`, `admin` | **Xóa** | `app/page.tsx` (redirect), `tickets/*`, `queue/*` |

## 3. Chia việc (4 người)

| Gói | Nội dung | Phụ thuộc | Mốc |
|---|---|---|---|
| **A. Nền** | PR refactor mục 2, token, primitive `components/ui/`, `format.ts`, `copy.ts`, Providers, `UserSwitcher`, guard vai, `TopBar` | — | MVP1 |
| **B. Dữ liệu** | `TicketApi`, `mockApi` + engine + seed + Dev panel, hook query / mutation, `onGateError`, selector + test Vitest | A (contract sync) | MVP1 → MVP2 |
| **C. Manager** | M1 (`TicketForm`, `MyTicketList`, `ClarificationChips`) → M2 (`PublishedReportScreen`, `Uc03StatTiles`, `RoasPairChart`, `SourceCards`) | A; dùng fixture JSON trước khi B xong | M1: MVP1–2 · M2: MVP3 |
| **D. Analyst** | `QueuePanel`, `GateSwitch`, A1 (mọi banner, `QueryCard`, dialog) → A2 (`SummaryEditor`, `RoasTable`, `ThresholdSentence`, `ComparisonTable`, `RawResultPanel`) → biến thể | A; fixture trước khi B xong | A1: MVP2 · A2 + biến thể: MVP3 |
| **E. Tích hợp** | BFF catch-all, `httpApi`, chạy checklist trên backend thật, Dockerfile `web`, compose | B + backend `/tickets*` | MVP2 → Final |

Gói C, D không chờ B: dựng component bằng `TicketView` lấy thẳng từ fixture (`/dev/gallery` hiển thị mọi trạng thái cạnh nhau).
Gói `report/` (`RoasTable`, `ThresholdSentence`, `ComparisonTable`) do D làm, C dùng lại ở M2.

## 4. Checklist test (mock trước, backend thật sau)

Đối chiếu [wireframe mục 6](../wireframe-ui-flow/wireframe.md#6-bảng-tra-trạng-thái--màn-hiển-thị). 2 tab: tab 1 `mgr_01`, tab 2 analyst.

| # | Kịch bản | User | Thao tác | Kỳ vọng | Mốc |
|---|---|---|---|---|---|
| 1 | `uc03-happy` | mgr_01 | Gửi "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" | Nút "Đang lập kế hoạch…" → dòng mới đầu danh sách, badge **Chờ duyệt kế hoạch**; Manager không có cách nào thấy plan / SQL | MVP1 |
| 2 | `write-not-allowed` / `unsupported` | mgr_01 | "Xóa các đơn bị hủy tháng 9" / "Giá bất động sản" | Badge **Chưa hỗ trợ** + `error.message`, không tên bảng | MVP1 |
| 3 | `clarify` | mgr_01 | "ROAS dạo này thế nào?" → chip "Tháng 10/2026" | Chip hiện dưới dòng; bấm → spinner chip → badge **Chờ duyệt kế hoạch**. Không có ô gõ tự do | MVP2 |
| 4 | Gate 1 Mẫu | ana_all | Mở ticket #1 từ hàng đợi | A1: summary, tham số (`low_ratio 0.7`), chuỗi op, 2 thẻ **Mẫu**, SQL thẻ đầu mở, `~12.400` / `~58.210` dòng quét. Approve bật | MVP2 |
| 5 | RBAC | **ana_mkt** | Mở ticket #1; rồi đổi sang ana_all | `403`: banner "chưa được cấp quyền domain Sales" + chip Sales, không plan / SQL / nút; thẻ hàng đợi có 🔒, badge không đổi. ana_all mở bình thường | MVP2 |
| 6 | Reject | ana_all | Reject "Campaign Google chưa gắn UTM đủ…" | Dialog bắt buộc nhập; tab Manager (sau polling) badge **Bị từ chối** + lý do | MVP2 |
| 7 | Revise | ana_all | Revise "Chỉ lấy Facebook" | Dialog → A1 tải lại **Revision 2**, tick / dialog reset | MVP2 |
| 8 | `too-broad` | ana_all | Ticket "ROAS từ đầu năm" | Banner Quá rộng + 2 chip; `est_cost` đỏ; Approve tắt; bấm chip → ReviseDialog điền sẵn | MVP2 |
| 9 | `compare-period` | ana_all | Ticket "ROAS tháng 10 so với tháng 9" | 4 thẻ **Mẫu** gom theo kỳ, tham số có Kỳ so sánh, op có `compare_period`; Approve bật ngay | MVP2 |
| 10 | `grain-error` / `source-error` | ana_all | Approve ticket `[demo] grain` | Banner **Lỗi khi chạy** theo `error.code`, nút Approve ẩn; Manager badge **Lỗi khi chạy** + câu "Analyst đang xử lý" | MVP2 |
| 11 | `409` | ana_all | Dev panel "Giả lập Analyst khác vừa revise" → Approve | `StaleBanner` + Tải lại; nút khóa tới khi tải lại; sau tải lại thấy revision mới | MVP2 |
| 12 | Gate 2 | ana_all | #4 Approve | Cùng URL chuyển A2: check pass, lời diễn giải sửa được, bảng 4 dòng, **TikTok Awareness ⚑ đầu bảng**, ▲ / ▼ đúng, câu ngưỡng "≥ 5,5 (trung vị 4 campaign)…", bảng thô thu gọn | MVP3 |
| 13 | Sửa lời + publish | ana_all → mgr_01 | Sửa 1 câu → Approve & gửi; Manager mở ticket | Body có `edited_summary`; M2: lời đã sửa, thẻ số (1 ⚑ / 4 / 5,5), biểu đồ, bảng, câu ngưỡng, 2 thẻ nguồn **không SQL**, "Duyệt bởi ana_all" | MVP3 |
| 14 | `number-check-failed` | ana_all | Approve `[demo] number` | A2: chip Number check ✕, banner "hãy tự viết lời", ô trống viền đỏ, Approve tắt tới khi nhập | MVP3 |
| 15 | `variant-min-order` | ana_all | Ticket "chỉ tính đơn từ 500k" | Banner biến thể; `q_sales_1` viền cam, diff dòng `+` xanh, `variant_reason`; "Đã kiểm tra 0/1", Approve tắt → tick → bật; body có `confirmed_variants: ["q_sales_1"]` | MVP3 |
| 16 | Revise ở Gate 2 | ana_all | Ở A2 bấm Revise | Ticket về `awaiting_plan_approval`, `GateSwitch` hiện A1 revision mới | MVP3 |

## 5. Definition of Done (mỗi PR frontend)

- [ ] Khớp [wireframe.md](../wireframe-ui-flow/wireframe.md) (ghi số mục W x.y trong mô tả PR) và chạy được với mock.
- [ ] Không `fetch` trong component; không sửa tay `lib/contract.ts`; component Manager không đọc `plan` / `draft_report`.
- [ ] `npm run lint`, `npm run typecheck`, `npm run test` qua. Selector / engine mới có test.
- [ ] Chạy lại các dòng checklist mục 4 bị ảnh hưởng, ghi số vào mô tả PR.
- [ ] Nút chỉ có icon có `aria-label`; điều hướng bằng bàn phím (Tab, Enter, Esc đóng dialog).
- [ ] Không lỗi / cảnh báo console ở dev.

## 6. Rủi ro

| Rủi ro | Giảm thiểu |
|---|---|
| Backend `/tickets*` chưa có tới MVP2 | Toàn bộ UI chạy mock; BFF chỉ là proxy mỏng, tích hợp nhanh khi có |
| Contract đổi (tên cột, field "số tạm", `priority`, mã lỗi 422) | Thứ tự `api_contract.md` → `types.ts` → `sync:contract`; typecheck báo chỗ cần sửa. Câu hỏi mở ở [state-machine mục 6](../frontend/state-machine.md#6-câu-hỏi-mở-cho-backend-chốt-khi-tích-hợp) |
| Demo 2 vai trên 1 máy lẫn user | Mock: user theo tab (sessionStorage). BFF: dùng 2 trình duyệt / tab ẩn danh; `UserSwitcher` luôn hiện user hiện tại |
| Polling 10 s làm Manager thấy cập nhật chậm khi demo | Nút "Làm mới" cạnh danh sách; refetch khi tab được focus |
| Số liệu mock là placeholder | Không hard-code số trong component / test UI; test dùng fixture, không so chuỗi số cố định ngoài selector |
