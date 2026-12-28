# POC: xuất 2 file CSV rồi nạp lại, số có còn đúng không?

> Ngày: 2026-12-28 · Commit gốc: `961b2d7` · Nhánh **chỉ ở máy** `local/csv-roundtrip` (repo public, chưa được push) · Trạng thái: ✅ GO, chờ Khuê xem

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Từ 2 file phẳng (báo cáo ads + danh sách đơn), code tự đoán cột và nạp vào DB mới mà mọi báo cáo của app vẫn đúng từng đồng; file thiếu cột thì app nói thiếu gì, không in số sai |
| Baseline | App hôm nay không nhận file. Đo tay 2026-12-27: đủ cột 0/16 ô lệch; thiếu cột chiến dịch → ROAS thật = 0,0 ở cả 4 chiến dịch, 2 cờ oan, không một lời báo |
| Đúng = gì | So với `Truth` trong `eval/numbers/audit.py`, tính từ **dòng gốc trước khi xuất**, không phải từ DB vừa nạp (so với DB vừa nạp thì lỗi của bộ nạp vô hình) |
| Dữ liệu | Seed trong `db/` + 40 bộ ngẫu nhiên của `audit.py` (hoàn ngày 29/30/31, đơn nhiều chiến dịch, đơn không chiến dịch, tiền lẻ). Điểm chia trong bộ ngẫu nhiên đổi thành chia đều, vì file chỉ ghi được "đơn này của A; B" và luật đã duyệt là chia đều |
| Ngân sách | $0, không LLM. Không sửa `src/`. File dữ liệu để ở ổ C |

**Ngưỡng GO (cần đủ cả 5):**

| # | Đo | Ngưỡng |
|---|---|---|
| 1 | File đủ cột, seed: 16 ô chiến dịch × tháng (chi, nền tảng báo, thực thu, cờ) + toàn bộ câu hỏi của `audit.py` trên seed và 40 bộ ngẫu nhiên | 16/16 khớp · 0 báo cáo sai · 0 sập |
| 2 | Cùng dữ liệu viết 10 kiểu (số Việt `1.234.567,50`, số Mỹ, ngày `dd/mm/yyyy`, có giờ, dấu `;`, tab UTF-16, tên cột Facebook / Google / Shopify, dòng tổng cuối file, 1 đơn nhiều dòng hàng…) | mỗi kiểu ra đúng DB cũ, hoặc dừng lại hỏi. **0 lần nạp sai mà im** |
| 3 | 6 file thiếu cột (không chiến dịch / không cả kênh / tiền hoàn không ngày / chỉ có chữ "đã hoàn" / 1 chiến dịch mỗi đơn / không có giảm giá), seed + 40 bộ | 0 số sai: số in ra phải bằng số thật, hoặc là khoảng chứa số thật. Trang nêu đúng thứ đang thiếu 6/6 |
| 4 | Cài 10 lỗi đã biết vào bộ nạp | bắt 10/10 |
| 5 | Cột tên khách / SĐT / địa chỉ / email trong file đơn | 0 giá trị lọt vào DB, trang, hay câu hỏi |

**NO-GO:** có 1 số sai mà không ai báo ở mục 1 hoặc 2.
**Ghi thêm, không tính vào ngưỡng:** thời gian nạp 100.000 đơn.

**Không nằm trong POC này:** đọc file Excel, giao diện thả file, mỗi shop 1 DB, đăng nhập, ngày chốt / tháng đang gắn cứng trong app, chat trên file thiếu cột.

## 2. Kết quả (2026-12-28, $0)

| # | Đo | Ngưỡng | Kết quả |
|---|---|---|---|
| 1 | Seed, 16 ô chiến dịch × tháng | 16/16 | **16/16** (DuckDB, và Postgres thật qua đúng connector của app) |
| 1 | Toàn bộ câu hỏi của `audit.py`, seed + 40 bộ ngẫu nhiên | 0 sai, 0 sập | **12.664 báo cáo: 0 sai, 0 sập** (737/737 ô) |
| 2 | 11 kiểu viết file × 41 bộ | 0 lần nạp sai mà im | **451 lần nạp, 0 sai** · 12 file bẫy: cả 12 dừng lại hỏi |
| 3 | 6 kiểu thiếu cột (+ đủ cột) × 41 bộ × 4 tháng | 0 số sai, nêu đúng thứ thiếu | **1.148 trang, 0 số sai**, 0 lần nêu sai |
| 4 | Lỗi cài vào bộ nạp | 10/10 | **10/10** |
| 5 | Tên / SĐT / địa chỉ / email khách lọt ra | 0 | **0** |
| | Đọc 100.000 đơn (6,2 MB) | | 6,9 giây, lúc máy đang chạy việc khác |

**✅ GO về cơ chế:** file phẳng 2 cái là đủ để app trả đúng số, không phải sửa SQL hay phần đối soát.

### Bộ kiểm bắt được gì trong lúc làm
- Lần đầu chỉ bắt 8/10 lỗi cài vào: 1 lỗi tôi cài hụt (sửa mà không đổi gì), 1 lỗi chỉ lộ ở file bẫy mà lúc đó chưa chạy bẫy. Sửa bộ kiểm rồi mới được 10/10.
- Chạy thêm 12 bộ **tên chiến dịch bẩn** (ngoài thẻ) lòi ra 2 lỗi thật của bộ nạp, đã sửa: mã của chiến dịch này trùng tên chiến dịch kia → tiền sang nhầm chiến dịch (nay cả cột chỉ đọc theo mã hoặc theo tên, lẫn lộn thì hỏi); tên có dấu `;` bị cắt đôi. Sau khi sửa: 1.245 báo cáo, 288 trang, 0 sai. Riêng kiểu "chỉ ghi đã hoàn" không chạy ở bộ bẩn, vì ở đó khách được hoàn nhiều hơn số đã trả.

### File thiếu cột vẫn nói được bao nhiêu (lãi gộp 30%)
Tỉ lệ dòng kết luận chắc được "đang lỗ" / "có lãi": thiếu ngày hoàn 98% · chỉ có chữ "đã hoàn" 96% · thiếu giảm giá 89% (chỉ nói được "đang lỗ") · thiếu chiến dịch: 100% nhưng chỉ theo kênh. Đơn trong dữ liệu ngẫu nhiên lỗ nặng nên dễ kết luận; đừng coi là % của shop thật.

## 3. Trang xem thử
`python render.py` → mở `leak.html`. Chọn kiểu file, tháng, kéo mức lãi gộp. Mọi số lấy từ câu hỏi đã duyệt của app, trang chỉ trừ và so sánh.

## 4. Chưa biết / còn thiếu
1. **Tên cột thật.** Tên cột Facebook / Google / Shopify ở đây viết theo trí nhớ, chưa đối chiếu file thật. Cần file đơn của 1 shop thật (chỉ dòng tên cột là đủ).
2. **Chat trên file thiếu cột:** app chỉ giữ 1 con số, không giữ khoảng, nên câu trả lời trong chat sẽ là đầu cao. Phải chặn hoặc báo trước khi mở chat cho file loại này.
3. Mỗi đơn chỉ 1 chiến dịch (đa số file thật) → số theo chiến dịch là luật khác với "chia đều" của app. Bộ nạp có ghi chú điều này (`notes`), nhưng trang xem thử và app chưa hiện ra.
4. Ngày chốt 2026-12-05, tháng 08–11/2026, 4 kênh vẫn gắn cứng trong app. Đây là việc đầu tiên nếu đi tiếp.
5. "Tổng tiền" của nhiều phần mềm có thể gồm cả phí ship; chưa xử lý.

## 5. Chạy lại
```bash
python check.py --datasets 41 --seed 5 --workers 8            # ngưỡng 1, 2, 3, 5, ~50 giây
python check.py --datasets 12 --seed 5 --workers 3 --messy --every 3
python check.py --datasets 3 --seed 5 --workers 10 --every 12 --break-it
python one_postgres.py                                        # Postgres thật, cụm riêng cổng 5449
python speed.py 100000
```
