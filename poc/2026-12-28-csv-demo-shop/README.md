# POC: thả file của một shop lạ vào, trang có ra đúng không?

> Ngày: 2026-12-28 · Commit gốc: `6b01e5f` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: 🔄 đang chạy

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
