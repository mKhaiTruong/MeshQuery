# Nối trang tiền rò vào app

> Ngày: 2026-12-28 · Commit gốc: `4b418a4` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: ✅ xong, 8/8 ngưỡng đạt, chờ Khuê xem

Cơ chế đã đo ở `2026-12-28-csv-roundtrip` và `2026-12-28-csv-demo-shop` → không làm POC nữa, làm thẳng sau cờ `shop_page` (tắt sẵn). Bộ đọc file và phần tính chuyển vào `src/shop/`; các bộ kiểm cũ trong `poc/` nay chạy trên code thật.

## Nghiệm thu (chốt trước khi code)

| # | Đo | Ngưỡng |
|---|---|---|
| 1 | Bộ kiểm cũ chạy trên `src/shop/`: 41 bộ × 11 kiểu file, 14 bẫy, 12 lỗi cài vào | không tụt |
| 2 | Shop `sea` (134.705 dòng ads, 117.687 dòng đơn) qua API thật | 20/20 ô khớp phép tính thứ hai, 2 câu hỏi, ≤ 20 giây tính cả tải lên |
| 3 | Bấm trên UI bằng chuột thật: thả 2 file → trả lời → trang → đổi tháng, kéo lãi gộp → xoá | số trên màn hình = số tính lại từ CSV |
| 4 | Mỗi shop 1 DB: người khác không thấy, xoá là hết file trên đĩa | 0 lọt |
| 5 | Tên / SĐT / địa chỉ / ghi chú khách trong DB, `shop.json`, câu trả lời API, log | 0 |
| 6 | Trong lúc đọc file lớn, app vẫn trả lời người khác | `/health` chậm nhất ≤ 1 giây |
| 7 | Ngày chốt, tháng, tên kênh lấy từ file của shop, không lấy từ `catalog/` | shop có đơn năm 2027, kênh `shopee` vẫn đúng |
| 8 | pytest, ruff, tsc, echo + phát lại eval | sạch, không câu nào đổi màu |

## Kết quả (2026-12-28, $0)

| # | Kết quả | |
|---|---|---|
| 1 | 41 bộ: 12.664 báo cáo sai 0, 492 lần nạp sai 0, 14 bẫy im lặng 0, 1.312 trang sai 0; 12/12 lỗi cài vào bị bắt. Dữ liệu bẩn (`--messy`, 14 bộ): 0 sai. Postgres thật: 16/16 ô | ✅ |
| 2 | 20/20 ô, 2 câu hỏi, 10,7–13,8 giây từ lúc thả file (3 lần bấm) | ✅ |
| 3 | `press.mjs` 26/26: số trên màn hình = `expected.py` tính lại từ CSV, ở 3 cặp tháng × lãi gộp | ✅ |
| 4 | mỗi shop 1 thư mục riêng; người khác thấy trống; xoá là hết file, kể cả thư mục dở dang sau khi sập | ✅ |
| 5 | 0 trong DB, `shop.json`, API, log của app | ✅ |
| 6 | `/health` chậm nhất 571 ms khi đang đọc 2 file 40 MB | ✅ |
| 7 | shop năm 2027, kênh `shopee` đúng (`tests/test_shop/`) | ✅ |
| 8 | pytest 4144 pass / 24 skip; ruff, tsc sạch; web 76/76; echo 107 / 106 / 15; phát lại AR12 107/107, HO1 105/106 (K76 lúc được lúc không, có từ trước), tuần 15/15 = như `develop` | ✅ |

Chỉ mới thử với file giả: 1 shop demo trên mạng + bộ sinh của mình. **Chưa có file của shop thật nào.**

## Xem thử

```
D:\projects\Dreams\MeshQuery\.venv\Scripts\python.exe C:\Users\S16\mesh-check\csv-wt\poc\2026-12-28-shop-page\open_app.py
```

→ http://localhost:3017/manager?as=shop_01. Tắt bằng Ctrl+C. Muốn bật trong app thường: `SHOP_PAGE=1`.

**Cùng ngày:** trang `/shop` riêng đã bỏ, nay là mục Shop trong `/manager` (`../2026-12-28-shop-in-manager/`, có `press.mjs` mới).

**Ngoài phạm vi lần này:** chat trên dữ liệu của shop, file Excel, nhiều shop cho 1 tài khoản.
