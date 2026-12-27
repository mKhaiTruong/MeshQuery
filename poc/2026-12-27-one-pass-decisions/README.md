# Model chọn 1 đáp án trong 1 lượt (kiểu "Jev"): ✅ GO ở 2 / 3 chỗ (2026-12-27, ~$0.40)

**Ý (Khuê):** gate câu nhảm, kiểm lời từ chối, kiểm metric chỉ cần **chọn 1 trong vài đáp án**, không cần viết câu. Dùng model đọc đề + các lựa chọn rồi trả
xác suất từng lựa chọn, thay cho gpt-4o-mini / gpt-4.1-mini đang viết JSON.
**Chọn biểu đồ:** hôm nay không có lời gọi AI nào ở đó (cờ `dashboard_llm` tắt), nên chưa có gì để thay.

**Ngưỡng chốt trước khi đo, xét từng chỗ, phải đạt cả 4:** lỗi nguy hiểm không nhiều hơn · số câu đúng không ít hơn · p50 nhanh hơn ≥ 30% · đảo thứ tự lựa chọn
đổi đáp án ≤ 5%. Lỗi nguy hiểm = chặn nhầm câu thật (gate), cho câu ngoài phạm vi đi tiếp (từ chối), gật với chỉ số sai (metric).

## Vòng 1: vẫn model cũ, chỉ đọc 1 token (`run.py`) → ❌ cả 3
Nhanh hơn 2–25% thôi: ~0,8 giây là đường mạng + đọc đề, không phải viết chữ. Lỗi nguy hiểm tăng (từ chối 5 → 7, metric 5 → 7), metric đổi đáp án 12/73 khi đảo thứ tự.

## Vòng 2: model quyết định thật, OpenRouter Decisions API (`run_models.py`, `report.py`)

| Chỗ | Đang chạy | jev-1.16 | gemini-decision-2 | pplx-decider-v1.2 | gpt-6-luna-decisions |
|---|---|---|---|---|---|
| Kiểm từ chối (80) | 70 đúng, 5 nguy, 1,01s, $0.365 | **75, 4, 0,29s, $0.023** ✅ | 75, 4, 0,28s, $0.087 ✅ | 74, 5, 0,32s, $0.017 ✅ | 61, 16 ❌ |
| Kiểm metric (73) | 57 đúng, 5 nguy, 1,22s, $0.144 | **71, 2, 0,29s, $0.023** ✅ | 71, 1, 0,20s, $0.080 ✅ | 71, 2, 0,32s, $0.016 ✅ | 62, 10 ❌ |
| Gate câu nhảm (cả 136 câu) | 133 đúng, 0 nguy, 0,91s, $0.071 | 131, 0, 0,29s, $0.018 ❌ | | | |

($ = mỗi 1000 lời gọi.) Gate lọt thêm 2 câu nhảm, không chặn nhầm câu thật nào: trượt ngưỡng "đúng không ít hơn" nên **giữ gpt-4o-mini**. Chọn Jev: đúng ngang
Gemini, rẻ hơn 4 lần, có nơi chạy không lưu câu hỏi (app luôn gửi `zdr: true`).

## Ghép vào app
`src/services/decisions.py` (gọi API, ghi / phát lại, tính tiền, cầu dao tổng) + `src/agents/second_opinion.py` (2 chỗ dùng) + `prompts/{metric,refusal}_decision.md`.
Cờ `decision_model` (rỗng = tắt). Lỗi, quá 5 giây, đáp án lạ → hỏi LLM như cũ.

Ghép xong mới lộ 3 thứ POC không thấy:
1. **Người kiểm đọc nhầm bản.** Từ điển đổi "chi tiền thuê văn phòng" thành "chi phí quảng cáo thuê văn phòng" rồi mới đưa đi kiểm, nên Jev gật 1.00. Giờ nó đọc
   **câu gốc** của Manager: 20/20 khoản chi khác không bị gật nhầm, 6/6 câu quảng cáo thật vẫn được gật (`other_costs.py`).
2. **Gật mà không chắc.** "tiền thuê KOL" được gật với 0.76 → "đúng" dưới 0.9 thì LLM chấm lại. Trên 73 câu: 69 đúng, 2 nguy, vẫn đạt cả 4 ngưỡng.
3. **Câu "campaign nào" ra 1 số tổng** (lỗi có từ trước, người kiểm cũ chấm nhầm nên vô tình che). "liệt kê các campaign ROAS báo cáo trên 4" ra 1 con số mà không
   báo gì. Giờ code đọc ngưỡng / chiều xếp rồi đổi thành lọc / xếp hạng; hỏi độ chênh giữa 2 loại ROAS thì hỏi lại bằng nút.

| Đo (AI thật, 2 lượt) | Trước | Sau |
|---|---|---|
| "Campaign nào" mà ra số tổng (16 câu, 8 câu giữ riêng) | 3 | **0** |
| Câu hỏi 1 số tổng thật (12 bẫy) | giữ nguyên | giữ nguyên |
| `eval/campaigns` (19 câu, mới) | | **19/19** |
| AR12 · HO1 · tuần · theo kênh · tiêu tiền | 107 · 105 (K76 FLAKY) · 15 · 20 + 20 · 23 (A06 FLAKY) | y hệt |
| Cả lượt hỏi, 1 chỉ số (`in_app.py`, p50) | 3,25s | **2,72s (−16%)** |
| Cả lượt hỏi, bị từ chối | 3,03s | **2,61s (−14%)** |

UI: 1 câu lọc, 1 câu hỏi lại rồi bấm nút, 2 câu từ chối; số khớp SQL viết riêng.

**Còn lại:** báo cáo "ROAS báo cáo cao, đối soát thấp" chỉ đánh cờ chiến dịch có ROAS báo cáo từ trung vị trở lên, nên FB Prospecting (5,0 và 0, chênh lớn nhất) nằm trong bảng
mà không có cờ. → Đã sửa cùng ngày: lời tóm tắt có thêm 1 dòng cho chiến dịch chênh lớn nhất.
