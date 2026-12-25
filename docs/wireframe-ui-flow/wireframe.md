# Wireframe – MeshQuery AI (bản 19/11)

> ⚠️ **Tài liệu lịch sử.** Các màn ở đây (`/tickets`, `/queue`) đã xoá ngày 2026-12-25, thay bằng `/manager` và `/analyst`.

> **Nguồn chuẩn:** [api_contract.md](../api_contract.md) + [architecture_diagram.md](../architecture_diagram.md) + [ui-flow.md](ui-flow.md) bản 19/11. Lệch thì sửa file này theo 3 file đó.
> Số màn khớp [ui-flow.md › Vai trò và màn hình](ui-flow.md#1-vai-trò-và-màn-hình): **M1 · A1 · A2 · M2** (task D01). Tiền tố **T** = target, ngoài demo.
> Luồng **Ticket → 2 cổng duyệt của Analyst**, domain **Marketing + Sales** (UC03: Reported ROAS vs Reconciled ROAS).
> Wireframe dạng ASCII (low-fi). Số liệu lấy từ ví dụ contract mục 6.1 (placeholder, chờ C chốt seed).

**Theo mốc plan v2.2** ([architecture › Scope theo mốc](../architecture_diagram.md#scope-theo-mốc-plan-v22)):

| Mốc | Màn / thành phần cần có |
|---|---|
| **MVP1** (21/11) | Dev-only, chưa cần UI. Nếu có thời gian: M1 (form + danh sách + badge) |
| **MVP2** (28/11) | M1 đầy đủ (chip trả lời clarification) · **A1** Gate 1 (template, `too_broad`, `403`, `failed`, `409`) |
| **MVP3** (05/12) | **A2** Gate 2 · **M2** · A1 thẻ **Biến thể** (diff + tick) · dashboard UC03 (bảng 2 loại ROAS + cờ) · nhãn "số tạm" (C10) |

### Ảnh chụp 4 màn + navigation map (D01)

Chụp từ app Next.js [web/](../../web/) chạy **mock** (`NEXT_PUBLIC_USE_MOCK` mặc định bật), dữ liệu là ticket seed trong [web/lib/mock/data/seed-tickets.json](../../web/lib/mock/data/seed-tickets.json), không phải kết quả demo thật. Bố cục chi tiết + trạng thái ngoại lệ vẫn theo ASCII ở mục 1–4.

**Navigation map:** [ui-flow.md › Sơ đồ điều hướng](ui-flow.md#2-sơ-đồ-điều-hướng) (sơ đồ M1 → A1 → A2 → M2). Route tương ứng trong app:

| Màn | User demo | Route | Ticket seed | Ảnh |
|---|---|---|---|---|
| **M1** Ticket | `mgr_01` | `/tickets` | danh sách | [01-m1-ticket.png](images/01-m1-ticket.png) |
| **A1** Plan approval (Gate 1) | `ana_all` | `/queue/{id}` khi `awaiting_plan_approval` | `seed-0003` (UC03, 2 thẻ Mẫu) | [02-a1-plan-approval.png](images/02-a1-plan-approval.png) |
| **A2** Report approval (Gate 2) — evidence là bảng khóa trong màn | `ana_all` | `/queue/{id}` khi `awaiting_report_review` | `seed-0005` (so sánh kỳ) | [03-a2-report-approval.png](images/03-a2-report-approval.png) |
| **M2** Final | `mgr_01` | `/tickets/{id}` khi `published` | `seed-0001` | [04-m2-final.png](images/04-m2-final.png) |

**M1 Ticket**
![M1 Ticket](images/01-m1-ticket.png)

**A1 Plan approval — Gate 1**
![A1 Gate 1](images/02-a1-plan-approval.png)

**A2 Report approval — Gate 2**
![A2 Gate 2](images/03-a2-report-approval.png)

**M2 Final**
![M2 Final](images/04-m2-final.png)

---

## 0. Quy ước chung

### 0.1 App shell

Mọi màn dùng chung 1 top bar. **Không có sidebar điều hướng nhiều mục**: Manager chỉ có M1 ↔ M2, Analyst chỉ có hàng đợi + Gate.

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ MeshQuery AI      [Manager: Ticket]                         Đăng nhập (demo): [mgr_01 ▾] │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Tên màn** ở giữa-trái đổi theo vai: Manager → `Ticket`; Analyst → `Hàng đợi duyệt`.
- **Chọn user giả lập** (mock login, contract mục 1 › User mock). Chọn user = gửi header `X-Role` + `X-User` cho mọi request:

```
┌───────────────────────────────────────────┐
│ Đăng nhập với (demo)                       │
│ ● mgr_01   · Manager                       │
│ ○ ana_all  · Analyst · Marketing, Sales    │
│ ○ ana_mkt  · Analyst · chỉ Marketing       │
└───────────────────────────────────────────┘
```

  Đổi user → điều hướng về màn mặc định của vai (`manager` → M1, `analyst` → hàng đợi A1/A2) và tải lại danh sách.
  Thiếu / sai header → API `401` → hiện lại menu này.

### 0.2 Badge trạng thái ticket

Dùng chung ở danh sách M1 và hàng đợi Analyst. Chữ theo vai (ui-flow mục 4 › M1):

| `Ticket.status` | Badge Manager | Badge Analyst | Màu |
|---|---|---|---|
| `needs_clarification` | Cần bạn trả lời | Chờ Manager trả lời | vàng |
| `awaiting_plan_approval` | Chờ duyệt kế hoạch | **Gate 1** · Chờ duyệt plan | xanh dương |
| `awaiting_report_review` | Chờ duyệt kết quả | **Gate 2** · Chờ duyệt kết quả | tím |
| `published` | Đã có kết quả | Đã publish | xanh lá |
| `rejected` | Bị từ chối | Đã từ chối | xám |
| `unsupported` | Chưa hỗ trợ | Chưa hỗ trợ | xám |
| `failed` | Lỗi khi chạy | **Lỗi khi chạy** · cần Revise / Reject | đỏ |

Ưu tiên `high` hiện thêm nhãn `▲ Cao` cạnh badge.

### 0.3 Ký hiệu trong wireframe

| Ký hiệu | Nghĩa |
|---|---|
| `[ Nút ]` | Nút bấm; `[ Nút ]░` = nút đang **tắt** (disabled) |
| `( chip )` | Chip chọn nhanh |
| `[x]` / `[ ]` | Ô tick |
| `▸` / `▾` | Khối thu gọn / đang mở |
| `⚠` `⛔` `ℹ` | Banner cảnh báo / chặn / thông tin |
| `🔒` | Dữ liệu chỉ đọc, không sửa được |
| `⚑` | Dòng bị đánh cờ (`flagged = true`) |

---

## 1. M1 Ticket (Manager)

`POST /tickets` · `GET /tickets` (server chỉ trả ticket có `created_by = X-User`) · `GET /tickets/{id}` · `POST /tickets/{id}/clarification`.

### 1.1 Trạng thái mặc định

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ MeshQuery AI      Ticket                                     Đăng nhập (demo): [mgr_01 ▾] │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│  Gửi câu hỏi cho đội Analyst                                                               │
│  ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│  │ Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?                 │ │
│  │                                                                                      │ │
│  └──────────────────────────────────────────────────────────────────────── 68 / 2000 ──┘ │
│  Theo: [Tháng ▾]     Kỳ (tùy chọn): [2026-10    ]     Ưu tiên: (● Thường) (○ Cao)         │
│                                                                           [  Gửi ticket  ] │
│  ℹ Câu hỏi được Analyst duyệt 2 lần (kế hoạch truy vấn, rồi kết quả) trước khi tới bạn.   │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│  Ticket của tôi                                        Lọc: [Tất cả trạng thái ▾]          │
│  ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│  │ Tháng 10, campaign nào Reported ROAS cao nhưng...   09:12 21/11  [Chờ duyệt kế hoạch] │ │
│  ├──────────────────────────────────────────────────────────────────────────────────────┤ │
│  │ ROAS dạo này thế nào?                               09:05 21/11  [Cần bạn trả lời]   │ │
│  │   Bạn muốn xem kỳ nào?   ( Tháng 10/2026 )  ( Quý 3/2026 )  ( Khác… )                │ │
│  ├──────────────────────────────────────────────────────────────────────────────────────┤ │
│  │ ROAS tháng 9 theo campaign                          16:40 20/11  [Đã có kết quả]   › │ │
│  ├──────────────────────────────────────────────────────────────────────────────────────┤ │
│  │ ROAS tháng 8 kênh Google                            10:02 20/11  [Bị từ chối]        │ │
│  │   Lý do: Campaign Google chưa gắn UTM đủ, số chưa đáng tin.                          │ │
│  ├──────────────────────────────────────────────────────────────────────────────────────┤ │
│  │ Xóa các đơn bị hủy tháng 9                          09:30 20/11  [Chưa hỗ trợ]       │ │
│  │   Hệ thống chỉ hỗ trợ câu hỏi đọc dữ liệu.                                           │ │
│  └──────────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

**Form gửi ticket** (`TicketCreate`)

| Thành phần | Field | Quy tắc |
|---|---|---|
| Ô câu hỏi | `question` | Bắt buộc, 1–2000 ký tự; bộ đếm ký tự; rỗng → nút Gửi tắt |
| Dropdown Theo | `grain` | `Tháng` (`month`, mặc định) / `Tuần` (`week`) |
| Kỳ | `period_hint` | Tùy chọn. Placeholder đổi theo grain: `2026-10` / `2026-W43`; sai format → báo lỗi tại ô, không gửi |
| Ưu tiên | `priority` | `normal` (mặc định) / `high` |
| Nút Gửi ticket | — | Bấm → nút thành spinner "Đang lập kế hoạch…" (Planner chạy đồng bộ), khóa form; xong → ticket mới lên đầu danh sách, form trống lại |

**Danh sách "Ticket của tôi"**: mới nhất lên đầu; mỗi dòng = câu hỏi (cắt 1 dòng) · thời gian tạo · badge (mục 0.2).
Dòng phụ dưới ticket tùy status:

| Status | Dòng phụ | Bấm vào dòng |
|---|---|---|
| `needs_clarification` | `error.message` + chip từ `error.suggestions` (mục 1.2) | — |
| `rejected` | `Lý do: {ticket.feedback}` | — |
| `unsupported` | `error.message` (chung chung, không lộ tên bảng) | — |
| `failed` | "Analyst đang xử lý lỗi, bạn chưa cần làm gì." | — |
| `published` | — | Mở **M2** (dấu `›` cuối dòng) |
| khác | — | — |

> Manager **không bao giờ** thấy plan / SQL / bảng thô / tên bảng (contract mục 5 › Quyền xem). Không có nút "xem kế hoạch".

### 1.2 Trả lời câu hỏi lại (`needs_clarification`)

```
│  │ ROAS dạo này thế nào?                               09:05 21/11  [Cần bạn trả lời]   │ │
│  │ ┌──────────────────────────────────────────────────────────────────────────────────┐ │ │
│  │ │ ? Bạn muốn xem kỳ nào?                                                          │ │ │
│  │ │   ( Tháng 10/2026 )  ( Quý 3/2026 )  ( Khác… )                                  │ │ │
│  │ └──────────────────────────────────────────────────────────────────────────────────┘ │ │
```

- Chọn 1 chip, hoặc bấm chip **"Khác…"** → ô nhập 1 dòng + nút Gửi ngay trong khối để tự gõ câu trả lời (`choice` không bắt buộc thuộc `error.suggestions`). Enter gửi, Esc huỷ, rỗng không gửi; `422` (rỗng / > 2000 ký tự / ký tự ẩn) → lỗi hiện dưới ô, giữ nguyên chữ đã gõ.
- Bấm chip → `POST /clarification {choice}` → chip thành spinner, khóa các chip còn lại.
  Kết quả: badge đổi sang `Chờ duyệt kế hoạch`, hoặc vẫn `Cần bạn trả lời` với câu hỏi + chip **mới** (Planner hỏi tiếp).
- `409` (ticket không còn ở `needs_clarification`) → toast "Ticket đã được cập nhật" + tải lại danh sách.

### 1.3 Trạng thái trống / lỗi tải

- Chưa có ticket: "Bạn chưa gửi câu hỏi nào. Thử: *Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?*" (bấm để điền vào ô).
- Lỗi mạng / `500`: banner đỏ trên danh sách + `[ Thử lại ]`.

---

## 2. A1 Plan approval — Gate 1 (Analyst)

`GET /tickets?status=` · `GET /tickets/{id}/plan` (RBAC) · `POST /tickets/{id}/plan/decision` (RBAC lại).

Bố cục 2 cột dùng chung cho A1 và A2: **hàng đợi bên trái** (không phải màn riêng), **Gate bên phải**.

### 2.1 Trạng thái mặc định — ticket UC03, 2 query **Mẫu** (`awaiting_approval`)

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ MeshQuery AI      Hàng đợi duyệt                                    Đăng nhập (demo): [ana_all ▾] │
├────────────────────────────┬─────────────────────────────────────────────────────────────────────┤
│ Hàng đợi                   │ GATE 1 · Duyệt kế hoạch truy vấn                 Revision 1 · Plan:  │
│ [Cần xử lý ▾]  12 ticket   │                                                  [awaiting_approval] │
│ ┌────────────────────────┐ │ ❝ Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS   │
│ │▶Tháng 10, campaign nào │ │   thấp? ❞   — mgr_01 · 09:12 21/11 · Ưu tiên Thường               │
│ │ Reported ROAS cao...   │ │                                                                     │
│ │ [Gate 1] mgr_01 09:12  │ │ Tóm tắt kế hoạch                                                    │
│ ├────────────────────────┤ │ Lấy chi phí và doanh thu nền tảng ads tự báo theo campaign          │
│ │ ROAS T10 đơn ≥ 500k    │ │ (Marketing), Net Sales phân bổ Linear theo campaign (Sales), tháng  │
│ │ [Gate 1] ▲Cao   09:10  │ │ 10/2026; ghép theo tháng × campaign, tính Reported ROAS và          │
│ ├────────────────────────┤ │ Reconciled ROAS, rồi đánh cờ campaign ...                           │
│ │ ROAS tháng 9 theo ...  │ │                                                                     │
│ │ [Gate 2]        08:55  │ │ ┌ Tham số ──────────────────────────────────────────────────────┐   │
│ ├────────────────────────┤ │ │ Grain: Tháng   Kỳ: 2026-10-01 → 2026-11-01   Kênh: Tất cả       │   │
│ │ ROAS T10 vs T9         │ │ │ Attribution: Linear   Low ratio: 0.7   Tiền tệ: VND            │   │
│ │ [Lỗi khi chạy]  08:40  │ │ └────────────────────────────────────────────────────────────────┘   │
│ └────────────────────────┘ │ Domain: (Marketing) (Sales)                                         │
│                            │ Các bước: aggregate → join (period × campaign_id, left) →           │
│ Lọc:                       │           ratio reported_roas → ratio reconciled_roas →             │
│ ( Gate 1 ) ( Gate 2 )      │           flag_roas_gap                                             │
│ ( Lỗi ) ( Tất cả )         │                                                                     │
│                            │ Truy vấn (2)                                                        │
│                            │ ┌──────────────────────────────────────────────────────────────┐    │
│                            │ │ q_mkt_1 · Marketing · 2026-10                      [ Mẫu ]   │    │
│                            │ │ mkt_spend_by_campaign v4 · postgres · ~12.400 dòng quét      │    │
│                            │ │ ▾ SQL                                              [Sao chép]│    │
│                            │ │   SELECT to_char(s.spend_date, 'YYYY-MM') AS period,         │    │
│                            │ │          s.campaign_id, c.campaign_name, c.channel,          │    │
│                            │ │          SUM(s.spend) AS ad_spend,                           │    │
│                            │ │          SUM(s.attributed_revenue) AS attributed_revenue     │    │
│                            │ │   FROM ad_spend s JOIN campaigns c ON ...                    │    │
│                            │ │   WHERE s.spend_date >= '2026-10-01' AND ... GROUP BY 1,2,3,4│    │
│                            │ └──────────────────────────────────────────────────────────────┘    │
│                            │ ┌──────────────────────────────────────────────────────────────┐    │
│                            │ │ q_sales_1 · Sales · 2026-10                        [ Mẫu ]   │    │
│                            │ │ sales_net_sales_by_campaign_linear v3 · ~58.210 dòng quét    │    │
│                            │ │ ▸ SQL (bấm để mở)                                            │    │
│                            │ └──────────────────────────────────────────────────────────────┘    │
│                            ├─────────────────────────────────────────────────────────────────────┤
│                            │                         [ Reject ]   [ Revise ]   [ Approve & chạy ]│
└────────────────────────────┴─────────────────────────────────────────────────────────────────────┘
```

**Panel trái — hàng đợi**

- `GET /tickets?status=…`; sắp theo ưu tiên (`high` trước) rồi thời gian tạo (cũ trước).
- Mỗi thẻ: câu hỏi (2 dòng) · badge (mục 0.2) · người gửi · giờ. Thẻ đang mở có `▶` và nền đậm.
- Bộ lọc chip: **Gate 1** (`awaiting_plan_approval`) · **Gate 2** (`awaiting_report_review`) · **Lỗi** (`failed`) · **Tất cả**. Mặc định "Cần xử lý" = 3 chip đầu.
- Bấm thẻ → mở theo status: `awaiting_plan_approval` / `failed` → **A1** · `awaiting_report_review` → **A2** · status khác → chỉ đọc (ẩn thanh nút).

**Panel phải — Gate 1**

| Khối | Field contract | Ghi chú |
|---|---|---|
| Đầu màn | `ticket.question`, `created_by`, `created_at`, `priority` · `plan.revision` · `plan.status` | Badge plan status góc phải |
| Tóm tắt kế hoạch | `plan.summary` | Văn bản thuần |
| Tham số | `plan.params` | `compare_start/end` chỉ hiện khi có; `low_ratio` chỉ hiện khi có op `flag_roas_gap` |
| Domain | `plan.domains` | Chip |
| Các bước | `plan.operations` | Chuỗi `op` nối bằng `→`, args rút gọn trong ngoặc |
| Thẻ truy vấn (1 / domain × kỳ) | `query_id`, `domain`, `period`, `source`, `template_id` + `template_version`, `kind`, `sql`, `est_cost.rows_scanned` | Badge **Mẫu** (`template`) xám / **Biến thể** (`variant`) cam. SQL mono, thẻ đầu mở sẵn, các thẻ sau thu gọn; nút Sao chép |
| Thanh nút (dính đáy) | — | Xem quy tắc dưới |

**Quy tắc nút Gate 1**

| Nút | Bật khi | Bấm |
|---|---|---|
| **Approve & chạy** | plan `awaiting_approval`; hoặc `awaiting_variant_approval` **và** đã tick đủ biến thể | Gửi `{action: approve, revision, confirmed_variants?}` → overlay "Đang chạy truy vấn…" (đồng bộ) → xong mở **A2** (hoặc banner `failed`, mục 2.6) |
| **Revise** | Plan chưa chạy, hoặc ticket `failed` | Mở hộp góp ý (mục 2.8) |
| **Reject** | Như Revise | Mở hộp lý do (mục 2.8) |

Plan `too_broad` → Approve **tắt**. Ticket `failed` → Approve **ẩn** (`approve` → `409`).

### 2.2 Ticket có **Biến thể** (`awaiting_variant_approval`, MVP3)

Ticket *"ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên"* (contract 6.2). Chỉ khác 2.1 ở thẻ `q_sales_1` và nút Approve:

```
│ ⚠ Kế hoạch có 1 truy vấn do AI chỉnh từ mẫu. Kiểm tra và tick từng truy vấn trước khi Approve. │
│                                                                                              │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐     │
│ │ q_sales_1 · Sales · 2026-10                                         [ Biến thể ]     │     │
│ │ Từ mẫu sales_net_sales_by_campaign_linear v3 · ~58.210 dòng quét                    │     │
│ │ Lý do chỉnh: Ticket chỉ tính đơn từ 500k trở lên; mẫu gốc không có tham số ngưỡng   │     │
│ │              giá trị đơn.                                                            │     │
│ │ ▾ Thay đổi so với mẫu                                                                │     │
│ │     WHERE o.order_status = 'completed'                                               │     │
│ │   +   AND (o.gross_amount - o.discount_amount) >= 500000          ← nền xanh         │     │
│ │       AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01'               │     │
│ │ ▸ SQL đầy đủ                                                                         │     │
│ │ ℹ Ngưỡng chỉ lọc doanh thu, ad_spend giữ nguyên → Reconciled ROAS sẽ thấp hơn.       │     │
│ │ ──────────────────────────────────────────────────────────────────────────────────── │     │
│ │ [ ] Tôi đã kiểm tra truy vấn này                                                     │     │
│ └──────────────────────────────────────────────────────────────────────────────────────┘     │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│ Đã kiểm tra 0/1 biến thể              [ Reject ]   [ Revise ]   [ Approve & chạy ]░          │
```

- Thẻ biến thể: viền cam, `diff_from_template` hiển thị dạng unified diff (dòng `+` nền xanh, `-` nền đỏ), `variant_reason`, ô tick **Đã kiểm tra**.
- Bộ đếm `Đã kiểm tra x/n` cạnh thanh nút; Approve chỉ bật khi `x = n`. **Không** có nút "tick tất cả" (contract #6).
- Gửi `confirmed_variants` = danh sách `query_id` đã tick. Nếu vẫn gặp `422` → cuộn tới và tô đỏ thẻ chưa tick.
- Thẻ Marketing (`q_mkt_1`) vẫn là **Mẫu**, không có ô tick.

### 2.3 Ticket so sánh kỳ (4 thẻ Mẫu)

*"ROAS tháng 10 so với tháng 9 theo campaign"*: Tham số thêm dòng `Kỳ so sánh: 2026-09-01 → 2026-10-01`; Các bước thêm `→ compare_period (2026-09 → 2026-10)`.
Thẻ truy vấn gom theo kỳ, đều **Mẫu**, không có ô tick → Approve bật ngay:

```
│ Truy vấn (4)                                                            │
│   Kỳ 2026-10   ┌ q_mkt_1 · Marketing  [Mẫu] ┐ ┌ q_sales_1 · Sales [Mẫu] ┐ │
│   Kỳ 2026-09   ┌ q_mkt_2 · Marketing  [Mẫu] ┐ ┌ q_sales_2 · Sales [Mẫu] ┐ │
```

### 2.4 Plan **Quá rộng** (`too_broad`)

```
│ ⛔ Kế hoạch quá rộng — ước tính quét vượt ngưỡng cho phép.                                  │
│    Gợi ý thu hẹp: ( Chỉ tháng 10/2026 )  ( Chỉ kênh Facebook )                             │
│    Hãy Revise (thu hẹp kỳ / kênh) hoặc Reject.                                             │
│ ...                                                                                        │
│ │ q_sales_1 · Sales · 2026-01 → 2026-10        [ Mẫu ]  ~4.820.000 dòng quét ⚠ │          │
│ ...                                                                                        │
│                                         [ Reject ]   [ Revise ]   [ Approve & chạy ]░      │
```

- Banner đỏ đầu panel; chip từ `error.suggestions` → bấm chip **điền sẵn** nội dung vào hộp Revise (không tự gửi).
- `est_cost` của thẻ vượt ngưỡng tô đỏ.

### 2.5 Không có quyền domain (HTTP `403`)

Analyst `ana_mkt` (chỉ Marketing) bấm ticket UC03:

```
├────────────────────────────┬─────────────────────────────────────────────────────────────────────┤
│ Hàng đợi                   │ GATE 1 · Duyệt kế hoạch truy vấn                                    │
│ ┌────────────────────────┐ │ ❝ Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS   │
│ │▶Tháng 10, campaign nào │ │   thấp? ❞   — mgr_01 · 09:12 21/11                                 │
│ │ [Gate 1] 🔒     09:12  │ │                                                                     │
│ └────────────────────────┘ │ ┌──────────────────────────────────────────────────────────────┐    │
│                            │ │ ⛔ Bạn chưa được cấp quyền domain Sales.                      │    │
│                            │ │    Ticket vẫn trong hàng đợi cho Analyst khác.                │    │
│                            │ │    Domain bị chặn: (Sales)                                    │    │
│                            │ │    Lần truy cập này đã được ghi audit log.                    │    │
│                            │ └──────────────────────────────────────────────────────────────┘    │
│                            │                                                                     │
│                            │          (không hiện plan, SQL, tham số, thanh nút)                 │
└────────────────────────────┴─────────────────────────────────────────────────────────────────────┘
```

- Body `Error{code: forbidden, message, denied_domains}` → banner dùng thẳng `message`, chip từ `denied_domains`.
- Ticket **giữ nguyên** badge trong hàng đợi, thêm `🔒` để Analyst biết không mở được.
- Cũng áp dụng khi `403` trả về lúc bấm **Approve / Revise / Reject** (plan đổi domain giữa chừng): đóng hộp thoại, thay panel bằng banner này.

### 2.6 Ticket **Lỗi khi chạy** (`failed`)

```
│ ⛔ Lỗi khi chạy (grain_error)                                                              │
│    Kết quả domain Sales có trùng khóa period × campaign_id, không ghép được.               │
│    Plan revision 1 đã chạy — chỉ có thể Revise (tạo plan mới) hoặc Reject.                 │
│ ... (plan + thẻ truy vấn ở chế độ chỉ đọc, như 2.1) ...                                    │
│                                                         [ Reject ]   [ Revise ]            │
```

| `error.code` | Tiêu đề banner |
|---|---|
| `source_error` | Không kết nối được nguồn dữ liệu {domain} |
| `grain_error` | Kết quả sai grain `period × campaign_id`, không ghép được |

Nút Approve **ẩn**. Manager ở M1 chỉ thấy badge "Lỗi khi chạy".

### 2.7 Plan đã đổi (HTTP `409`)

```
│ ⚠ Kế hoạch đã có bản mới (revision 2) hoặc ticket đã được người khác xử lý.  [ Tải lại ] │
```

Banner vàng đầu panel, khóa thanh nút tới khi bấm Tải lại (`GET /plan` lại). Dùng cho cả A1 và A2 (ui-flow 6.2: 2 Analyst mở cùng ticket).

### 2.8 Hộp thoại Revise / Reject

```
┌─ Revise kế hoạch ─────────────────────────────────┐   ┌─ Từ chối ticket ──────────────────────────────────┐
│ Góp ý cho Planner (bắt buộc)                      │   │ Lý do gửi Manager (bắt buộc)                       │
│ ┌───────────────────────────────────────────────┐ │   │ ┌────────────────────────────────────────────────┐ │
│ │ Chỉ lấy kênh Facebook và TikTok               │ │   │ │ Campaign Google chưa gắn UTM đủ, số chưa đáng │ │
│ └───────────────────────────────────────────────┘ │   │ │ tin.                                           │ │
│ ℹ Planner tạo revision 2, revision 1 thành        │   │ └────────────────────────────────────────────────┘ │
│   "superseded". Bạn vẫn phải duyệt lại Gate 1.    │   │ ℹ Manager sẽ thấy lý do này. Ticket kết thúc.      │
│                          [ Hủy ]  [ Gửi góp ý ]   │   │                         [ Hủy ]  [ Từ chối ]       │
└───────────────────────────────────────────────────┘   └────────────────────────────────────────────────────┘
```

- Ô rỗng → nút gửi tắt. Gửi `{action: revise | reject, revision, feedback}`.
- Revise xong → A1 tải lại plan revision mới (spinner "Đang lập lại kế hoạch…"). Reject xong → ticket rời bộ lọc "Cần xử lý", panel phải về trống.

### 2.9 Panel phải trống

Chưa chọn ticket: "Chọn một ticket bên trái để duyệt." Hàng đợi rỗng: "Không còn ticket nào cần xử lý 🎉".

---

## 3. A2 Report approval — Gate 2 (Analyst, MVP3)

`GET /tickets/{id}` (đọc `draft_report`) · `POST /tickets/{id}/report/decision` (RBAC).

### 3.1 Trạng thái mặc định — `DraftReport` UC03

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ MeshQuery AI      Hàng đợi duyệt                                    Đăng nhập (demo): [ana_all ▾] │
├────────────────────────────┬─────────────────────────────────────────────────────────────────────┤
│ Hàng đợi                   │ GATE 2 · Duyệt kết quả trước khi gửi Manager   Plan revision 1      │
│ ┌────────────────────────┐ │ ❝ Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS   │
│ │▶Tháng 10, campaign nào │ │   thấp? ❞   — mgr_01                                               │
│ │ [Gate 2]        09:12  │ │ Kiểm tra: [✓ Grain check]  [✓ Number check]                        │
│ ├────────────────────────┤ │                                                                     │
│ │ ...                    │ │ Lời diễn giải (sửa được)                              [↺ Bản gốc]   │
│ └────────────────────────┘ │ ┌──────────────────────────────────────────────────────────────┐    │
│                            │ │ Tháng 10/2026 có 1 campaign Reported ROAS cao nhưng          │    │
│                            │ │ Reconciled ROAS thấp: TikTok Awareness — nền tảng báo ROAS   │    │
│                            │ │ 6,5 nhưng đối soát với Net Sales chỉ còn 2,6 (dưới 0,7 × 6,5 │    │
│                            │ │ = 4,55). "Cao" là từ trung vị 5,5 của 4 campaign có chi tiêu │    │
│                            │ │ trở lên. FB Prospecting có Reconciled ROAS 0 ...             │    │
│                            │ └──────────────────────────────────────────────────────────────┘    │
│                            │ ⚠ Chỉ sửa lời. Số liệu bên dưới bị khóa và không đổi được.          │
│                            │                                                                     │
│                            │ Kết quả 2026-10 🔒                     [Chỉ campaign bị cờ ☐]       │
│                            │ ┌────┬──────────────────┬────────┬────────┬────────┬────────┬─────┬─────┐
│                            │ │ Cờ │ Campaign         │ Kênh   │ Chi phí│ DT báo │ DT đối │ ROAS│ ROAS│
│                            │ │    │                  │        │  (tr)  │ (tr)   │ soát   │ báo │ đối │
│                            │ ├────┼──────────────────┼────────┼────────┼────────┼────────┼─────┼─────┤
│                            │ │ ⚑  │ TikTok Awareness │ tiktok │   100  │   650  │   260  │ 6,5▲│ 2,6▼│
│                            │ │    │ FB Q4 Retarget   │facebook│   300  │ 1.800  │ 1.350  │ 6,0▲│ 4,5 │
│                            │ │    │ FB Prospecting   │facebook│   200  │ 1.000  │     0  │ 5,0 │ 0  ▼│
│                            │ │    │ Google Search Br.│ google │   400  │ 1.400  │ 1.240  │ 3,5 │ 3,1 │
│                            │ └────┴──────────────────┴────────┴────────┴────────┴────────┴─────┴─────┘
│                            │ Ngưỡng: Cao = Reported ROAS ≥ 5,5 (trung vị 4 campaign có chi tiêu);│
│                            │         Thấp = Reconciled ROAS < 0,7 × Reported ROAS.               │
│                            │ ▲ = reported_high · ▼ = reconciled_low · ⚑ = cả hai (flagged)       │
│                            │                                                                     │
│                            │ ▸ Bảng thô Marketing (q_mkt_1 · 4 dòng · 120 ms)                    │
│                            │ ▸ Bảng thô Sales (q_sales_1 · 3 dòng · 340 ms)                      │
│                            │ ▸ Plan đã chạy (revision 1, 2 truy vấn Mẫu)                         │
│                            ├─────────────────────────────────────────────────────────────────────┤
│                            │                          [ Reject ]   [ Revise ]   [ Approve & gửi ]│
└────────────────────────────┴─────────────────────────────────────────────────────────────────────┘
```

| Khối | Field contract | Ghi chú |
|---|---|---|
| Badge kiểm tra | `evidence.checks.grain`, `evidence.checks.number` | `pass` xanh ✓ · `fail` đỏ ✕ · `skipped` xám |
| Lời diễn giải | `draft_report.summary_text` | Textarea; khác bản gốc → gửi `edited_summary`. Nút `↺ Bản gốc` hoàn tác |
| Bảng kết quả | `evidence.rows[]` | **Chỉ đọc** 🔒. Cột: Cờ · Campaign (`campaign_name`, tooltip `campaign_id`) · Kênh · `ad_spend` · `attributed_revenue` · `reconciled_revenue` · **`reported_roas`** · **`reconciled_roas`**. Tiền hiển thị triệu VND, có tooltip số đầy đủ. Sắp `flagged` lên đầu, rồi `reported_roas` giảm dần. Dòng ⚑ nền đỏ nhạt; tooltip cờ: "Cao: 6,5 ≥ 5,5 · Thấp: 2,6 < 4,55" |
| ROAS `null` | `ad_spend = 0` | Hiện `—`, tooltip "Không có chi tiêu, không tính ROAS"; không bao giờ có cờ |
| Nhiều kỳ | `rows` có ≥ 2 `period` | Mỗi kỳ 1 bảng + 1 câu ngưỡng riêng |
| Câu ngưỡng | `evidence.thresholds[period]` | Ghép từ `reported_roas_median`, `campaigns_with_spend`, `low_ratio` |
| So sánh kỳ | `evidence.comparisons[]` | Chỉ khi có, mục 3.3 |
| Bảng thô | `evidence.domain_results[]` | Thu gọn mặc định; mỗi bảng: `columns` × `rows`, `elapsed_ms`, `status` |
| Plan đã chạy | `plan` (revision = `evidence.plan_revision`) | Thu gọn, chỉ đọc, giống A1 |
| Nút | — | Approve gửi `{approve, revision, edited_summary?}` → ticket `published`, hiện toast "Đã gửi Manager". Revise / Reject: hộp như 2.8; Revise ở đây → plan revision mới, ticket về **A1** |

### 3.2 **Chưa diễn giải được** (Number check fail)

```
│ Kiểm tra: [✓ Grain check]  [✕ Number check]                                                │
│                                                                                            │
│ ⚠ Số trong lời diễn giải do AI viết không khớp kết quả, nên đã bị bỏ. Hãy tự viết lời.     │
│ Lời diễn giải (bắt buộc)                                                                   │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐   │
│ │ |                                                                                    │   │
│ └──────────────────────────────────────────────────────────────────────────────────────┘   │
│ ...                                                                                        │
│                                         [ Reject ]   [ Revise ]   [ Approve & gửi ]░       │
```

`summary_text = null` → ô trống viền đỏ; Approve tắt tới khi ô có nội dung (`PublishedReport.summary_text` bắt buộc).

### 3.3 Bảng so sánh kỳ (khi có `compare_period`)

```
│ So sánh 2026-09 → 2026-10 🔒 (Reconciled ROAS)                                              │
│ ┌──────────────────┬─────────┬─────────┬──────────┐                                         │
│ │ Campaign         │ 2026-09 │ 2026-10 │ Chênh    │                                         │
│ ├──────────────────┼─────────┼─────────┼──────────┤                                         │
│ │ FB Q4 Retarget   │   4,0   │   4,5   │  +0,5 ▲  │                                         │
│ │ TikTok Awareness │    —    │   2,6   │    —     │  ← mới chạy tháng 10, value = null      │
│ └──────────────────┴─────────┴─────────┴──────────┘                                         │
```

`diff` do code tính; `null` hiện `—`.

### 3.4 `403` / `409` ở Gate 2

- `403` (Analyst thiếu domain, chỉ check ở `/report/decision`): không hiện số liệu với Analyst thiếu quyền vì `GET /tickets/{id}` trả `draft_report = null`.
  Panel hiện banner giống 2.5; nếu bị chặn lúc bấm nút → thay panel bằng banner đó.
- `409`: banner giống 2.7.

---

## 4. M2 Final (Manager, MVP3)

`GET /tickets/{id}` → `published_report`. **Không** có SQL, **không** có bảng thô từng domain.

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ MeshQuery AI      Ticket                                     Đăng nhập (demo): [mgr_01 ▾] │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ‹ Quay lại danh sách                                                                     │
│                                                                                          │
│ Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?     [Đã có kết quả] │
│ Duyệt bởi ana_all · 09:30 21/11/2026                                                     │
│                                                                                          │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Tháng 10/2026 có 1 campaign Reported ROAS cao nhưng Reconciled ROAS thấp: TikTok     │ │
│ │ Awareness — nền tảng báo ROAS 6,5 nhưng đối soát với Net Sales chỉ còn 2,6 ...       │ │
│ └──────────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                          │
│ ┌ Cần chú ý ─────────────┐ ┌ Campaign có chi tiêu ┐ ┌ Trung vị Reported ROAS ┐            │
│ │  1 campaign  ⚑         │ │  4                    │ │  5,5                   │            │
│ └────────────────────────┘ └───────────────────────┘ └────────────────────────┘            │
│                                                                                          │
│ Reported vs Reconciled ROAS theo campaign — 2026-10                                       │
│   TikTok Awareness ⚑  báo ████████████████ 6,5                                           │
│                       đối ██████ 2,6                                                     │
│   FB Q4 Retarget      báo ███████████████ 6,0                                            │
│                       đối ███████████ 4,5                                                │
│   FB Prospecting      báo ████████████ 5,0                                               │
│                       đối  0                                                             │
│   Google Search Brand báo █████████ 3,5                                                  │
│                       đối ████████ 3,1                                                   │
│   ┊ trung vị 5,5                                                                         │
│                                                                                          │
│ Bảng chi tiết  (giống A2: Cờ · Campaign · Kênh · Chi phí · DT báo · DT đối soát ·        │
│                 ROAS báo · ROAS đối soát — campaign ⚑ lên đầu)                           │
│ Cao = Reported ROAS ≥ 5,5 (trung vị 4 campaign có chi tiêu);                             │
│ Thấp = Reconciled ROAS < 0,7 × Reported ROAS.                                            │
│                                                                                          │
│ Nguồn dữ liệu                                                                             │
│ ┌──────────────────────────────────────┐ ┌──────────────────────────────────────────────┐ │
│ │ Marketing                             │ │ Sales                                        │ │
│ │ Bảng: ad_spend, campaigns             │ │ Bảng: orders, refunds, order_attribution     │ │
│ │ spend và attributed_revenue (doanh    │ │ Net Sales (đơn completed: gross − discount − │ │
│ │ thu nền tảng ads tự báo) theo ngày    │ │ refund trong 30 ngày) × credit_weight        │ │
│ │ chi, theo campaign                    │ │ (Linear)                                     │ │
│ │ Mẫu: mkt_spend_by_campaign            │ │ Mẫu: sales_net_sales_by_campaign_linear      │ │
│ └──────────────────────────────────────┘ └──────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

| Khối | Field contract | Ghi chú |
|---|---|---|
| Đầu màn | `ticket.question`, `approved_by`, `published_at` | |
| Lời diễn giải | `published_report.summary_text` | Chỉ đọc |
| Thẻ số (dashboard UC03) | Đếm `rows.flagged`, `thresholds[period].campaigns_with_spend`, `reported_roas_median` | Đều lấy từ dữ liệu đã đóng băng, không tính lại số mới |
| Biểu đồ | `rows[].reported_roas`, `reconciled_roas` | Thanh ngang cặp đôi theo campaign, đường dọc trung vị; campaign ⚑ lên đầu, tô nổi. Nhiều kỳ → chọn kỳ bằng tab |
| Bảng chi tiết | `published_report.rows` | Như A2 (mục 3.1), chỉ đọc |
| Câu ngưỡng | `published_report.thresholds` | |
| So sánh kỳ | `published_report.comparisons` | Chỉ khi có, như mục 3.3 |
| Nguồn dữ liệu | `published_report.sources[]` | 1 thẻ / domain: `tables`, `metric_definition`, `template_id`. **Không** có `sql` |
| Số tạm (MVP3, C10) | field chờ contract bổ sung | Nhãn vàng "Số tạm — kỳ chưa đủ 30 ngày để tính refund" cạnh tiêu đề bảng |

---

## 5. Màn target (ngoài demo)

Chỉ phác thảo bố cục; thiết kế chi tiết sau khi nhóm chốt [architecture mục 9](../architecture_diagram.md#9-câu-hỏi-mở--đề-xuất-chờ-nhóm-chốt) A, N.

**T1 Data Catalog (Analyst)** — mở từ link `template_id` trên thẻ truy vấn A1.

```
┌ Domain ───────┬ Marketing › mkt_spend_by_campaign v4 ────────────────────────────┐
│ ▾ Marketing   │ Câu hỏi mẫu: "chi phí quảng cáo theo campaign tháng X", ...      │
│   ad_spend    │ Tham số: grain, period_start, period_end, channels               │
│   campaigns   │ Metric: ad_spend, attributed_revenue (định nghĩa từ YAML)        │
│   ▸ Mẫu SQL(n)│ ▸ SQL mẫu                                                        │
│ ▸ Sales       │ Owner: Marketing · Đổi qua PR (không sửa ở đây)                  │
└───────────────┴───────────────────────────────────────────────────────────────────┘
```

**T2 Lịch sử (Manager · Analyst)** — bảng ticket cũ, lọc theo câu hỏi / trạng thái / người gửi / khoảng ngày.
Nút **Chạy lại** = tạo ticket mới cùng câu hỏi (vẫn qua 2 Gate).

**T3 Quản trị domain (Domain Owner)** — chỉ xem; 3 tab:

```
[ Audit log ]  [ SQL mẫu & YAML ]  [ Cảnh báo ]
┌──────────┬──────────┬──────────┬──────────┬───────────────────────┐
│ Thời gian│ Analyst  │ Ticket   │ Hành động│ Chi tiết              │
├──────────┼──────────┼──────────┼──────────┼───────────────────────┤
│ 09:14    │ ana_mkt  │ 7a2b…01  │ 403      │ thiếu sales           │
│ 09:20    │ ana_all  │ 7a2b…01  │ approve  │ Gate 1, revision 1    │
│ 09:30    │ ana_all  │ 7a2b…01  │ approve  │ Gate 2 → published    │
└──────────┴──────────┴──────────┴──────────┴───────────────────────┘
```

- **SQL mẫu & YAML:** danh sách mẫu + version của domain, link PR. Sửa qua PR, không sửa trên giao diện.
- **Cảnh báo:** schema drift, check tổng `credit_weight` / đơn = 1 (architecture mục 4).

---

## 6. Bảng tra: trạng thái → màn hiển thị

Checklist cho D khi code (mỗi dòng = 1 trạng thái cần mock):

| # | Tình huống | Vai | Màn | Mục | Mốc |
|---|---|---|---|---|---|
| 1 | Gửi ticket, Planner đang chạy | Manager | M1 | 1.1 | MVP1 |
| 2 | `needs_clarification` + chip | Manager | M1 | 1.2 | MVP2 |
| 3 | `unsupported` / `write_not_allowed` | Manager | M1 | 1.1 | MVP1 |
| 4 | `rejected` + lý do | Manager | M1 | 1.1 | MVP2 |
| 5 | Plan `awaiting_approval` (2 Mẫu) | Analyst | A1 | 2.1 | MVP2 |
| 6 | Plan `awaiting_variant_approval` | Analyst | A1 | 2.2 | MVP3 |
| 7 | So sánh kỳ (4 Mẫu) | Analyst | A1 | 2.3 | MVP2 |
| 8 | Plan `too_broad` | Analyst | A1 | 2.4 | MVP2 |
| 9 | HTTP `403` (`ana_mkt`) | Analyst | A1 / A2 | 2.5, 3.4 | MVP2 |
| 10 | Ticket `failed` (`source_error` / `grain_error`) | Analyst | A1 | 2.6 | MVP2 |
| 11 | HTTP `409` | Analyst | A1 / A2 | 2.7 | MVP2 |
| 12 | `DraftReport`, Number check pass | Analyst | A2 | 3.1 | MVP3 |
| 13 | Number check fail | Analyst | A2 | 3.2 | MVP3 |
| 14 | `PublishedReport` | Manager | M2 | 4 | MVP3 |

---

> Thiết kế kỹ thuật bám wireframe này: [docs/frontend/](../frontend/README.md) (ADR-003, ADR-004, state-machine, types.ts, mock) và [docs/nextjs-design/](../nextjs-design/README.md) (route, component, state).
