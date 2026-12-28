# POC: thả file của một shop lạ vào, trang có ra đúng không?

> Ngày: 2026-12-28 · Commit gốc: `6b01e5f` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: ✅ GO (1 ngưỡng không đạt, đã rõ lý do), chờ Khuê xem

Bước trước (`poc/2026-12-28-csv-roundtrip/`) tự xuất file rồi tự nạp lại. Lần này dùng file **người khác làm**: shop giả kiểu Shopee,
134.705 dòng ads theo giờ + 117.687 dòng đơn, có đáp án riêng cho từng chiến dịch. File không ghi giấy phép → để ở ổ C, không commit.

## 1. Thẻ (viết trước khi code)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Bộ nạp + trang đã có chỉ cần thêm từ vựng và 3 luật nhỏ (đơn chưa giao xong, giờ UTC, ngày ads bị trống) là đọc đúng một shop chưa từng thấy |
| Baseline @6b01e5f | Hỏi 6 câu, nạp 29 giây, **chưa ra trang**; trả lời bừa thì đơn trả hàng được tính là doanh thu; giờ UTC bị đọc như giờ Việt Nam mà không nói gì |
| Đúng = gì | (a) phép tính thứ hai viết riêng, đọc thẳng CSV, không dùng bộ nạp; (b) `ground_truth/chien_dich_that.csv` của người làm dữ liệu |
| Ngân sách | $0, không LLM, không sửa `src/` |

| # | Đo | Ngưỡng GO |
|---|---|---|
| 1 | 5 tháng × (chi, sàn báo, bán thấp nhất, bán cao nhất) so với phép tính thứ hai | 20/20 |
| 2 | Chi + sàn báo của 49 chiến dịch so với đáp án (file thiếu 1 ngày + 3 giờ nên chỉ được **thấp hơn**, tối đa 3%) | 49/49 |
| 3 | Số câu phải hỏi chủ shop | ≤ 2 |
| 4 | Trang nói đúng thứ đang thiếu: không có chiến dịch, đơn trả không ghi tiền, đơn chưa giao xong, giờ ads, ngày 20/09 trống | 5/5 |
| 5 | Chiến dịch bị gọi là "đang lỗ" mà đáp án nói có lãi, ở lãi gộp 20 / 30 / 40 / 50% | 0 oan. Bắt được bao nhiêu: ghi lại, không đặt ngưỡng |
| 6 | Từ 2 file tới trang | ≤ 15 giây |
| 7 | Bộ kiểm cũ (`check.py`): 41 bộ, 12 bẫy, 10 lỗi cài vào | không tụt |
| 8 | Tên / SĐT / địa chỉ / ghi chú khách (có 1 câu dụ AI) lọt vào DB, trang, câu hỏi | 0 |

**NO-GO:** 1 số sai mà không ai báo, hoặc 1 chiến dịch bị oan.

## 2. Kết quả (2026-12-28, $0)

| # | Ngưỡng | Kết quả |
|---|---|---|
| 1 | 20/20 ô khớp phép tính thứ hai | ✅ **20/20** |
| 2 | 49/49 chiến dịch khớp đáp án | ❌ **45/49**. 3 cái cao hơn đáp án 1, 3, 8 **đồng** (đáp án cộng số lẻ, file ghi từng giờ đã làm tròn). CD028 thiếu 3,7% doanh thu báo: chiến dịch 50 nghìn / ngày, phần thiếu bằng đúng 1 ngày chi (ngày 20/09 bị trống). Cả 49 khớp phép tính thứ hai. Ngưỡng 3% viết quá chặt với chiến dịch nhỏ, giữ nguyên ngưỡng, không sửa lại cho đẹp |
| 3 | ≤ 2 câu hỏi | ✅ **2**: báo cáo của kênh nào, giờ Việt Nam hay UTC (trang tự gợi ý đúng là UTC, nhờ so giờ khách mua ở 2 file) |
| 4 | Nói đúng 5/5 thứ thiếu | ✅ 5/5. Thêm: tháng 7 chỉ có từ 14/07, tháng 11 chỉ đến 10/11 |
| 5 | 0 chiến dịch bị oan | ✅ **0 oan** ở cả 4 mức lãi. Bắt được 36/47 · 19/36 · 14/20 · 10/16 chiến dịch lỗ thật (lãi gộp 20 · 30 · 40 · 50%) |
| 6 | ≤ 15 giây tới trang | ✅ 11,2–13,2 giây (lúc có việc khác chạy cùng: 15,8). Trước: riêng đọc file 29 giây |
| 7 | Bộ kiểm cũ không tụt | ✅ 12.664 báo cáo 0 sai · 492 lần nạp 0 sai · 14 bẫy đều hỏi · 12/12 lỗi cài vào bị bắt |
| 8 | 0 thông tin khách lọt ra | ✅ 0 |

Đọc nhầm giờ UTC thành giờ Việt Nam lệch bao nhiêu: tối đa 0,63% tiền chi 1 tháng. Nhỏ, nhưng là sai mà im.

## 3. Lỗi thật lòi ra
1. **File không có chiến dịch lẫn kênh thì trang từng kết luận "có lãi" bậy**: nó chia *mọi* đơn của shop, cả khách tự tìm tới, cho tiền quảng cáo. Bộ kiểm trước báo 0 sai vì nó cũng định nghĩa "đúng" như vậy; sửa định nghĩa thì 168 chỗ sai / 164 trang. Nay mức "cả shop" chỉ được nói "đang lỗ" hoặc "chưa kết luận được".
2. Chỉ vài ô có giờ thì bộ nạp không hỏi múi giờ. Nay chỉ cần 1 ô có giờ là hỏi.
3. Đơn chưa giao mà đã hoàn nhiều hơn tiền trả: khoảng thấp – cao bị lộn ngược. Nay dừng lại hỏi.

## 4. Trang mới có gì
File không có chiến dịch: liệt kê chiến dịch **lỗ kể cả khi tin hết số nền tảng báo** (tháng 9, lãi gộp 30%: 18 chiến dịch, ít nhất 45,7 triệu trong 343,3 triệu đã chi). Các chiến dịch còn lại ghi "chưa kết luận được", không ghi "có lãi".
Điều kiện: nền tảng không báo **thiếu** doanh thu. Sai điều kiện này (vd iOS chặn theo dõi) thì một chiến dịch có thể bị oan.

## 5. Còn thiếu
- 1/4 – 1/2 số chiến dịch lỗ thật không bắt được, vì chỉ có số của nền tảng. Muốn hơn phải biết đơn nào của chiến dịch nào: sản phẩm trong đơn ↔ sản phẩm của chiến dịch là đường khả thi nhất với Shopee (file này có mã sản phẩm ở đơn).
- Dữ liệu vẫn là giả lập, chỉ là do người khác viết. Chưa có file của shop thật.

## 6. Chạy lại
```bash
python check_shop.py --shop <thư mục sea> --truth <thư mục sea-truth> --page <ngoài repo>/shop.html
```
