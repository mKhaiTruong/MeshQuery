# POC: lần nào app hỏi lại cũng có nút để bấm

- **Giả thuyết**: khi LLM hỏi lại bằng một câu văn, code tự đọc được câu còn thiếu gì (chỉ số, kỳ, năm) nên đưa được nút, và bấm nút thì đi tiếp được.
- **Baseline** (@5b972a9, phát lại AR12 + HO1 + bộ tuần, 2 lượt): 239 lần hỏi lại, **63 lần (26%) không có nút nào**.
- **GO**: không còn nút ≤ 10% · 0 câu 🟢 rớt (AR12, HO1, bộ tuần) · bấm nút đầu bằng AI thật: ≥ 90% đi tiếp (ra plan, hoặc hỏi điều KHÁC mà vẫn có nút), 0 lần hỏi lại y câu cũ.
- **NO-GO**: có câu bấm nút xong ra plan sai kỳ / sai chỉ số so với nút đã bấm.
- **Ngân sách**: ≤ $0.10.

_Ngưỡng viết trước khi code, 2026-12-27._

## Kết quả (2026-12-27)

| | Trước (@5b972a9) | Sau | Ngưỡng |
|---|---|---|---|
| Lần hỏi lại không có nút (AR12 + HO1 + tuần, 239 lần) | 63 (26%) | **11 (5%)** | ≤ 10% ✅ |
| AR12 / HO1 / tuần (phát lại, 2 lượt) | 107 · 105 + K76 lúc được lúc không · 15 | y hệt | 0 🟢 rớt ✅ |
| Bấm nút đầu, tối đa 3 lượt như Manager, AI thật (26 câu, 51 lần bấm) | không bấm được | **46 lần đi tiếp (90%)** | ≥ 90% ✅ |
| Hỏi lại y câu cũ sau khi bấm | | **0** | 0 ✅ |
| Plan cuối trái với nút đã bấm | | **0 / 20 plan** | 0 ✅ |

20 / 26 câu mù mờ ra được plan chỉ bằng bấm nút. **✅ GO.**

Vòng đo đầu chỉ được 60% và có 3 lần hỏi lặp. Sửa ở tầng luật, không sửa theo từng câu:
- AI thật ở lượt sau lại hỏi thứ khác bằng câu văn ("Xác nhận lại các mốc thời gian…") → những câu nhắc đó cũng có nút (kỳ đối chiếu, "5 chiến dịch cao nhất").
- Bấm "Dùng doanh thu đối soát." xong vẫn bị hỏi lại loại nào (HO1 K32) → đã bấm nút chỉ số là chốt.
- App gợi ý "Tuần 41/2026 đến tuần 43/2026" nhưng không nhận chính câu đó, vì cộng với "tháng 10/2026" thành 2 kỳ → khoảng trả lời thay cho kỳ cũ.

**Vẫn không có nút (6 / 26 câu sau khi bấm, 11 / 239 lần hỏi):** thiếu ngưỡng lọc ("kết quả không tốt" là dưới bao nhiêu?), câu gõ vỡ chữ ("ngốn tứ 10 dne691"), "tuần vừa rồi". Code không đoán được số thay Manager nên để ô gõ.

**Chi phí thật: $0.119**, vượt mức $0.10 đã đặt vì phải đo 3 vòng.

Chạy lại: `count.py` (đếm, $0) · `make_clicks.py` (chọn câu) · `press.py` + `show.py` (bấm bằng AI thật; `PRESS_CACHE=replay` = $0).
