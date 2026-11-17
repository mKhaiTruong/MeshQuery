# Wireframe thô cho MVP (bổ sung cho Figma)

> Bổ sung các màn [wireframe.md](../wireframe-ui-flow/wireframe.md) còn `[Đề xuất]` nhưng **chặn việc code hôm nay**.
> Style (màu, font, sidebar) lấy theo màn 01 đã có trên Figma. Dữ liệu ví dụ lấy từ [mock](contract/mocks/).

## 0. Phạm vi MVP

| Hạng mục | 16/11 (mock) | 17/11 (API thật) | Sau MVP |
|---|---|---|---|
| App Shell (sidebar, top bar), 01 Trang chủ | ✅ | ✅ | |
| Trang hội thoại: 02 / 02b / 03 / 04 | ✅ | ✅ | |
| Chọn user giả lập (thay cho đăng nhập) | ✅ | ✅ header `X-Demo-User` | Đăng nhập thật |
| "Gần đây" + badge Chờ duyệt | ✅ | ✅ | Đổi tên / xóa |
| 👍/👎, xuất CSV ở 03 | CSV ✅, 👍/👎 chỉ UI | 👍/👎 gọi API | |
| SSE stepper thời gian thực | Mock bằng timer | Snapshot trước, SSE nếu kịp | |
| 05 Catalog, 06 Lịch sử, 07 Quản trị domain, ⌘K | Trang placeholder "Sắp ra mắt" | | ✅ |
| Nút `?`, avatar menu | Không | | ✅ |

## 1. Chọn user giả lập (thẻ người dùng ở sidebar)

Bấm `›` ở thẻ người dùng, menu bật lên. Đổi user thì reload danh sách "Gần đây" và quyền domain.

```
┌──────────────────────────────┐
│ Đăng nhập với vai trò (demo)  │
│ ● Minh Hoàng · Business Mgr   │
│   2 domain                    │
│ ○ Lan Phạm · Data Analyst     │
│   chỉ Gọi xe                  │
│ ○ Hùng Trần · Domain Owner    │
│   Bán ô tô                    │
└──────────────────────────────┘
 (MH) Minh Hoàng            ›
      Business Manager
```

## 2. Dropdown nguồn dữ liệu (01), theo ADR-002

```
┌─────────────────────────────────┐
│ ✓ Tất cả nguồn được cấp         │
│   Bán ô tô                       │
│   Dịch vụ gọi xe                 │
│ 🔒 Bán ô tô   (Lan: chưa cấp)    │ ← disabled, tooltip "Bạn chưa được cấp quyền domain này"
└─────────────────────────────────┘
```

## 3. Trang hội thoại: khung chung

```
┌ Sidebar ┬─────────────────────────────────────────────────────────────┐
│         │ Workspace / So sánh doanh thu theo khu vực quý II            │
│         ├─────────────────────────────────────────────────────────────┤
│         │                     ┌──────────────────────────────────────┐ │
│         │                     │ So sánh doanh thu bán ô tô và gọi xe │ │ ← bubble user
│         │                     │ theo khu vực trong quý II            │ │
│         │                     └──────────────────────────────────────┘ │
│         │ ✦ [Turn card — nội dung theo status, mục 4–7]               │
│         │                                                              │
│         ├─────────────────────────────────────────────────────────────┤
│         │ [Hỏi tiếp…                                ] [Nguồn ▾] [➤]   │ ← khóa khi processing/awaiting/running
└─────────┴─────────────────────────────────────────────────────────────┘
```

## 4. 02: Đang xử lý (stepper)

```
✦ MeshQuery đang xử lý
  ✓ 1 Phân tích câu hỏi          So sánh doanh thu 2 lĩnh vực theo khu vực, quý II/2026
  ✓ 2 Tra cứu danh mục dữ liệu   Tìm thấy 2 data product: car_sales.orders, ride_hailing.trips
  ◌ 3 Lập kế hoạch truy vấn      (spinner)
  ○ 4 Kiểm tra quyền & ngân sách
  ─ ─ ─ ⏸ Chờ bạn duyệt kế hoạch ─ ─ ─
  ○ 5 Chạy truy vấn
  ○ 6 Kiểm tra & ghép dữ liệu
  ○ 7 Viết & đối chiếu câu trả lời
```
Ký hiệu: ✓ done · ◌ running · ○ pending · ✕ failed · – skipped. Sau khi xong (03) thì stepper thu gọn thành 1 dòng "✓ 7 bước · 3,2 s ▸".

## 5. 02b: Duyệt kế hoạch (quan trọng nhất)

```
┌ Kế hoạch truy vấn · v1 ─────────────────────── Chưa truy vấn nào được chạy ┐
│                                                                              │
│ ┌ ① Bán ô tô ───────────────────────────────────────────── MySQL ┐          │
│ │ Doanh thu bán ô tô theo tháng × khu vực                         │          │
│ │ Chỉ số  Doanh thu bán ô tô ⓘ                                     │          │ ← ⓘ = definition
│ │ Lọc     [Quý II/2026 (01/04 – 30/06)] [Đơn đã giao]              │          │
│ │ Bảng    car_sales.orders, car_sales.dealers                     │          │
│ │ ▸ SQL  [READ-ONLY]                                               │          │ ← chỉ hiện nếu có sql
│ └──────────────────────────────────────────────────────────────────┘          │
│ ┌ ② Dịch vụ gọi xe ─────────────────────────────────── Postgres ┐          │
│ │ …                                                               │          │
│ └──────────────────────────────────────────────────────────────────┘          │
│                                                                              │
│ ⇄ Ghép theo: tháng × region_code (mã khu vực dùng chung)                     │
│ Ngân sách: 2 / 4 truy vấn                                                    │
│                                                                              │
│ [✓ Approve — chạy truy vấn]   [✎ Sửa (còn 3 lần)]   [✕ Reject]               │
└──────────────────────────────────────────────────────────────────────────────┘
```

Bấm **Sửa**, ô góp ý mở ngay trong card:
```
│ Góp ý cho Agent (bắt buộc)                                                  │
│ ┌──────────────────────────────────────────────────────────────────────┐   │
│ │ Chỉ xem Hà Nội và TP.HCM                                             │   │
│ └──────────────────────────────────────────────────────────── 24/500 ─┘   │
│ [Gửi góp ý — lập lại kế hoạch]  [Hủy]                                       │
```
- Plan v2 hiện badge **"v2 · đã áp dụng góp ý: …"**, bộ lọc mới được highlight.
- Sau khi Approve: card thu gọn thành "✓ Đã duyệt kế hoạch v2 lúc 14:05 ▸", stepper chạy tiếp bước 5–7.
- Sau khi Reject: "✕ Đã hủy — không truy vấn nào được chạy".
- Gặp 409 `plan_stale`: "Kế hoạch không còn hiệu lực" + [Hỏi lại].

### 5b. 02b khi thiếu quyền một phần (ADR-002, 2b)

Ví dụ Lan (chỉ được cấp Gọi xe) hỏi câu liên domain:
```
┌ Kế hoạch truy vấn · v1 ─────────────────────── Chưa truy vấn nào được chạy ┐
│                                                                              │
│ ┌ ① Bán ô tô ──────────────────────────────────── ⛔ Không có quyền ┐      │ ← card xám, viền đỏ nhạt
│ │ Doanh thu bán ô tô theo tháng × khu vực                           │      │
│ │ Bạn chưa được cấp quyền domain Bán ô tô. Câu con này sẽ KHÔNG chạy.│      │
│ │ Liên hệ: Hùng Trần (Domain Owner) · Đã ghi audit log #aud_…       │      │ ← không hiện SQL, bảng, bộ lọc
│ └────────────────────────────────────────────────────────────────────┘      │
│ ┌ ② Dịch vụ gọi xe ─────────────────────────────────── Postgres ┐          │
│ │ … (như bình thường)                                              │          │
│ └──────────────────────────────────────────────────────────────────┘          │
│                                                                              │
│ ⇄ Không ghép: chỉ còn 1 domain được phép (Dịch vụ gọi xe)                    │
│ Ngân sách: 1 / 4 truy vấn                                                    │
│                                                                              │
│ [✓ Chỉ chạy phần được phép (1/2)]   [✎ Sửa (còn 3 lần)]   [✕ Reject]        │
└──────────────────────────────────────────────────────────────────────────────┘
```
Kết quả ở 03 có banner vàng trên cùng: **"Đã bỏ qua domain Bán ô tô do chưa được cấp quyền."**, chỉ có số liệu Gọi xe
(highlight, biểu đồ 1 series, bảng, nguồn, SQL đều chỉ của domain được phép).

## 6. 03: Kết quả

```
┌───────────────────────────────────────────────────────────────────────────┐
│ ✓ 7 bước · 3,2 s ▸    Số liệu lúc 14:05 16/11/2026                         │
│                                                                            │
│ Trong quý II/2026, TP.HCM dẫn đầu cả hai mảng: bán ô tô đạt 538,2 tỷ…      │
│                                                                            │
│ ┌ Doanh thu bán ô tô ┐ ┌ Doanh thu gọi xe ┐ ┌ Khu vực dẫn đầu ┐           │
│ │ 1.047,1 tỷ          │ │ 158,8 tỷ          │ │ TP.HCM           │           │
│ └─────────────────────┘ └───────────────────┘ └──────────────────┘           │
│                                                                            │
│ [Biểu đồ | Bảng]                                                           │
│  ▇▇ ▇          grouped bar: x = khu vực, 2 series theo domain              │
│                                                                            │
│ Nguồn  [car_sales.orders] [car_sales.dealers] [ride_hailing.trips]  → /catalog
│ ▸ Định nghĩa chỉ số (2)                                                     │
│ ▸ Xem truy vấn SQL (2)  [READ-ONLY]                                         │
│                                                                            │
│ 👍 👎                                        [⬇ Xuất CSV]                  │
└───────────────────────────────────────────────────────────────────────────┘
```
Nếu `from_cache = true`, thêm badge "Từ cache". Nếu có `warnings` hoặc `skipped_domains`, hiện banner vàng phía trên câu trả lời.

## 7. 04: Lỗi (một khung chung, nội dung đổi theo `kind`)

```
┌ ⚠ <tiêu đề theo kind> ─────────────────────────────────────────────────────┐
│ <message (markdown)>                                                        │
│ <khối riêng theo kind>                                                      │
│ <chip gợi ý / nút hành động>                                                │
└─────────────────────────────────────────────────────────────────────────────┘
```

| `kind` | Màu | Tiêu đề | Khối riêng | Hành động |
|---|---|---|---|---|
| `clarify` | Trung tính (xanh) | Bạn muốn xem cụ thể hơn? | — | Chip `options` |
| `unsafe_request` | Đỏ | Chỉ hỗ trợ truy vấn đọc | — | — |
| `out_of_scope` | Xám | Ngoài phạm vi dữ liệu | Danh sách domain hỗ trợ | Chip `suggestions` |
| `too_broad` | Vàng | Câu hỏi quá rộng | Thanh budget 9/4 | Chip `suggestions` |
| `forbidden` (mọi domain bị chặn) | Đỏ | Không có quyền truy cập | Domain bị chặn · "Đã ghi audit log #aud_…" · Owner: Hùng Trần | — |
| `source_unavailable` | Vàng | Nguồn dữ liệu không sẵn sàng | Bảng thô `partial_results` | [Thử lại] |
| `grain_check_failed` | Vàng | Không ghép được dữ liệu | Bảng thô **từng domain** (tab theo domain) + SQL + nguồn | [⬇ CSV] |
| `number_check_failed` | Vàng | Chưa diễn giải được | Bảng thô + SQL + nguồn | [⬇ CSV] |
| `internal` | Đỏ | Đã có lỗi hệ thống | `trace_id` | [Thử lại] |

## 8. Sidebar "Gần đây"

```
GẦN ĐÂY
HÔM NAY
  So sánh doanh thu theo khu vực…
  Hiệu quả kinh doanh quý II   [Chờ duyệt]   ← badge vàng khi last_status = awaiting_approval
HÔM QUA
  Doanh thu từng ngày từ 2020   ⚠
```
