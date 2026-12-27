# "chi phí từ t8 -> t11 2026" → từng tháng + tổng cả khoảng: ✅ GO (2026-12-27, issue #6)

**Vấn đề:** cùng một kiểu câu mà LLM lúc đọc là so sánh, lúc xu hướng, lúc 1 tổng. "chi phí quảng cáo 2 tháng gần đây" ra so sánh, "3 tháng gần nhất" ra xu hướng.
**Bản đầu (c7f2f64):** luôn ra 1 tổng. Đo thì đạt (8/18 → 17/18) nhưng **sai ý Khuê**: hỏi một khoảng là muốn thấy số của từng tháng 8, 9, 10, 11, kèm tổng. Nhãn của bộ đo do Claude tự đặt nên điểm cao không nói lên gì.
**Bản này:** chỉ số tiền + khoảng 2–12 kỳ, không nói gì thêm → báo cáo từng kỳ + dòng "Cộng 4 tháng". Code quyết (`planner_periods.range_intent`), không tuỳ LLM. Nói rõ "tổng / gộp" → 1 số. Dài hơn 12 kỳ → 12 kỳ gần nhất, báo cáo nói phần bị cắt (trước đó: từ chối).

**Dấu giữa 2 kỳ** (`src/agents/range_signs.py`): `->`, `→`, `=>`, "đến" là khoảng. `t9 - t10` và `t9 > t10` có thể là khoảng hoặc so sánh → hỏi bằng 2 nút, trước khi gọi LLM, trừ khi câu có chữ nói rõ ("gộp t8–t11", "trend … t8-t11"). "Trừ nhau" đi cùng nút so sánh, vì báo cáo so sánh có sẵn số chênh.

**Cách đo** (`run.py`, luôn bấm nút đầu; lần này phát lại, $0): đúng = đúng loại báo cáo **và** đúng ngày.

| | Trước | Ngưỡng | Sau |
|---|---|---|---|
| Khoảng → từng kỳ (16) | 0 | ≥ 15 | **16** |
| Câu nói rõ "tổng" → 1 số (2) | 2 | 2 | 2 |
| Bẫy: so sánh, xu hướng, chi phí nhân sự (9) | 8 | không tệ hơn | 8 |
| AR12 · HO1 · tuần · theo kênh · tiêu tiền · campaign | 107 · 105 (K76 FLAKY) · 15 · 20 + 20 · 23 (A06 FLAKY) · 19 | 0 🟢 rớt | y hệt |

Bộ tuần đổi 4 nhãn theo quyết định của Khuê: W02, W05, W14 (1 tổng → từng kỳ), W13 "dt đối soát t8-t10/2026" (→ hỏi lại).
Câu b10 ("Google **và** Facebook") được sửa sau khi đã xem nửa B, nên con số 16 không hoàn toàn là "chưa nhìn thấy".
Bộ đo bắt được 1 lỗi mà test không thấy: lược đồ plan đòi ít nhất 3 kỳ nên khoảng đúng 2 tháng làm app sập khi dựng plan. Đã sửa, có test.
UI: "chi phí từ t8 -> t11 2026" = 550 → 875 → 1.000 → 1.050 triệu, cộng 3.475.000.000; "tháng 10/2026 > tháng 11/2026" + nút khoảng = 2.050.000.000; khớp SQL viết riêng. Nút "So sánh…" mới có test, chưa bấm trên UI (cần gọi AI trả tiền).
