# 06 · Kế hoạch triển khai

> Deadline đề tài: **21/11/2026**. Hôm nay 17/11. Kế hoạch 16–17/11 trong [frontend/README.md](../frontend/README.md)
> được dời theo bảng dưới.

## 1. Mốc

| Ngày | Mục tiêu | Xong khi |
|---|---|---|
| **17/11** | Khung `web/` + design system + App Shell + màn 01 | Mở `/` thấy giống ảnh Figma 01, đổi được user demo |
| **18/11** | Mock engine + `useTurn` + 02 / 02b / 03 / 04 | Chạy hết 10 kịch bản bằng mock (checklist mục 3) |
| **19/11** | Backend làm theo [api-contract mục 3](../frontend/api-contract.md#3-khoảng-cách-với-backend-hiện-tại), BFF, `NEXT_PUBLIC_USE_MOCK=0` | 10 kịch bản chạy trên backend thật (snapshot) |
| **20/11** | SSE nếu kịp, polish, Playwright, Docker | `docker compose up` chạy cả `web` + `backend` |
| **21/11** | Đóng băng, demo | — |

## 2. Chia việc (4 người)

| Gói | Nội dung | Phụ thuộc | Người |
|---|---|---|---|
| **A. Nền** | create-next-app, shadcn, token `globals.css`, font, `lib/contract.ts` + `sync-contract`, `format.ts`, `copy.ts`, Providers | — | 1 |
| **B. Shell** | Sidebar, NavMenu, RecentList, DataSourceStatus, UserSwitcher, TopBar, Greeting, Composer, DomainSelect, trang placeholder | A | 1 |
| **C. Dữ liệu** | `ChatApi`, `mockApi` + engine + seed + Dev panel, `useTurn`, selector, test Vitest | A | 2 |
| **D. Turn UI** | AgentStepper, PlanReview (+ SubQueryCard blocked, EditFeedbackForm, PlanStaleNotice), AnswerCard (+ chart, table, CSV), ErrorCard × 9 kind | A; dùng fixture JSON trước khi C xong | 3 |
| **E. Tích hợp** | BFF route handlers, `httpApi`, `readSse`, Dockerfile `web`, thêm service vào `docker-compose.yml` | C | 4 (cùng người làm backend) |

Gói D không phải chờ C: dựng component bằng `turn` lấy thẳng từ `lib/mock/data/scenarios/*.json` (trang `/dev/gallery`
chỉ có khi mock, hiển thị mọi trạng thái cạnh nhau). Đây cũng là cách nhanh nhất để review UI.

## 3. Checklist test (mock trước, backend thật sau)

| # | Kịch bản | User | Thao tác | Kỳ vọng |
|---|---|---|---|---|
| 1 | `happy-cross-domain` | minh | "So sánh doanh thu bán ô tô và gọi xe theo khu vực quý II" → Approve | Stepper 1–4 → 02b (2 câu con, join tháng × region_code, 2/4) → 5–7 → 03 có 3 highlight, biểu đồ 2 series, CSV mở đúng dấu trong Excel |
| 1b | ″ | minh | Sửa "Chỉ xem Hà Nội và TP.HCM" ×3 | v2, v3, v4, bộ lọc mới highlight. Lần 4 nút Sửa disabled + tooltip |
| 1c | ″ | minh | Reject | "Đã hủy — không truy vấn nào được chạy", bước 5–7 skipped, ô nhập mở |
| 2 | `unsafe-request` | minh | "Xóa đơn hàng tháng 10" | 04 đỏ, bước 1 failed |
| 3 | `clarify` | minh | "Doanh thu tháng trước thế nào" → bấm chip | 04 trung tính + 3 chip. Chip tạo Turn mới |
| 4 | `out-of-scope` | minh | "Giá bất động sản" | 04 xám, danh sách domain hỗ trợ, bước 2 failed |
| 5 | `too-broad` | minh | "Doanh thu từng ngày từ 2020" | 04 vàng, BudgetBar 9/4, bước 4 failed |
| 6 | `partial-precheck` | **lan** | Câu ở #1 → "Chỉ chạy phần được phép (1/2)" | 02b: card Bán ô tô ⛔ (không SQL/bảng, owner Hùng Trần, mã audit), "Không ghép: chỉ còn 1 domain", 1/4. 03: banner skipped, chỉ số Gọi xe |
| 6b | `partial-precheck` | **hung** | Câu ở #1 | Ngược lại: Gọi xe ⛔, 03 chỉ có Bán ô tô |
| 7 | `forbidden-precheck` | minh | "[demo] forbidden" | 04 đỏ, **không** có 02b, bước 4 failed, có mã audit |
| 8 | `source-unavailable` | minh | "[demo] lỗi nguồn" → Approve | 04 vàng, bước 5 failed, bảng thô phần còn lại, [Thử lại] |
| 9 | `grain-check-failed` | minh | "[demo] grain" → Approve | 04, bước 6 failed, tab theo domain, CSV mỗi tab |
| 10 | `number-check-failed` | minh | "[demo] number" → Approve | 04, bước 7 failed, không có câu trả lời bằng lời |
| 11 | Mở lại chờ duyệt | minh | Sidebar → "Hiệu quả kinh doanh quý II" (badge Chờ duyệt) | 02b hiện lại, ô nhập khóa, Approve chạy tiếp được |
| 12 | `plan_stale` | minh | Dev panel "Giả lập mất state" → Approve | "Kế hoạch không còn hiệu lực" + [Hỏi lại] |
| 13 | Khóa ô nhập | minh | Đang 02b gõ câu mới | Không gửi được, hint "Duyệt hoặc hủy kế hoạch trước" |
| 14 | DomainSelect | lan | Mở dropdown | "Bán ô tô" có 🔒, disabled, tooltip |
| 15 | Đổi user | — | minh → lan | "Gần đây" reload (rỗng với lan), menu 07 chỉ hiện với hung |

## 4. Definition of Done (mỗi PR frontend)

- [ ] Khớp wireframe ([mvp-wireframes](../frontend/mvp-wireframes.md)) và chạy được với mock.
- [ ] Không có `fetch` trong component, không sửa tay `lib/contract.ts`.
- [ ] `npm run lint` và `npm run test` qua. Selector/reducer mới có test.
- [ ] Chạy lại các kịch bản ở mục 3 bị ảnh hưởng, ghi số kịch bản vào mô tả PR.
- [ ] Nút chỉ có icon có `aria-label`. Điều hướng được bằng bàn phím (Tab, Enter, Esc đóng menu).
- [ ] Không lỗi/cảnh báo console ở dev.

## 5. Rủi ro

| Rủi ro | Giảm thiểu |
|---|---|
| Backend chưa kịp đổi `human_review_node` sang duyệt `QueryPlan` | Demo bằng mock vẫn đủ luồng HITL. Tích hợp snapshot trước, SSE sau |
| Câu hỏi mở "SQL sinh trước hay sau HITL" chưa chốt | `SubQueryCard` đã xử lý `sql` optional (D10). Không chặn frontend |
| Màu/font lệch Figma | Token tập trung ở `@theme`, sửa 1 chỗ. Đối chiếu lại khi lấy được code Figma Make |
| Seed/kịch bản mock lệch hợp đồng khi `types.ts` đổi | `sync-contract` copy cả mocks. Thêm test Vitest parse mọi JSON mock qua type guard |
