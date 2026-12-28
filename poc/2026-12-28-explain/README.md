# POC: ước lượng số dòng thật (`EXPLAIN`) trước Gate 1

> Ngày: 2026-12-28 · Commit gốc: `8b2f228` · Trạng thái: ⏸️ đo xong nửa đầu, chưa nối vào app

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Vấn đề | `DevQueryValidator.estimate_rows` luôn trả 0 → trạng thái "quá rộng" (`too_broad`) chưa từng xảy ra trong app. Câu quá nặng chỉ lộ ra sau khi Analyst duyệt: chạy 10 giây rồi bị ngắt |
| Giả thuyết | `EXPLAIN` đoán được trước câu nào sẽ quá nặng, tốn vài ms |
| Baseline | 0% câu nặng bị chặn trước Gate 1; `est_cost` = 0 ở mọi plan |
| Dữ liệu | Postgres riêng (cổng 5449), sinh 100 nghìn / 1 triệu / 3 triệu đơn trong 4 tháng, SQL mẫu đã duyệt, qua đúng connector của app |
| Ngân sách | $0, không LLM |

**GO (đủ cả 4):**
1. Câu chạy ≥ 5 giây (nửa thời gian cho phép) đều có số ước lượng cao hơn mọi câu chạy ≤ 1 giây, tức là có 1 ngưỡng tách được hai nhóm.
2. `EXPLAIN` thêm ≤ 20 ms (p95) mỗi plan.
3. DB chết → vẫn tạo được ticket như hôm nay, chờ thêm ≤ 3 giây, request khác không bị đứng.
4. 0 câu eval đổi màu.

**NO-GO:** ở 3 triệu đơn không câu nào chạm 5 giây → chưa có gì để chặn, ghi số lại và để dành.

## 2. Kết quả (chỉ đo, chưa đụng code app)

| Số đơn | Câu nặng nhất (Sales, 4 tháng) | Số dòng `EXPLAIN` đoán | `EXPLAIN` tốn (p95) |
|---|---|---|---|
| 100 nghìn | 0,28 giây | 0,3 triệu | 2 ms |
| 1 triệu | 1,2 giây | 2,0 triệu | 1,4 ms |
| 3 triệu | **10,0 giây** (1 tháng: 5,4 giây) | 7,8 triệu (1 tháng: 5,8 triệu) | 1,4 ms |

- Ngưỡng 1 ✅: mọi câu ≤ 1 giây được đoán ≤ 0,32 triệu dòng, mọi câu ≥ 5 giây ≥ 5,8 triệu. Ngưỡng nên đặt khoảng 4–5 triệu; `DEV_MAX_ROWS_SCANNED` = 1 triệu hiện nay sẽ chặn oan câu chỉ chạy 1,2 giây.
- Ngưỡng 2 ✅: ≤ 2,1 ms mỗi câu (chưa tính mở kết nối).
- Ngưỡng 3 và 4 **chưa đo**: phải nối vào app, mà đó là thêm một guard, đang tạm ngưng. Chờ Khuê.
- App ngắt câu SQL ở 10 giây (`db_query_timeout_seconds`), nên từ khoảng 3 triệu đơn câu 4 tháng bắt đầu lỗi sau khi Analyst đã duyệt. Đo trên máy cá nhân, Postgres cấu hình mặc định, dữ liệu sinh đều.

```
.venv/Scripts/python.exe poc/2026-12-28-explain/scale.py --sizes 100000 1000000 3000000 --repeats 3 --output poc/2026-12-28-explain/results.json
```
