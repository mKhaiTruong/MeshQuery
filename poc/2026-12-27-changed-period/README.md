# POC: đổi kỳ giữa lúc trả lời ("à thôi tháng 11/2026 đi")

- **Vấn đề** (`poc/2026-12-27-messy-answers/`): hỏi "chi phí tháng 10", app hỏi năm, Manager đổi sang tháng 11/2026 → app vẫn hỏi lại tháng 10.
- **Giả thuyết**: app đã có luật thay kỳ khi kỳ cũ không có dữ liệu; dùng lại cho kỳ cũ **chưa đủ năm** khi câu trả lời chỉ nêu đúng 1 kỳ khác cùng loại.
- **Bộ đo**: `talks.yaml`, 8 cuộc đổi kỳ + 6 bẫy (loại trừ, thêm kỳ, so sánh, xu hướng, câu cảm thán), AI thật, 2 lượt.
- **GO**: ≥ 7/8 ra đúng kỳ mới, **0** kế hoạch sai kỳ ở bẫy, `messy-answers` + `typed-answers` + AR12 / HO1 / tuần không tệ đi.
- **Ngân sách**: ≤ $0.15.

_Viết trước khi code, 2026-12-27._

## Kết quả (2026-12-27, AI thật, 2 lượt): ✅ GO

| | Trước (@61c167b) | Sau | Ngưỡng |
|---|---|---|---|
| Đổi kỳ → ra đúng kỳ mới | **0 / 8** | **8 / 8** | ≥ 7 ✅ |
| Bẫy | 5 / 6 | 5 / 6 (y hệt) | xem dưới |
| `typed-answers` · `messy-answers` | 13 / 14 · 7 / 13, 0 trái ý | 13 / 14 · **9 / 13**, 0 trái ý | không tệ đi ✅ |
| AR12 · HO1 · tuần · kênh · tiêu tiền · campaign (phát lại) | | y hệt | không đổi ✅ |

- **Bẫy lệch nhãn**: "chi phí tháng 10" → "và tháng 11/2026" ra kế hoạch *so sánh* tháng 11 với tháng 10, trước và sau đều vậy. Hỏi thẳng một câu "tháng 10 và tháng 11/2026" app cũng ra đúng kế hoạch đó, và báo cáo có đủ số của cả hai tháng. Nhãn đặt chưa đúng cách app vốn hiểu "A và B", không phải do bản sửa. Xét chặt theo chữ trong thẻ thì ngưỡng "0 kế hoạch sai kỳ" không đạt; vẫn chọn GO vì bản sửa không đổi gì ở câu này.
- UI thật: "chi phí quảng cáo tháng 9" → gõ "nhầm, tháng 10/2026" → thẻ Analyst ghi *October 2026* và hiện cả hai câu → báo cáo 1.000.000.000 VND, khớp bảng gốc (tháng 9 là 875 triệu nên nhầm là thấy ngay).
- Không nhận khi kỳ cũ là một đầu của khoảng ("từ tháng 8"), câu so sánh, xu hướng, hoặc còn chữ lạ ("trừ", "không phải", "hình như … cao hơn").

Code: `planner_periods._is_another_period`. Còn lại: đổi hẳn chỉ số hoặc kênh giữa chừng ("thôi cho xem chi phí", "đổi sang tiktok").
