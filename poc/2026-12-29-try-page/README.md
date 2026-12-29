# Trang thử `/try`: mở link là thấy tiền rò, không đăng nhập

> Ngày: 2026-12-29 · Trạng thái: ✅ xong, 7/7 ngưỡng, chưa đưa lên mạng

**Vì sao:** người lạ mở app gặp màn đăng nhập, phải tự nghĩ câu hỏi rồi chờ duyệt. Trang này cho họ thấy ngay kết quả trên một shop mẫu. Cách đọc file và phép tính đã đo ở `../2026-12-28-csv-roundtrip` và `../2026-12-28-csv-demo-shop`, nên đây chỉ là nghiệm thu, không phải POC cơ chế.

**Hai shop mẫu, dữ liệu tự sinh** (`scripts/sample_shops.py`), đi qua đúng code đọc file thật:
- *Web riêng*: đơn ghi rõ chiến dịch → kết luận được từng chiến dịch.
- *Shopee*: đơn không ghi chiến dịch (file thật của sàn cũng vậy) → chỉ kết luận được phần chắc chắn lỗ. Phải cho xem cả loại này, không thì hứa quá lời.

## Nghiệm thu (chốt trước khi code)

| # | Đo | Ngưỡng |
|---|---|---|
| 1 | Số trên màn hình so với tính lại thẳng từ CSV mẫu (không dùng code của `src/shop`): 2 shop × 3 tháng × 2 mức lãi gộp | 0 sai |
| 2 | Mở khi backend tắt, chưa đăng nhập | hiện đủ, 0 lời gọi `/api` |
| 3 | Bản build thật, mạng 4G chậm (1,6 Mbps, trễ 150 ms), CPU chậm 4 lần: tới lúc đọc được dòng tiêu đề | ≤ 2,5 giây |
| 4 | Điện thoại 390 px | không tràn ngang, tiêu đề + số tiền lỗ nằm trong màn hình đầu |
| 5 | Shop Shopee | không chỗ nào nói "có lãi"; nói rõ file thiếu gì |
| 6 | Có chữ cho biết đây là số bịa | luôn thấy ở màn hình đầu |
| 7 | Mục Shop trong `/manager` sau khi dùng chung trang này | `../2026-12-28-shop-in-manager/press.mjs` đạt hết |

## Kết quả (2026-12-29, $0)

| # | Kết quả | |
|---|---|---|
| 1 | 234 số trên màn hình, 0 sai. Sửa lén 1 đơn trong CSV thì bộ kiểm báo đúng tháng, đúng chiến dịch | ✅ |
| 2 | Backend tắt: hiện đủ, 0 lời gọi `/api` | ✅ |
| 3 | 3 lần mở: 992 / 624 / 616 ms (kể cả lần đầu), tải về 245 KB | ✅ |
| 4 | Không tràn ngang; số tiền lỗ nằm ở 357 px (web riêng), 386 px (Shopee) trên 844 px | ✅ |
| 5 | Không dòng nào nói "có lãi"; tiêu đề nói thẳng "Thật bao nhiêu? File đơn không cho biết" | ✅ |
| 6 | "Shop mẫu, số bịa" ngay cạnh tên app | ✅ |
| 7 | 26/26 mục | ✅ |

Nhìn ảnh mới thấy, máy đo không bắt được: số "nhận dư" 222 triệu đứng dưới tiêu đề 589 − 293 = 296 đọc như tính nhầm (222 là phần chắc chắn, đã trừ cả đơn không nhờ quảng cáo) → trang này bỏ số đó.

Chạy lại: xem 3 dòng đầu của `press.mjs` (~25 giây).

## Chưa làm

- Trang giới thiệu chưa có nút dẫn sang `/try`.
- Thả file thật mà không cần đăng nhập: phải kiểm lại phần xoá dữ liệu khách trước.
- Tên cột file Shopee / TikTok / Facebook thật vẫn viết theo trí nhớ.
