# AR12 — held-out "act as expected" (107 câu)

Chuyển từ `FinalProject/heldout/` (2026-12-13). ⚠️ Đã dùng để tune → không còn là held-out sạch.

PASS = app **hành xử đúng**: `ready` đúng plan (hoặc hỏi lại kèm proposal đúng plan), hỏi lại khi thiếu thông tin, từ chối khi ngoài phạm vi. Mọi lượt phải pass, không thì `FLAKY`.

| File | Là gì |
|---|---|
| `planner_unseen_v2.yaml` | 107 câu + nhãn (sha256 `7848b842…127a`) |
| `act_eval.py` | runner: `run` (echo/live) + `compare` theo màu |
| `colors_baseline_9705e76.yaml` | màu 🟢🟡🔴 từng câu @9705e76 (74/19/14) |
| `BASELINE_AR12.md` | báo cáo baseline + nguyên nhân từng câu 🟡🔴 |
| `FAIL_ANALYSIS_AR12.md` | 11 câu còn fail sau #154 |
| `REVIEW_AR12.md` | bảng review nhãn |
| `results/live_9705e76_rag11.json` | live baseline: 74 PASS |
| `results/live_2f76278_rag11.json` | live sau #153/#154: **95 PASS** / 11 FAIL / 1 FLAKY |
| `results/live_b30ac77_rag11.json` | **baseline hiện tại** @b30ac77 (2026-12-13): **97 PASS** / 10 FAIL / 0 FLAKY |
| `BASELINE_b30ac77.md` | **report baseline hiện tại** (10 câu fail + nguyên nhân) |
| `colors_baseline_b30ac77.yaml` | màu baseline hiện tại (97🟢) — dùng cho `compare` từ giờ |
| `results/echo_bdc2604.json` | echo @bdc2604 (2026-12-13): 107/107 |
| `smoke26.txt` | bộ smoke 26 câu (10 fail + 13 🟢 hỏi lại + 3 đối chứng), dùng với `--only $(cat …)` |
| `results/live_b179b7b_rag11_41mini.json` | full 107 với `MODEL_CLASSIFY=gpt-4.1-mini`: 99 PASS nhưng 3 🟢 rớt (N30 N73 N76) → ❌ |
| `results/live_585fefe_rag11_cascade41mini.json` | **baseline mới** @585fefe: cascade mini → 4.1-mini + guard phép trừ, **104 PASS** / 3 FAIL, $0.00079/câu-lượt |
| `colors_baseline_585fefe.yaml` | màu baseline mới (104🟢) — dùng cho `compare` từ giờ |
| `results/live_d611f9f_rag11_cascade41mini.json` | **baseline mới** @d611f9f: + guard dự báo / `tru <kênh>` / tiêu chí cảm tính, **107/107 PASS**, $0.00081/câu-lượt |
| `colors_baseline_d611f9f.yaml` | màu baseline mới (107🟢) — dùng cho `compare` từ giờ |
| `CASCADE_smoke26.md` | experiment cascade mini → 4.1-mini / 4o trên smoke (kèm $) |

## Chạy (từ gốc repo)

```bash
# echo — miễn phí: LLM giả trả đúng nhãn → fail = code deterministic làm hỏng (bug 🟡)
env -u OPENAI_API_KEY PYTHONIOENCODING=utf-8 \
  .venv/Scripts/python eval/ar12/act_eval.py run --mode echo \
  --dataset eval/ar12/planner_unseen_v2.yaml --output eval/ar12/results/echo_<sha>.json

# live — TỐN TIỀN (gpt-4o-mini, ~vài cent). Cấu hình = profile `baseline` (mặc định của live), 2 lượt
PYTHONIOENCODING=utf-8 .venv/Scripts/python eval/ar12/act_eval.py run --mode live --profile baseline --repeats 2 \
  --dataset eval/ar12/planner_unseen_v2.yaml --output eval/ar12/results/live_<sha>_rag11.json

# so màu: FAIL nếu có câu 🟢 rớt (file --new là tập con, vd smoke → chỉ so các câu có mặt). In cả $.
PYTHONIOENCODING=utf-8 .venv/Scripts/python eval/ar12/act_eval.py compare --baseline eval/ar12/results/live_d611f9f_rag11_cascade41mini.json \
  --colors eval/ar12/colors_baseline_d611f9f.yaml --new eval/ar12/results/live_<sha>_rag11.json
```

**Cấu hình chạy = profile** (`catalog/eval_profiles.yaml`, `--profile NAME`; live mặc định `baseline`, echo mặc định không profile). Profile ghi cờ vào env trước khi đọc → thắng `.env`, truyền sang `--workers`; cờ vẫn lệch → dừng. Report ghi `"profile"`. Bài học 2026-12-15: smoke @4e501b3 chạy RAG tắt từ `.env` → N82/N54 "rớt" giả; cùng cờ thì messages gửi LLM giống từng byte với @de0e49a. Ablation = profile khác (`rag_off`, `mini_only`), chỉ so màu giữa 2 run cùng profile. Report có `few_shot_missed` = số prompt Planner mất few-shot vì embedding > 1.5s (nhiễu, không phải regression).

**Dấu vân tay cấu hình (`fingerprint`)**: mỗi report có `report["fingerprint"]` (`eval/fingerprint.py`): mọi cờ trong `catalog/flags.yaml` kèm nguồn (`env` / `.env` / `default`; cờ `secret` ghi `***`), sha256 rút gọn của `prompts/*.md`, `catalog/*.yaml`, ngân hàng few-shot `planner_examples.yaml` và file dataset, model Planner / cascade / embedding / gate + host provider (không key), git sha + `dirty` (bỏ qua `eval/**/results/`). `compare` in mục **⚙️ config diff** ngay trên dòng VERDICT (cờ nào khác, nguồn ở đâu, file nào đổi hash, model nào đổi); giống hết → `⚙️ config: identical (except git sha)`. Baseline cũ chưa có fingerprint → chỉ so khối `rag` + `cascade_model` và nói rõ. Không bao giờ làm `compare` fail, chỉ làm nó "ồn".

> **2026-12-25: N83 ("trừ đi 20 triệu") đổi nhãn từ chối → ready** (Khuê duyệt, app đã làm được phép tính này). Các báo cáo live cũ chấm N83 theo
> nhãn cũ; câu gửi LLM cũng đã khác (bỏ phần số tiền) nên replay smoke26 sẽ thiếu N83 tới khi ghi lại bằng `--llm-cache readwrite`.

Thêm `--quiet` để chỉ in câu không PASS + 1 dòng tổng (chi tiết vẫn ở `--output`). Thêm `--only N02,N03` để chạy vài câu; smoke: `--only $(cat eval/ar12/smoke26.txt)`.
Cascade **bật trong `baseline`** (mini hỏi lại → hỏi lại gpt-4.1-mini). Tắt (mini-only): `--profile mini_only`; đổi model: thêm profile mới trong `catalog/eval_profiles.yaml`.

**Chạy song song** `--workers N`: chia câu round-robin cho N process con (mỗi process tuần tự, trần `--max-usd / N`), gộp lại theo thứ tự bộ. Live nên dùng 4; đo độ trễ chuẩn → `--workers 1` (N > 1 có tranh chấp). Echo không nhanh hơn (mỗi process import app ~5s).
**Trần chi phí** (live): `--max-usd 1.0` mặc định; chạm trần (hoặc model chưa có giá) → dừng trước câu kế, vẫn lưu phần đã chạy, `summary.stopped_early` ghi lý do. `--max-usd 0` = tắt.
**Độ trễ**: mỗi lượt ghi `latency_s` (cả đường API: guard, Planner, cascade, verifier); `summary.latency_s` = p50 / p95 / max; `compare` in ⏱ cạnh $.

**Chi phí**: mỗi lượt ghi token in / cached / out theo model + $ (bảng `PRICES` trong `act_eval.py`), tổng ở `summary.cost`.
Không tính embedding (~20 token/câu). Mini-only: ~$0.0005/câu-lượt.
