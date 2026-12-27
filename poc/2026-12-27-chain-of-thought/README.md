# POC: cho Planner nghĩ từng bước trước khi ra JSON (chain-of-thought ngắn)

- **Ý** (Khuê 2026-12-16, `IDEAS.md`): Planner đọc chỉ số → kỳ → kênh → câu này app trả lời được không, viết ra 1 field `reasoning` ngắn rồi mới điền JSON; code bỏ field đó đi.
- **Giả thuyết**: đỡ "rụt rè" và phân biệt tốt hơn giữa hỏi lại và từ chối, nhất là câu chưa được chỉnh theo.
- **Baseline**: code @61c167b. smoke26 (AR12) 26/26; HO1 lấy mỗi 4 câu 1 câu (27 câu) theo `live_ad6f61c_full`; ladder 114/160.
- **Vòng 1** (≈ $0.12): smoke26 + 27 câu HO1, 2 lượt. **1 câu 🟢 rớt = NO-GO, dừng.**
- **Vòng 2** (≈ $0.45, chỉ khi qua vòng 1): ladder. **GO** khi ≥ 122/160 (+8), câu ra kế hoạch khi lẽ ra từ chối ≤ 1, p50 ≤ +25%, $ ≤ +30%.
- Lời dặn thêm viết chung chung, không nhắc tới câu nào của ladder.

_Ngưỡng viết trước khi chạy, 2026-12-27._

## Kết quả (2026-12-27, AI thật, 2 lượt, $0.49): ❌ NO-GO

| | Baseline | Có `reasoning` | Ngưỡng |
|---|---|---|---|
| Vòng 1: smoke26 + 27 câu HO1 | 53 / 53 | 53 / 53 | 0 🟢 rớt ✅ |
| Vòng 2: ladder | 114 / 160 | **114 / 160** | ≥ 122 ❌ |
| Câu lúc được lúc không (ladder) | 4 | **12** | |
| Câu ra kế hoạch khi lẽ ra từ chối | 1 | **2** | ≤ 1 ❌ |
| $ / câu-lượt · p50 | 0.00109 · 4,3 giây | 0.00116 (+6%) · 4,5 giây (+3%) | ≤ +30% · ≤ +25% ✅ |

- Lượt đúng nhích nhẹ (232 → 240 / 320) nhưng thành câu lúc được lúc không, không thành câu đúng hẳn.
- LLM chỉ viết `reasoning` ở 293 / 452 câu trả lời của vòng 2 (65%), vì ví dụ mẫu trong prompt không có field này. Muốn thử lại thì phải thêm vào mọi ví dụ + JSON Schema, tức là thí nghiệm khác, cần ngưỡng mới.
- Chỗ hỏng chính của ladder là app **không có** thứ được hỏi, nghĩ thêm một bước không chữa được.

`src/` không bị sửa: prompt và phần đọc câu trả lời được vá trong `run_cot.py`.
