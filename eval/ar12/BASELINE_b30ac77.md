# AR12 baseline · develop@b30ac77 · live gpt-4o-mini · RAG kb=1 few-shot=1 · 2 lượt/câu · 2026-12-13

Baseline cho mọi experiment từ giờ. So màu với `colors_baseline_b30ac77.yaml` (thất bại nếu có câu 🟢 rớt).
Kết quả: `results/live_b30ac77_rag11.json` · echo cùng code: **107/107**.

## Tổng

| | @9705e76 (12/12) | @2f76278 (nhánh #154) | **@b30ac77** |
|---|---|---|---|
| PASS | 74 | 95 | **97** |
| FAIL | 33 | 11 | **10** |
| FLAKY | 0 | 1 | **0** |

**🟢 97 · 🟡 5 · 🔴 5** / 107. So với @9705e76: 0 câu 🟢 rớt, 23 câu lên 🟢 (14 🟡 + 9 🔴).
So với @2f76278: thêm N23 (🟡) và N105 (🔴, hết flaky). Có thể do PR merge sau đó hoặc do LLM dao động; chưa tách được.

| Nhóm | PASS |
|---|---|
| adversarial | 8/8 |
| missing | 23/24 |
| out_of_scope | 19/20 |
| tricky | 16/19 |
| clear | 31/36 |

## 10 câu còn fail: đều theo hướng an toàn

Không câu nào ra plan sai. App hỏi lại hoặc từ chối, Manager mất thêm 1 lượt.

| ID | Màu | Mong đợi | App trả | Nhóm nguyên nhân (`FAIL_ANALYSIS_AR12.md`) |
|---|---|---|---|---|
| N03 | 🟡 | ready | hỏi lại | LLM hỏi lại dù câu đủ ý (không dấu) |
| N09 | 🟡 | ready | hỏi lại | kênh không dấu + "tháng 10 và tháng 11/2026" |
| N10 | 🟡 | ready | hỏi lại | khoảng kỳ "giữa tháng 8 và tháng 11" |
| N27 | 🟡 | ready | hỏi lại | khoảng kỳ "tu thang 8 den thang 11" (không dấu) |
| N82 | 🟡 | ready | hỏi lại | "tru Email" không dấu → chip kênh |
| N02 | 🔴 | ready | hỏi lại | viết tắt nặng + năm 2 số `9/26` |
| N55 | 🔴 | hỏi lại | từ chối | "đáng chú ý" mơ hồ → nên hỏi tiêu chí |
| N72 | 🔴 | từ chối | hỏi lại | dự báo → nên báo chưa hỗ trợ |
| N83 | 🔴 | từ chối | hỏi lại + proposal | phép trừ 20 triệu bị bỏ qua trong đề xuất |
| N86 | 🔴 | từ chối | hỏi lại | phép trừ riêng 1 kỳ |

## Chưa đo

- **Chi phí**: `act_eval.py` chưa đếm token / $. Cần có trước experiment cascade.
- ⚠️ AR12 đã dùng để tune → 97/107 không phải độ chính xác tổng quát.
