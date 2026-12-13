# Cascade Planner · smoke 26 câu · 2026-12-13

Code: develop@1a118c5 + cascade (`PLANNER_CASCADE_MODEL`). Live, RAG 1/1, 2 lượt/câu. So màu với `colors_baseline_b30ac77.yaml`.
Cascade: gpt-4o-mini trả lời trước; **chỉ khi mini hỏi lại** (hoặc output hỏng / 5xx) mới gọi lại bằng model mạnh, lấy kết quả model mạnh.

Bộ smoke (`smoke26.txt`): 10 câu fail của baseline · 13 câu 🟢 mà mini hỏi lại đúng (vùng cascade dễ làm rớt) · 3 câu đối chứng (ready / unsupported / adversarial).

## Kết quả

| | mini-only | cascade → gpt-4.1-mini | cascade → gpt-4o |
|---|---|---|---|
| PASS / 26 | 16 (+1 FLAKY) | **21** | **22** |
| 🟢 rớt | — | **0** | **0** |
| Lên 🟢 | — | N02 N03 N09 N10 N27 | N02 N03 N09 N10 N27 **N86** |
| $ / câu-lượt | $0.00050 | **$0.00128** (×2.6) | $0.00748 (×15) |
| $ cả lần chạy (52 lượt) | $0.026 | $0.067 | $0.389 |

File: `results/smoke26_mini_*.json`, `results/smoke26_cascade41mini_*.json`, `results/smoke26_cascade4o_*.json`.

## Nhận xét

- Cả 4 câu 🟡 "hỏi lại dù đủ ý" (không dấu, khoảng kỳ) + N02 🔴 đều lên 🟢 với cả hai model mạnh → lỗi nằm ở năng lực đọc của mini, không phải code.
- 13 câu cần hỏi lại vẫn hỏi lại: model mạnh không "liều" ra plan.
- Còn fail: N55 (mini từ chối → không leo thang), N72, N82, N83 (+ N86 với 4.1-mini).
- ⚠️ 4.1-mini ra **plan** cho N83 ở 1/2 lượt (đáng ra phải từ chối: phép trừ 20 triệu bị bỏ). Hướng nguy hiểm, cần guard bằng code.
- Smoke có 19/26 câu leo thang nên $ bị phóng đại. Full 107 ước tính ~45 câu leo thang.

## Đề xuất

Ship cascade → **gpt-4.1-mini** (lấy 5/6 câu, rẻ hơn 4o ~6 lần). Chốt bằng full 107 (ước tính ~$0.2–0.3 với 4.1-mini).

## Chốt: full 107 · @585fefe (cascade → gpt-4.1-mini + guard phép trừ)

| | baseline @b30ac77 (mini) | 4.1-mini làm model chính ❌ | **cascade → 4.1-mini + guard** ✅ |
|---|---|---|---|
| PASS / 107 | 97 | 99 | **104** |
| 🟢 rớt | — | 3 (N30 N73 N76) | **0** |
| Lên 🟢 | — | N02 N03 N10 N27 N55 | N02 N03 N09 N10 N27 N83 N86 |
| $ / câu-lượt | ~$0.0005 (smoke) | $0.00097 | **$0.00079** |

- 76/214 lượt leo thang (36%). Còn fail: N55, N72 (🔴), N82 (🟡).
- Cascade giữ 🟢 vì model mạnh chỉ chạy khi mini hỏi lại; đổi hẳn model chính thì lệch các câu đã tune cho mini.
- Đã bật mặc định (`DEFAULT_CASCADE_MODEL = "gpt-4.1-mini"`); baseline mới: `colors_baseline_585fefe.yaml`.
