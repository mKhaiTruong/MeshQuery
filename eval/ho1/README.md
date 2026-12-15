# HO1 — held-out "act as expected" (106 câu)

Đọc `DESIGN.md` trước. Runner dùng chung `eval/ar12/act_eval.py`.

| File | Là gì |
|---|---|
| `khue_raw.txt` / `llm_raw.txt` | câu hỏi nguyên văn (86 Khuê + 20 ChatGPT) |
| `labels_draft.md` | nhãn đã chốt với Khuê (6 ready / 81 hỏi lại / 19 từ chối) |
| `build_dataset.py` | sinh `ho1_v1.yaml` từ 3 file trên (plan câu ready = plan builder dựng từ analysis viết tay) |
| `ho1_v1.yaml` | **đóng băng** sha256 `7b38125bd84e3888464c85233aaafbdffe722cdb48f26fa8563eac200152d0fe` |
| `results/echo_a7143d4.json` | echo ($0): **101/106**, 5 fail = bug deterministic (bảng dưới) |
| `results/live_74d6bf7_rag11.json` | **baseline live** @74d6bf7: **85/106** (gap −19.8pp so AR12), $0.279 — xem `BASELINE_HO1.md` |
| `colors_baseline_74d6bf7.yaml` | màu baseline (85🟢 14🟡 7🔴) — dùng cho `compare` |

Nhóm (`category`): missing 32 · clear 30 · tricky 25 · out_of_scope 11 · adversarial 8 (K54b vào Phá).
K01–K20 chia theo DESIGN bản đầu: Rõ K02 K04 · Lắt léo K08 · Ngoài K07 K14 K20 · Phá K13 · còn lại Thiếu.
Mức chữ (`style`): L1 20 · L2 55 · L3 31 — L1 sạch có dấu (cho phép "t11"), L2 viết tắt / không dấu / trộn Anh, L3 sai chính tả hoặc lỗi Telex/VNI.

## Echo @a7143d4 — 5 câu ready bị code hỏi lại (🟡)
| id | câu | app làm | nguyên nhân |
|---|---|---|---|
| K02 | roas đối sát của email t11 năm nay | hỏi năm | không đọc "năm nay" |
| K21 | tháng 11 này … tiền quảng cáo | hỏi năm | không đọc "tháng 11 này" |
| K36 | roas ds < 1 t10 năm nay | hỏi năm | không đọc "năm nay" |
| K45 | … cộng dồn từ t8 đến t10 năm nay | hỏi năm | không đọc "năm nay" |
| K04 | compare 2 loại roas của fb vào t10.2026 | chip kênh fb | guard kênh không tin "của fb" |

## Chạy
```bash
# echo ($0)
env -u OPENAI_API_KEY PYTHONIOENCODING=utf-8 .venv/Scripts/python eval/ar12/act_eval.py run --mode echo --repeats 1 \
  --quiet --dataset eval/ho1/ho1_v1.yaml --output eval/ho1/results/echo_<sha>.json
# live (~$0.17, 2 lượt) — chỉ khi Khuê đồng ý. RAG 2 tầng = default flags.yaml (baseline), không cần tiền tố PLANNER_RAG_*=1
PYTHONIOENCODING=utf-8 .venv/Scripts/python eval/ar12/act_eval.py run \
  --mode live --repeats 2 --quiet --dataset eval/ho1/ho1_v1.yaml --output eval/ho1/results/live_<sha>_rag11.json
```
