# Báo động khi loại câu hỏi lệch khỏi bộ eval → ❌ NO-GO (2026-12-27, $0)

**Giả thuyết:** so tỉ lệ intent / từ chối của 50 câu gần nhất với AR12 + HO1 (PSI) → thấy lúc người dùng bắt đầu hỏi kiểu khác.
**Ngưỡng chốt trước khi đo:** báo động giả ≤ 5% với câu bình thường, bắt ≥ 90% khi nửa số câu ra ngoài phạm vi.

| 50 câu lấy từ | Báo động |
|---|---|
| AR12 (nửa của chính mốc) | 74% |
| HO1 (nửa còn lại của mốc) | 42% |
| VTDD / CDKD / ladder / tuần | 94 / 98 / 99 / 100% |
| 1 ngày làm việc giả lập (70% hỏi 1 con số) | 100% |
| Lệch thật: nửa số câu ngoài phạm vi | 100% |

Bắt được lệch thật nhưng câu bình thường cũng kêu: bộ eval cố tình nhiều câu bẫy (35–75% hỏi lại), không giống ai dùng thật.

**Muốn làm lại:** mốc = lịch sử của chính app (vài tuần câu thật). Không cần ghi thêm gì: ticket trong Postgres đã có trạng thái + plan.
Câu ngoài phạm vi tăng vọt thì đã có alert `unsupported_spike` (≥ 50% trong 30 phút) và `input_shift_low`.

Chạy: `python poc/2026-12-27-intent-drift/measure.py --n 50 --draws 2000 --seed 7`
