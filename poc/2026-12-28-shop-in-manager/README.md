# Một cửa: đưa CSV của shop vào `/manager`

> Ngày: 2026-12-28 · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: 🔬 đang làm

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
