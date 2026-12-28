# Một cửa: đưa CSV của shop vào `/manager`

> Ngày: 2026-12-28 · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: ✅ 7/7 ngưỡng đạt, chờ Khuê xem

**Ý của Khuê:** có data sẵn thì Manager hỏi thẳng như UI đầu tiên; chưa có thì mới phải thêm CSV.

- `mgr_01` (data công ty có sẵn): `/manager` y như cũ.
- `shop_01` (user demo mới, `data: own` trong `catalog/users.yaml`): mở chat thì gặp chỗ thả 2 file; có file rồi thì chat đọc **data của chính shop đó**, thêm mục Shop để xem trang tiền rò.
- Analyst vẫn duyệt 2 Gate như cũ, và cũng chạy trên data của shop đó.

## Nghiệm thu (chốt trước khi code)

| # | Đo | Ngưỡng |
|---|---|---|
| 1 | Chat trên shop: số trong báo cáo so với tính lại từ CSV | sai 0 |
| 2 | Lẫn data: câu của `shop_01` không bao giờ đọc DB công ty, câu của `mgr_01` không bao giờ đọc file shop, kể cả hỏi lại câu cũ và lúc Analyst duyệt | 0 lần |
| 3 | Chỉ số mà file của shop không đủ để tính (đơn không ghi chiến dịch, hoặc tiền hoàn chỉ là khoảng) | từ chối và nói lý do, 0 số |
| 4 | Kỳ, năm, kênh lấy từ file: ngoài khoảng thì nói đúng khoảng của shop; kênh shop không có thì nói đúng kênh shop có | 0 câu nói theo data công ty |
| 5 | Tháng file không phủ trọn | không trả lời như trọn tháng |
| 6 | UI thật, chuột thật: `shop_01` thả file → hỏi → Analyst duyệt → báo cáo → trang Shop → xoá; `mgr_01` không thấy gì khác | đạt hết |
| 7 | pytest, ruff, tsc, echo + phát lại eval | không câu nào đổi màu |

**Ngoài phạm vi:** lọc riêng kênh ngoài Facebook / Google / TikTok / Email khi shop có nhiều kênh (app nói thẳng là chưa lọc được), chế độ không cần Analyst.

## Kết quả (2026-12-28, $0, AI giả)

| # | Kết quả | |
|---|---|---|
| 1 | UI: 77.500.000 đ, ROAS 2,49 / 0,74 / 3,58, 362.834.676 đ = tính lại từ CSV; soát số trên bộ file sinh ngẫu nhiên: 729 báo cáo, sai 0 | ✅ |
| 2 | Cùng câu "chi phí quảng cáo tháng 10/2026": shop nhận 77,5 triệu, công ty nhận 1 tỉ; test chặn cả 2 chiều, kể cả lúc Analyst duyệt và lúc hỏi lại | ✅ |
| 3 | "doanh thu đối soát" khi đơn không ghi chiến dịch → từ chối, nói lý do, 0 lời gọi AI | ✅ |
| 4 | Shop có đơn năm 2027 thì nút chọn tháng là 2027; hỏi facebook → "The channels here are Shopee" | ✅ |
| 5 | Tháng không trọn → hỏi lại kỳ, không ra số | ✅ |
| 6 | `press.mjs` 25/25, có cả khổ điện thoại | ✅ |
| 7 | pytest, ruff, tsc sạch, web 76/76; echo + phát lại AR12, HO1, tuần y như `develop` | ✅ |

**3 lỗi sai số tìm ra lúc làm, đều khi thay file mới lên file cũ** (câu đã duyệt được chạy lại SQL cũ trước khi qua lớp kiểm): tháng nay không còn trọn, kênh nay không còn, và khoản hoàn tiền đến sau ngày chốt cũ bị bỏ sót. Nay `ShopConnector._held` đối chiếu mọi câu SQL với file hiện tại.

**AI thật** (`live.py`, 14 câu qua API thật): 14/14, gồm 8 câu so số với CSV, 3 câu phải hỏi lại, 2 câu phải từ chối; 2 câu ROAS / top 2 chỉ kiểm là có báo cáo.

Chưa thử: file của shop thật.

## Xem thử

```
D:\projects\Dreams\MeshQuery\.venv\Scripts\python.exe C:\Users\S16\mesh-check\csv-wt\poc\2026-12-28-shop-page\open_app.py --ai fake
```

→ http://localhost:3017/manager?as=shop_01 (chủ shop) · `/manager` (công ty) · `/analyst`. File để thả: `C:\Users\S16\mesh-check\out\shop-chat\` (`ads.csv`, `orders.csv`).
`--ai fake` chỉ biết 3 câu trong `answers.json`; `--ai readwrite` = AI thật, câu mới tốn khoảng $0,001.
