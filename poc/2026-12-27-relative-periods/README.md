# "tuần trước", "3 tháng gần nhất" → nút đúng kỳ ngay: ✅ GO (2026-12-27, ~$0.06)

**Vấn đề:** hỏi "tuần trước" thì app đưa nút **tháng**, bấm vào ra báo cáo tháng. "Xu hướng 3 tháng gần nhất" đưa nút 1 tháng, bấm vào là cụt. "Tuần vừa rồi" không có nút.
**Cách làm:** `src/agents/relative_periods.py` đọc chữ bằng code, tính ngày theo mốc dữ liệu (`as_of_date` 05/12/2026, giống "năm nay"), đưa kỳ đó lên **nút đầu tiên**. App không tự
quyết: Manager vẫn bấm xác nhận. Không đọc khi mơ hồ ("2 tháng trước", "so với tháng trước") hoặc dữ liệu không đủ ("quý trước", "12 tháng gần nhất"). Nút tuần ghi thêm ngày ("Tuần 48/2026 23 – 29 Nov").
Kèm theo: câu nói chuyện tiêu tiền mà chỉ thiếu kỳ ("tháng trước TikTok tiêu bao nhiêu") không bị hỏi "chỉ số nào" nữa.

**Cách đo** (`press_first.py`, AI thật): Manager chỉ bấm nút đầu tiên, tối đa 3 lần; đúng = ra plan đúng ngày. Bộ câu, nhãn và ngưỡng viết trước khi sửa, nửa B để riêng.

| | Trước | Ngưỡng | Sau |
|---|---|---|---|
| Nửa A (11 câu) | 8 | ≥ 10 | **11** |
| Nửa B (12 câu, để riêng) | 3 | ≥ 10 | **11** |
| Câu có sẵn kỳ (2) | 2 | không đổi | 2 |
| AR12 · HO1 · tuần · theo kênh · tiêu tiền · campaign | 107 · 105 (K76 FLAKY) · 15 · 20 + 20 · 23 (A06 FLAKY) · 19 | 0 🟢 rớt | y hệt |

Câu còn sai: "chi phí quảng cáo 2 tháng gần đây" → LLM hiểu là so 2 tháng với nhau.
Trên đường đi: bản đầu của luật "tiêu tiền" làm K76 rớt hẳn (câu đã có kỳ, thiếu thứ khác) → luật chỉ áp khi câu chưa có kỳ nào.
UI: "3 tháng gần nhất" ra xu hướng, số khớp SQL viết riêng; "tuần trước" ra tuần 48, báo "Không có dữ liệu" (đúng: dữ liệu mẫu tháng 11 chỉ có ngày 5–8).
