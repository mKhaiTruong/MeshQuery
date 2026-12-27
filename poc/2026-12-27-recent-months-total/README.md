# "chi phí 2 tháng gần đây" → luôn 1 tổng: ✅ GO (2026-12-27)

**Vấn đề:** cùng một kiểu câu mà ra 3 loại báo cáo tuỳ LLM: "chi phí quảng cáo 2 tháng gần đây" ra so sánh, "3 tháng gần nhất" ra xu hướng, "doanh thu quy gán 2 tháng vừa qua" ra tổng.
"chi phí từ tháng 8 đến tháng 11/2026" cũng ra xu hướng, trong khi "chi phí **quảng cáo** từ…" ra tổng.
**Cách làm:** luật "chỉ số tiền + một khoảng, không nói gì thêm = 1 tổng" đã có (`planner_periods._only_names_a_range`), nay bỏ qua cụm "N tháng gần đây" khi Manager đã bấm kỳ,
và hiểu "chi phí" / "chi bao nhiêu" trơn là chi phí quảng cáo. Thêm bất kỳ chữ nào ("xu hướng", "so sánh", "ra sao", "nhân sự") → luật không chạm vào.

**Cách đo** (`run.py`, AI thật, luôn bấm nút đầu): đúng = đúng loại báo cáo **và** đúng ngày. Câu, nhãn, ngưỡng viết trước khi sửa; nửa B chỉ xem điểm tổng trước khi sửa.

| | Trước | Ngưỡng | Sau |
|---|---|---|---|
| Nửa A: phải ra 1 tổng (8) | 3 | ≥ 7 | **8** |
| Nửa B, để riêng (10) | 5 | ≥ 9 | **9** |
| Bẫy: so sánh, xu hướng, chi phí nhân sự (5 + 4) | 5 + 3 | không tệ hơn | 5 + 3 |
| AR12 · HO1 · tuần · theo kênh · tiêu tiền · campaign | 107 · 105 (K76 FLAKY) · 15 · 20 + 20 · 23 (A06 FLAKY) · 19 | 0 🟢 rớt | y hệt |

Còn sai: "chi phí **Google và Facebook** 2 tháng gần đây" vẫn ra so sánh 2 tháng (muốn 1 tổng hay mỗi kênh 1 số thì chưa rõ); "theo từng tuần 4 tuần gần nhất" bị hỏi lại mà không có nút, từ trước đã vậy.
UI: 3 tháng gần nhất = 2.925.000.000, tháng 8 đến 11 = 3.475.000.000, cả hai khớp SQL viết riêng.
