# Runbook + checklist demo MVP1 (D05)

> Mục đích: dựng lại môi trường demo UC03 trên máy local và quay **video demo** (~3 phút) / video dự phòng MVP1.
> Luồng chạy thật: UC03 → Planner LLM → QueryPlan → Selector (manifest) → 2 template read-only
> → 2 `DomainResult` từ 2 Postgres → **đối soát Marketing ↔ Sales (Reported / Reconciled ROAS, đánh cờ)**
> → lời tóm tắt tự động → Gate 2 → Manager nhận báo cáo.
> Nguyên tắc D05: **không hiển thị số giả** — mọi số trên màn hình phải đến từ DB thật (không chạy mock UI).

| Mục | Giá trị |
|---|---|
| Bản code | `develop` @ `75a2205` (PR #25: nối report generator vào UC03) + thay đổi UI/compose của D (nhánh `Wireframe/UI-Flow`) |
| Mốc freeze A04 | ⚠ _Chờ A xác nhận tag / commit freeze — điền vào đây trước khi quay_ |
| Người chạy | D |
| Thời lượng video | ~3 phút |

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

**Chia sẻ link tạm cho nhóm test (tùy chọn):** `cloudflared tunnel --no-autoupdate --url http://localhost:3000`
→ link `https://<random>.trycloudflare.com`. Link đổi mỗi lần chạy lại, chỉ sống khi máy + Docker + tunnel còn bật.
Ai có link đều dùng được mọi vai trò và tốn OpenAI key → chỉ gửi trong nhóm, tắt tunnel khi xong.

## 3. User demo (auth MOCK)

| User | Vai trò | Quyền domain | Dùng để |
|---|---|---|---|
| `mgr_01` | Manager | — | Tạo ticket, xem báo cáo đã publish |
| `ana_all` | Analyst | Marketing + Sales | Duyệt Gate 1 / Gate 2 |
| `ana_mkt` | Analyst | chỉ Marketing | Minh họa RBAC bị chặn (403) |

Mỗi tab trình duyệt giữ 1 user riêng → nên mở **2 tab**: tab Manager và tab Analyst.

## 4. Kịch bản quay (~3 phút)

Câu hỏi UC03 (copy nguyên văn, **có năm**):

```
Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?
```

| # | Thời gian | Tab / user | Thao tác | Phải thấy trên màn hình |
|---|---|---|---|---|
| 1 | 0:00–0:15 | — | Giới thiệu bài toán: ROAS do nền tảng ads tự báo (Reported) lệch với doanh thu thật sau hủy / hoàn (Reconciled) | — |
| 2 | 0:15–0:40 | `mgr_01` | Tạo ticket với câu UC03 | Ticket ở trạng thái **chờ duyệt kế hoạch** |
| 3 | 0:40–1:15 | `ana_all` | Mở hàng đợi → ticket → A1 (Gate 1) | Plan: domain Marketing + Sales, kỳ `2026-10`, 2 query `q_mkt_1` (`mkt_spend_by_campaign`), `q_sales_1` (`sales_net_sales_by_campaign_linear`), SQL mở xem được. **Không** có tiền tố `[MOCK PLANNER]` |
| 4 | 1:15–1:30 | `ana_mkt` | Mở cùng ticket | Bị chặn: thiếu quyền **Sales**, ticket vẫn ở hàng đợi |
| 5 | 1:30–2:15 | `ana_all` | A1 → **Approve** | Sang A2 (Gate 2): Grain check **pass**, Number check **skipped**, lời tóm tắt tự động (mục 4.1), bảng đối soát 4 campaign, `tt_awareness` có cờ; 2 bảng thô mở xem được |
| 6 | 2:15–2:30 | `ana_all` | (tùy chọn) sửa 1 câu trong lời diễn giải → **Approve & gửi** | Thông báo đã gửi Manager |
| 7 | 2:30–2:50 | `mgr_01` | Mở ticket đã publish (M2) | Lời tóm tắt, bảng đối soát ROAS, nguồn Marketing (`campaigns`, `ad_spend`) + Sales (`orders`, `refunds`, `order_attribution`) kèm định nghĩa metric; **không** thấy SQL / bảng thô |
| 8 | 2:50–3:00 | — | Kết: 2 cổng duyệt có người, số liệu từ DB thật; phần MVP2 (Revise, SQL Guard, Gate 1 hash) | — |

### 4.1 Lời tóm tắt mong đợi (tự sinh ở Gate 2)

```
Kỳ 2026-10:
Đánh cờ khi Reported ROAS từ trung vị 5.5 trở lên và Reconciled ROAS nhỏ hơn 0.7 × Reported ROAS.
- TikTok Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6.
```

### 4.2 Bảng đối soát mong đợi (khớp `golden/uc03_cases.yaml`)

Ngưỡng kỳ `2026-10`: trung vị Reported ROAS **5.5**, tỷ lệ thấp **0.7**, 4 campaign có spend.

| campaign_id | channel | ad_spend | attributed_revenue | reconciled_revenue | Reported ROAS | Reconciled ROAS | Cờ |
|---|---|---:|---:|---:|---:|---:|:---:|
| fb_prospect | facebook | 100.000.000 | 500.000.000 | 0 | 5,0 | 0,0 | — |
| fb_ret | facebook | 300.000.000 | 1.800.000.000 | 1.400.000.000 | 6,0 | 4,7 | — |
| gg_brand | google | 400.000.000 | 1.400.000.000 | 1.190.000.000 | 3,5 | 3,0 | — |
| tt_awareness | tiktok | 200.000.000 | 1.300.000.000 | 520.000.000 | 6,5 | 2,6 | **⚑** |

- `fb_prospect`: Reconciled thấp nhưng Reported 5,0 < trung vị 5,5 → **không** cờ (đúng quy tắc).
- `fb_ret`: Reported cao nhưng Reconciled 4,7 ≥ 0,7 × 6,0 → **không** cờ.

### 4.3 Bảng thô mong đợi (A2, phần mở rộng)

- **Marketing `q_mkt_1` (4 dòng):** cùng `ad_spend` / `attributed_revenue` như bảng 4.2.
- **Sales `q_sales_1` (4 dòng):** `email_organic` 150.000.000 · `fb_ret` 1.400.000.000 · `gg_brand` 1.190.000.000 · `tt_awareness` 520.000.000.

`email_organic` chỉ có ở Sales (không có spend → không vào bảng đối soát), `fb_prospect` chỉ có ở Marketing —
đúng seed, **không** phải lỗi. Số lệch golden → dừng quay, kiểm tra seed (mục 6).

## 5. KHÔNG được làm khi quay

| Không làm | Lý do |
|---|---|
| Quay khi `NEXT_PUBLIC_USE_MOCK=1` (`npm run dev` với `web/.env.local` mặc định) | Mock dùng số placeholder + Dev panel → không phải dữ liệu thật |
| Quay khi `PLANNER_LLM=stub` | Plan có nhãn `[MOCK PLANNER]`, không phải Planner LLM thật |
| ~~Bấm **Revise** ở Gate 1 / Gate 2~~ | ✅ Đã có ở #30 + #31, không còn trả 501 |
| Demo câu hỏi mơ hồ → chọn chip hỏi lại | Gợi ý của Planner là câu hướng dẫn, chọn xong ticket vẫn kẹt ở "cần làm rõ" (lỗi phía Planner) |
| Demo câu hỏi theo tuần / khoảng ngày / so sánh 2 kỳ | Planner gắn nhãn kỳ chưa đúng hoặc lỗi 500 (mục 8) |
| Xóa trắng lời tóm tắt rồi gửi | Gate 2 bắt buộc có lời diễn giải (422) |
| Rebuild / restart backend giữa chừng | Ticket lưu trong RAM → mất hết, phải làm lại từ bước 2 |

## 6. Sự cố thường gặp

| Triệu chứng | Cách xử lý |
|---|---|
| `required variable MARKETING_DB_PASSWORD is missing` | Thiếu `--env-file .env.db` trong lệnh compose |
| `backend` unhealthy, log `Permission denied … /root/.local/bin/uvicorn` | Đã sửa ở #33 (`Dockerfile` cài vào `/opt/venv`, chạy `appuser`), không cần workaround `user: "0:0"` nữa. Còn gặp → image backend cũ, chạy `up -d --build backend` |
| Tạo ticket báo "Planner tạm thời lỗi" (502) | Kiểm tra `OPENAI_API_KEY`, quota, mạng; `docker logs p-168-backend-1` |
| A1 approve báo lỗi nguồn dữ liệu | DB chưa healthy hoặc sai mật khẩu reader giữa `.env` và `.env.db` |
| A2 không có bảng đối soát (khung "Chưa có số đối soát ROAS") | Backend đang chạy bản cũ trước PR #25 → `up -d --build backend` |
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
- [ ] Chạy thử 1 lượt kịch bản mục 4 không lỗi, số khớp mục 4.1–4.3
- [ ] Restart backend để xóa ticket chạy thử (`up -d --force-recreate backend`), chờ `healthy`
- [ ] Mở sẵn 2 tab: `mgr_01` và `ana_all`; tắt thông báo hệ thống, phóng to trình duyệt ≥ 110%

### Trong video phải thấy

- [ ] Câu hỏi UC03 có năm, ticket tạo bởi `mgr_01`
- [ ] Plan có 2 template `mkt_spend_by_campaign` + `sales_net_sales_by_campaign_linear`, kỳ `2026-10`, không có `[MOCK PLANNER]`
- [ ] `ana_mkt` bị chặn vì thiếu quyền Sales
- [ ] Gate 2: lời tóm tắt tự động, bảng đối soát 4 campaign, chỉ `tt_awareness` bị cờ (6,5 → 2,6)
- [ ] Manager thấy báo cáo đã publish + nguồn / định nghĩa metric, không thấy SQL / bảng thô
- [ ] Nói rõ phần chưa có: SQL Guard `EXPLAIN`, Gate 1 hash, Number check (đang `skipped`)

### Sau khi quay

- [ ] Xem lại video: không lộ API key / file `.env` / link tunnel còn sống trên màn hình
- [ ] Lưu video (đặt tên `MVP1_UC03_demo_<ngày>.mp4`) và gửi link cho nhóm
- [ ] Ghi các lỗi gặp phải vào bảng issue của A04
- [ ] Tắt Cloudflare tunnel nếu đã bật

---

## 8. Giới hạn đã biết (tại `75a2205`)

| # | Giới hạn | Chủ trì |
|---|---|---|
| 1 | Number check luôn `skipped` (chưa so số trong lời tóm tắt với bảng) | B |
| 2 | ~~`revise` ở 2 Gate trả 501~~ ✅ Đã xong ở #30 #31 | A |
| 3 | Gợi ý clarification không chọn được thành kỳ cụ thể → kẹt `needs_clarification` | B |
| 4 | Câu hỏi theo tuần ra grain tháng (nhãn `2026-10`); khoảng ngày bị gắn nhãn cả tháng | B |
| 5 | Câu so sánh 2 kỳ trả 500 `plan_build_error` | B |
| 6 | Câu yêu cầu xóa / ghi trả `unsupported`, contract quy định `write_not_allowed` | B / A |
| 7 | ~~`Dockerfile` backend lỗi quyền `/root/.local` (đang workaround trong `docker-compose.web.yml`)~~ ✅ Đã xong ở #33: cài vào `/opt/venv`, bỏ `user: "0:0"` | A |
| 8 | Ticket lưu RAM, restart là mất | A (sau MVP2) |
