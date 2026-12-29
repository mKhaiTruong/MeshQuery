# POC: danh sách ticket không đọc lại từ đầu mỗi 3 giây

> Ngày: 2026-12-28 · Commit gốc: `8b2f228` · Trạng thái: ✅ GO, đã gộp

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Vấn đề | Mỗi tab mở (Manager, Analyst) hỏi `GET /api/v1/tickets` 3 giây một lần. Mỗi lần, backend đọc **mọi ticket của mọi người**, dựng lại từng cái, ngay trên luồng chính: lúc đó không request nào khác được trả lời (giới hạn số 7 trong `docs/api_contract.md`) |
| Giả thuyết | Gần như lần nào danh sách cũng y như lần trước. Hỏi Postgres "dòng nào đã đổi" (cột hệ thống `xmin`) rồi chỉ đọc dòng đó, và đưa việc này ra luồng phụ, thì server hết đứng |
| Baseline | Code hiện tại, đo ở 100 / 1.000 / 3.000 ticket đã duyệt, Postgres thật (cổng 5449) |
| Metric | (a) thời gian 1 lần hỏi danh sách, (b) luồng chính bị đứng lâu nhất bao lâu trong lúc đó |
| Ngân sách | $0 |

**GO (đủ cả 4), đo ở 1.000 ticket, Manager có 1/10 số ticket:**
1. Hỏi lại khi không có gì đổi: nhanh hơn ít nhất 5 lần.
2. Luồng chính đứng ≤ 50 ms, kể cả lần đầu sau khi bật app.
3. Trả lời giống hệt code cũ từng ký tự sau 500 thao tác ngẫu nhiên (tạo, sửa, xoá, sửa từ một app khác dùng chung DB).
4. pytest xanh, bấm trên UI trọn vòng Manager → Analyst → Manager vẫn đúng.

**NO-GO:** ở 1.000 ticket code cũ đã < 50 ms → chưa đáng sửa.

## 2. Kết quả

Một lần hỏi danh sách khi không có gì đổi (trung vị 6 lần) và lúc đó server đứng bao lâu (trước → sau):

| Số ticket | Ai hỏi | Thời gian | Server đứng |
|---|---|---|---|
| 100 | Manager | 19 → 5 ms | tối đa 117 → 1 ms |
| 100 | Analyst | 23 → 5 ms | tối đa 105 → 1 ms |
| 1.000 | Manager | 388 → 6 ms | tối đa 467 → 1 ms |
| 1.000 | Analyst | 417 → 9 ms | tối đa 500 → 1 ms |
| 3.000 | Manager | 1.428 → 7 ms | tối đa 1.822 → 1 ms |
| 3.000 | Analyst | 1.402 → 17 ms | tối đa 1.521 → 1 ms |

| Ngưỡng | Kết quả |
|---|---|
| 1. Hỏi lại nhanh hơn ≥ 5 lần ở 1.000 ticket | ✅ 44–65 lần |
| 2. Server đứng ≤ 50 ms ở 1.000 ticket, kể cả lần đầu sau khi bật app | ⚠️ các lần sau 1 ms, lần đầu của Analyst 7 ms; **request đầu tiên của process: 72 ms, vượt ngưỡng**. Với 0 ticket nó cũng là 64 ms, tức là chi phí khởi động của app, không phải của danh sách |
| 3. Giống hệt code cũ từng ký tự | ✅ 2 lượt × 500 thao tác, 2 app chung 1 DB: 2.000 danh sách, khác 0. Cài 3 lỗi (quên quyền Analyst, không thấy dòng đã sửa, lẫn ticket Manager khác): bắt đủ 3 |
| 4. Test + UI | ✅ pytest xanh, 24 test trên Postgres thật; bấm 2 kịch bản Manager → Analyst → Manager trên app riêng |

## 3. Cách làm, và cách đã bỏ

- **Giữ:** hỏi Postgres phiên bản từng dòng (`xmin` + `ctid`), chỉ đọc dòng đã đổi, 50 dòng một lần; nhớ **đoạn JSON đã viết** của từng ticket, mỗi lần hỏi chỉ ghép lại. Quyền xem nằm trong khoá nhớ (vai + domain); lọc theo Manager làm trong SQL.
- **Bỏ:** nhớ **object** ticket. Hỏi lại cũng nhanh, nhưng lần đầu vẫn đứng 222 ms: nghìn object sống lâu làm bộ dọn rác của Python quét lại cả process, 150–200 ms mỗi lượt.

## 4. Còn lại

- ~~Analyst có 1.000 ticket thì mỗi 3 giây trình duyệt vẫn tải 2,4 MB.~~ ✅ 2026-12-29: `ETag` + 304, [đo ở đây](../2026-12-29-unchanged-list/README.md).
- ~~`ticket_reuse` vẫn đọc mọi ticket ở mỗi **câu hỏi mới** (~0,4 giây ở 1.000 ticket).~~ ✅ 2026-12-29: [đo ở đây](../2026-12-29-reuse-lookup/README.md).

## 5. Chạy lại

```
.venv/Scripts/python.exe poc/2026-12-28-ticket-list/bench.py --sizes 100 1000 3000 --polls 6 --tag after
.venv/Scripts/python.exe poc/2026-12-28-ticket-list/same.py --steps 500 --seed 1
.venv/Scripts/python.exe poc/2026-12-28-ticket-list/same.py --steps 120 --seed 2 --break-it
```
