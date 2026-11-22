# Runbook + checklist demo MVP1 (D05)

> Mục đích: dựng lại môi trường demo UC03 trên máy local và quay **video dự phòng** MVP1.
> Phạm vi MVP1 theo plan v2.2: UC03 → Planner LLM → QueryPlan → Selector (manifest) → 2 template read-only
> → **2 `DomainResult` thật từ 2 Postgres**. Chưa có reconciliation / ROAS cuối cùng.
> Nguyên tắc D05: **không hiển thị giả Gate 1 hoặc ROAS reconciled** — mọi số trên màn hình phải đến từ DB thật.

| Mục | Giá trị |
|---|---|
| Bản code | `develop` @ `155b03b` + thay đổi UI/compose của D (nhánh `Wireframe/UI-Flow`) |
| Mốc freeze A04 | ⚠ _Chờ A xác nhận tag / commit freeze — điền vào đây trước khi quay_ |
| Người chạy | D |
| Thời lượng video | ~4 phút |

---

## 1. Chuẩn bị (1 lần)

**Cần có:** Docker Desktop đang chạy, cổng `3000`, `8000`, `5433`, `5434` còn trống, OpenAI API key.

1. Tạo `.env` từ `.env.example` (file bị gitignore, không commit):
   ```
   OPENAI_API_KEY=sk-...        # key thật
   PLANNER_LLM=openai           # BẮT BUỘC khi quay video (stub = Planner MOCK)
   LANGCHAIN_TRACING_V2=false   # trừ khi có LangSmith key thật
   ```
2. Tạo `.env.db` từ `.env.db.example`, thay 4 mật khẩu bằng giá trị local bất kỳ.
   `MARKETING_DB_READER_PASSWORD` / `SALES_DB_READER_PASSWORD` trong `.env` phải **trùng** `.env.db`.
3. Nếu đổi mật khẩu sau khi DB đã tạo lần đầu: phải xóa volume (`down -v`, mục 6) để init lại.

## 2. Khởi động

Chạy ở gốc repo (PowerShell hoặc Git Bash đều được):

```bash
docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml up -d --build
docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml ps
```

Đạt khi cả 4 service `healthy`: `marketing_db`, `sales_db`, `backend`, `web`.

| Kiểm tra nhanh | Kết quả mong đợi |
|---|---|
| http://localhost:3000 | Màn chọn user |
| http://localhost:3000/api/health | `{"status":"ok","env":"development"}` |
| http://localhost:8000/docs | Swagger có 8 endpoint `/api/v1/tickets*` |
| Planner thật | `docker exec p-168-backend-1 python -c "from src.config import get_settings as g;print(g().planner_llm)"` → `openai` |

> Đổi `.env` sau khi đã chạy → phải tạo lại backend:
> `docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml up -d --force-recreate backend`

## 3. User demo (auth MOCK)

| User | Vai trò | Quyền domain | Dùng để |
|---|---|---|---|
| `mgr_01` | Manager | — | Tạo ticket, xem báo cáo đã publish |
| `ana_all` | Analyst | Marketing + Sales | Duyệt Gate 1 / Gate 2 |
| `ana_mkt` | Analyst | chỉ Marketing | Minh họa RBAC bị chặn (403) |

Mỗi tab trình duyệt giữ 1 user riêng → nên mở **2 tab**: tab Manager và tab Analyst.

## 4. Kịch bản quay (~4 phút)

Câu hỏi UC03 (copy nguyên văn, **có năm**):

```
Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?
```

| # | Thời gian | Tab / user | Thao tác | Phải thấy trên màn hình |
|---|---|---|---|---|
| 1 | 0:00–0:30 | — | Giới thiệu: MVP1 = ticket → Planner → 2 truy vấn thật trên 2 DB. Nói rõ **chưa có** đối soát ROAS | — |
| 2 | 0:30–1:00 | `mgr_01` | Tạo ticket với câu UC03 | Ticket ở trạng thái **chờ duyệt kế hoạch** |
| 3 | 1:00–1:45 | `ana_all` | Mở hàng đợi → ticket → A1 | Plan: domain Marketing + Sales, kỳ `2026-10`, 2 query `q_mkt_1` (`mkt_spend_by_campaign`), `q_sales_1` (`sales_net_sales_by_campaign_linear`), SQL mở xem được. **Không** có tiền tố `[MOCK PLANNER]` |
| 4 | 1:45–2:00 | `ana_mkt` | Mở cùng ticket | Bị chặn: thiếu quyền **Sales**, ticket vẫn ở hàng đợi |
| 5 | 2:00–2:45 | `ana_all` | A1 → **Approve** | Sang A2: Grain check **pass**, Number check **skipped**, khung "**Chưa có số đối soát ROAS**", 2 bảng thô (bảng số mong đợi bên dưới) |
| 6 | 2:45–3:15 | `ana_all` | A2 → **Approve & gửi** | Thông báo đã gửi Manager |
| 7 | 3:15–3:45 | `mgr_01` | Mở ticket đã publish (M2) | Lời diễn giải: "Đã chạy 2 truy vấn kỳ 2026-10 … Chưa ghép 2 domain và chưa tính Reported / Reconciled ROAS…", khung "chưa có bảng đối soát", nguồn Marketing + Sales |
| 8 | 3:45–4:00 | — | Kết: phần đã chạy thật / phần MVP2 (reconciliation, SQL Guard, Gate 1 hash) | — |

### Số mong đợi ở A2 (khớp `golden/uc03_cases.yaml`)

**Marketing — `q_mkt_1` (4 dòng)**

| campaign_id | channel | ad_spend | attributed_revenue |
|---|---|---:|---:|
| fb_prospect | facebook | 100.000.000 | 500.000.000 |
| fb_ret | facebook | 300.000.000 | 1.800.000.000 |
| gg_brand | google | 400.000.000 | 1.400.000.000 |
| tt_awareness | tiktok | 200.000.000 | 1.300.000.000 |

**Sales — `q_sales_1` (4 dòng)**

| campaign_id | reconciled_revenue |
|---|---:|
| email_organic | 150.000.000 |
| fb_ret | 1.400.000.000 |
| gg_brand | 1.190.000.000 |
| tt_awareness | 520.000.000 |

`email_organic` chỉ có ở Sales, `fb_prospect` chỉ có ở Marketing — đúng seed, **không** phải lỗi.
Số lệch golden → dừng quay, kiểm tra seed (mục 6).

## 5. KHÔNG được làm khi quay

| Không làm | Lý do |
|---|---|
| Quay khi `NEXT_PUBLIC_USE_MOCK=1` (`npm run dev` với `web/.env.local` mặc định) | Mock hiện bảng ROAS bằng số placeholder + Dev panel → vi phạm "không hiển thị giả ROAS" |
| Quay khi `PLANNER_LLM=stub` | Plan có nhãn `[MOCK PLANNER]`, không phải Planner LLM thật |
| Bấm **Revise** ở Gate 1 / Gate 2 | Backend chưa làm (trả 501), chỉ hiện thông báo |
| Demo câu hỏi mơ hồ → chọn chip hỏi lại | Gợi ý của Planner là câu hướng dẫn, chọn xong ticket vẫn kẹt ở "cần làm rõ" (lỗi phía Planner) |
| Nói / hiển thị "ROAS reconciled", "campaign bị cờ" như kết quả thật | Reconciliation chưa có trong `develop` (PR #22 đã revert) |
| Rebuild / restart backend giữa chừng | Ticket lưu trong RAM → mất hết, phải làm lại từ bước 2 |

## 6. Sự cố thường gặp

| Triệu chứng | Cách xử lý |
|---|---|
| `required variable MARKETING_DB_PASSWORD is missing` | Thiếu `--env-file .env.db` trong lệnh compose |
| `backend` unhealthy, log `Permission denied … /root/.local/bin/uvicorn` | Lỗi `Dockerfile` gốc; phải chạy kèm `-f docker-compose.web.yml` (có workaround `user: "0:0"`) |
| Tạo ticket báo "Planner tạm thời lỗi" (502) | Kiểm tra `OPENAI_API_KEY`, quota, mạng; `docker logs p-168-backend-1` |
| A1 approve báo lỗi nguồn dữ liệu | DB chưa healthy hoặc sai mật khẩu reader giữa `.env` và `.env.db` |
| Số khác golden | Reset DB: `docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml down -v` rồi `up -d --build` (**xóa dữ liệu DB**, seed lại từ `db/*/init`) |
| Danh sách ticket trống sau khi restart | Bình thường (store RAM), tạo ticket lại |
| Tab Analyst hiện dữ liệu của Manager | Tải lại tab; mỗi tab chỉ chọn 1 user |

**Tắt môi trường** (giữ dữ liệu DB):
```bash
docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml down
```

---

## 7. Checklist

### Trước khi quay

- [ ] Đã điền mốc freeze A04 ở đầu file
- [ ] `.env`: `PLANNER_LLM=openai`, có `OPENAI_API_KEY`
- [ ] 4 service `healthy` (mục 2)
- [ ] `get_settings().planner_llm` = `openai`
- [ ] Chạy thử 1 lượt kịch bản mục 4 không lỗi, số khớp golden
- [ ] Restart backend để xóa ticket chạy thử (`up -d --force-recreate backend`), chờ `healthy`
- [ ] Mở sẵn 2 tab: `mgr_01` và `ana_all`; tắt thông báo hệ thống, phóng to trình duyệt ≥ 110%

### Trong video phải thấy

- [ ] Câu hỏi UC03 có năm, ticket tạo bởi `mgr_01`
- [ ] Plan có 2 template `mkt_spend_by_campaign` + `sales_net_sales_by_campaign_linear`, kỳ `2026-10`, không có `[MOCK PLANNER]`
- [ ] `ana_mkt` bị chặn vì thiếu quyền Sales
- [ ] 2 bảng thô Marketing 4 dòng + Sales 4 dòng, số khớp mục 4
- [ ] Khung "Chưa có số đối soát ROAS" — không có bảng / biểu đồ ROAS
- [ ] Manager thấy báo cáo đã publish, không thấy SQL / bảng thô
- [ ] Nói rõ phần chưa có: reconciliation + ROAS, SQL Guard `EXPLAIN`, Gate 1 hash, Revise

### Sau khi quay

- [ ] Xem lại video: không lộ API key / file `.env` trên màn hình
- [ ] Lưu video (đặt tên `MVP1_UC03_backup_<ngày>.mp4`) và gửi link cho nhóm
- [ ] Ghi các lỗi gặp phải vào bảng issue của A04

---

## 8. Giới hạn đã biết (tại `155b03b`)

| # | Giới hạn | Chủ trì |
|---|---|---|
| 1 | Chưa có reconciliation → `evidence.rows = []`, không có Reported / Reconciled ROAS (PR #22 đã revert ở #23) | C |
| 2 | `revise` ở 2 Gate trả 501 | A |
| 3 | Gợi ý clarification không chọn được thành kỳ cụ thể → kẹt `needs_clarification` | B |
| 4 | Câu yêu cầu xóa / ghi trả `unsupported`, contract quy định `write_not_allowed` | B / A |
| 5 | `Dockerfile` backend lỗi quyền `/root/.local` (đang workaround trong `docker-compose.web.yml`) | A |
| 6 | Ticket lưu RAM, restart là mất | A (sau 2MVP) |
| 7 | `PublishedReport.sources.tables = []` (UI hiện "chưa khai báo") | C |
