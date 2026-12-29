# POC: tìm câu đã hỏi mà không đọc lại mọi ticket

> Ngày: 2026-12-29 · Commit gốc: `f6bf540` · Trạng thái: ✅ GO, đã gộp

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Vấn đề | Mỗi câu hỏi (và mỗi lần trả lời câu hỏi lại), app tìm xem Manager này đã hỏi câu y hệt chưa. Để tìm, nó dựng lại **mọi ticket của mọi người**, cả báo cáo lẫn SQL |
| Giả thuyết | Chỉ cần câu hỏi + câu trả lời của đúng Manager đó để so; khớp rồi mới đọc trọn 1 ticket |
| Baseline | Code hiện tại, Postgres thật cổng 5449, ticket đã duyệt: 1.000 ticket của 10 Manager, và 1.000 ticket của **một** Manager |
| Metric | (a) thời gian tìm, (b) server đứng lâu nhất trong lúc đó |
| Ngân sách | $0 |

**GO (đủ cả 3):**
1. Ở cả hai kiểu dữ liệu: nhanh hơn ít nhất 5 lần **và** ≤ 50 ms; server đứng không lâu hơn trước.
2. Tìm ra đúng ticket như code cũ: 1.000 câu ngẫu nhiên (đổi cách gõ, đổi Manager, đổi trạng thái, có / không câu trả lời thêm), khác 0. Cài lỗi thì phải bắt được.
3. Test xanh, bấm trên UI: hỏi lại câu đã duyệt và gửi 2 lần vẫn đúng.

**NO-GO:** code cũ ở 1.000 ticket đã < 50 ms.

## 2. Kết quả

1.000 ticket, trung vị 8 lần tìm (trước → sau):

| Ticket của | Thời gian tìm | Server đứng | Lần đầu sau khi bật app |
|---|---|---|---|
| 10 Manager | 423 → **10 ms** | 151 → 0 ms | 17 ms |
| một Manager | 405 → **34 ms** | 163 → 4 ms | 102 ms |

| Ngưỡng | Kết quả |
|---|---|
| 1. Nhanh hơn ≥ 5 lần và ≤ 50 ms | ✅ 44 lần và 12 lần. Riêng lần đầu của Manager có 1.000 ticket là 102 ms: phải chuẩn hoá hết câu cũ một lượt, sau đó nhớ |
| 2. Tìm ra đúng ticket như code cũ | ✅ 2.000 câu, 359 câu có ticket trùng, khác 0. Có cả ticket thiếu plan và ticket lệch schema. Cài lỗi quên câu trả lời: bắt 353 lần |
| 3. Test + UI | ✅ pytest, 25 test Postgres thật xanh; trên UI hỏi lại câu đã duyệt ra ngay sau 0,2 giây, gửi 2 lần vẫn là 1 ticket |

## 3. Cách làm

- `asked` đọc câu hỏi + câu trả lời của đúng Manager đó; khớp mới gọi `readable` dựng trọn 1 ticket (`src/services/ticket_reuse.py`, hàm `look`).
- Nhớ kết quả chuẩn hoá theo từng câu: riêng bước này chiếm 70–110 ms ở 1.000 ticket của một Manager.
- Ticket lệch schema thì bỏ qua như trước, không làm hỏng câu hỏi mới.

## 4. Chạy lại

Xem đầu file `run.py` (`time`, `same`).
