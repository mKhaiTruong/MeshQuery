# POC: danh sách không đổi thì trình duyệt không tải lại

> Ngày: 2026-12-29 · Commit gốc: `b9b82f9` · Trạng thái: ✅ GO, đã gộp

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Vấn đề | POC `2026-12-28-ticket-list` làm server hết đứng, nhưng trình duyệt của Analyst vẫn tải và đọc lại cả danh sách 3 giây một lần (2,4 MB ở 1.000 ticket), dù gần như lần nào cũng y như lần trước |
| Giả thuyết | Server gửi kèm dấu vân tay của danh sách (`ETag`); lần sau trình duyệt đưa lại dấu đó, trùng thì server trả `304` rỗng, trình duyệt giữ nguyên danh sách đang có: không tải, không đọc JSON, không so từng ticket |
| Baseline | Code hiện tại, bản web `next build`, Edge headless, 1.000 ticket đã duyệt (Manager có 100), Postgres thật cổng 5449 |
| Metric | mỗi lần hỏi: (a) KB tải về, (b) ms luồng chính của trình duyệt bận, (c) lần kẹt dài nhất. Đo ở máy thường và ở CPU chậm đi 4 lần (máy văn phòng cũ) |
| Ngân sách | $0 |

**GO (đủ cả 4), đo ở 1.000 ticket, Analyst:**
1. Không có gì đổi: tải ≤ 2 KB mỗi lần, luồng chính bận ít hơn ít nhất 5 lần (đã trừ phần nền của trang, đo với 1 ticket).
2. Có thay đổi thì danh sách trên trình duyệt giống hệt danh sách hỏi thẳng server, sau 300 thao tác ngẫu nhiên (tạo, sửa, xoá, đổi người dùng): khác 0.
3. Lúc có thay đổi không chậm hơn trước quá 10%.
4. Test xanh, bấm trên UI trọn vòng Manager → Analyst → Manager vẫn đúng.

**NO-GO:** ở CPU chậm 4 lần, code hiện tại kẹt < 50 ms mỗi lần hỏi → người dùng không thấy gì, chưa đáng sửa.

## 2. Kết quả

1.000 ticket, trung bình mỗi lần hỏi (trước → sau). "Bận thêm" = luồng chính bận, đã trừ phần nền của trang (đo với 1 ticket).

| Ai đang mở | Tình huống | Tải về | Bận thêm | Kẹt lâu nhất |
|---|---|---|---|---|
| Analyst | không đổi, máy thường | 2.407 → **0,3 KB** | 51 → 0 ms | 0 → 0 ms |
| Analyst | không đổi, CPU chậm 4 lần | 2.407 → **0,3 KB** | 281 → 52 ms | **143 → 0 ms** |
| Manager (100 ticket) | không đổi | 147 → **0,3 KB** | 6 → 5 ms | 0 → 0 ms |
| Manager (100 ticket) | không đổi, CPU chậm 4 lần | 147 → **0,3 KB** | như cũ (đồng hồ trên trang chiếm phần lớn) | như cũ |
| Analyst | có 1 ticket đổi, máy thường | 2.407 → 2.407 KB | như cũ | 0 → 0 ms |

Hai dòng "như cũ" đo riêng với mẫu lớn hơn: 2 tab mỗi bản, 15–24 lần hỏi mỗi tab.

Một tab Analyst để yên: khoảng **2,9 GB mỗi giờ → 0,4 MB**.

| Ngưỡng | Kết quả |
|---|---|
| 1. Không đổi: ≤ 2 KB, bận ít hơn ≥ 5 lần | ✅ 0,3 KB; 5,4 lần ở CPU chậm, ở máy thường không còn đo được |
| 2. Giống hệt danh sách hỏi thẳng server | ✅ 2 lượt × 300 thao tác, đổi người dùng ngay trong tab: khác 0. Cài lỗi báo nhầm "không đổi": bắt 17 lần |
| 3. Lúc có thay đổi không chậm hơn 10% | ✅ 90,3 so với 90,3 ms (4 tab × 24 lần hỏi). Lượt đo đầu chỉ 5 lần hỏi ra +10,7%, là nhiễu nên đo lại với mẫu lớn hơn |
| 4. Test + UI | ✅ pytest, web test xanh; bấm trọn vòng Manager → Analyst → Manager trên app riêng |

## 3. Cách làm

- Dấu `ETag` băm từ **đúng những byte sẽ gửi**, không phải từ phiên bản dòng trong DB: khác người xem, khác quyền hay khác 1 chữ là khác dấu, nên không thể đưa nhầm danh sách của người khác.
- Trình duyệt tự giữ danh sách lần trước ở `web/lib/api.ts` (`pollList`) và trả lại **đúng mảng cũ**, để React không vẽ lại.

## 4. Còn lại

- Chỉ 1 ticket đổi thì vẫn tải lại cả danh sách. Muốn bớt nữa thì gửi riêng ticket đã đổi, hoặc bỏ báo cáo khỏi danh sách (đổi contract). Chưa đáng làm: thay đổi hiếm hơn nhiều so với nhịp 3 giây.
- Đo bằng nhịp hỏi 1 giây cho nhanh; app thật vẫn 3 giây.

## 5. Chạy lại

Xem đầu file `run.py` (`build`, `measure`, `same`).
