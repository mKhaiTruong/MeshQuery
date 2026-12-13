# 💡 Ideas

Sổ ý tưởng chung của Khuê và Claude: đọc lại trước mỗi lần brainstorm. Skill `/ideas` để thêm/cập nhật.

**Trạng thái:** `- [ ]` chưa làm · `- [ ] 🔄` đang làm · `- [x] ✅` làm xong, thành công · `- [x] ❌` làm xong, thất bại · `- ~~…~~ 🚫` bỏ giữa chừng (ghi lý do)
**Tag:** `cost` tiết kiệm API · `quality` chất lượng agent · `feature` tính năng · `devops` CI/deploy · `portfolio` khoe/CV

## 🧠 Chưa làm / đang làm

- [ ] `devops` **Tách 3 file "viên gạch" backend** (`planner.py` 3011 dòng, `ticket_service.py` 1277, `plan_revision.py` 1163): guard trước LLM thành registry (mỗi guard 1 file + 1 file test), lexicon regex chuyển ra YAML, `planner.py` giữ làm facade re-export (không vỡ import). Baseline: pytest 2668 pass + echo AR12 107/107 phải giữ nguyên; metric: file src dài nhất ≤ 800 dòng, có test chặn file phình lại. Làm trước bộ held-out mới. _(2026-12-13)_
- [ ] `devops` **Tách UI nặng** (`ManagerTicketsScreen.tsx` 1128, `mock/engine.ts` 1007, `ReportApprovalScreen.tsx` 947, `Dashboard.tsx` 880): hook + component con, fixture mock ra JSON. Sau khi xong backend. _(2026-12-13)_
- [ ] `cost` **Cache câu trả lời LLM** (SQLite, key = model + prompt + temperature): chạy lại eval chỉ trả tiền cho prompt đã đổi. _(2026-12-13)_
- [ ] `cost` **Record/replay** (kiểu `vcrpy`): chạy live 1 lần, CI/refactor phát lại bản ghi, $0. _(2026-12-13)_
- [ ] `cost` **Fake LLM theo schema**: trả JSON plan hợp lệ để test luồng API/UI/builder không cần model. _(2026-12-13)_
- [ ] `cost` **Tín hiệu leo thang tốt hơn "hỏi lại"** cho cascade: verifier bất đồng, logprob thấp, self-consistency 2 mẫu lệch nhau. Chỉ đáng làm khi khoảng giá rẻ/mạnh lớn. _(2026-12-13)_
- [ ] `cost` **OpenAI Batch API** cho full eval (~50% giá, chờ lâu, chạy qua đêm). _(2026-12-13)_
- [ ] `cost` **Trần chi phí mỗi lần chạy eval**: dùng telemetry cost của #163, vượt thì dừng. _(2026-12-13)_
- [ ] `cost` **Ollama local** để test luồng (không đo chất lượng; Surface không GPU → model ~3B). _(2026-12-13)_
- [ ] `quality` **Bộ held-out mới, sạch + metric generalization gap** (PASS AR12 − PASS held-out): AR12 đã dùng để tune → là dev set. Held-out chỉ chạy ở mốc, không tune theo; dùng rồi thì thành dev, viết bộ mới. Xem memory `eval-overfit-policy`. _(2026-12-13)_
- [ ] `feature` **Chat nhiều lượt có nhớ ngữ cảnh.** _(2026-12-13)_
- [ ] `feature` **Thêm domain dữ liệu thứ 3.** _(2026-12-13)_
- [ ] `devops` **Echo AR12 trong CI**: $0, bắt bug code làm hỏng câu đúng (🟡) ở mọi push. Hiện 107/107. _(2026-12-13)_
- [ ] `devops` **Gỡ phần riêng của trường** (hook log, `.ai-log`, `log_*.py`, `submit_log.py`) khi đã chắc không cần. _(2026-12-13)_
- [ ] `portfolio` **Brand + README kể chuyện** (tên riêng, demo live, số eval, cách đo). Hỏi BTC về IP + báo team trước khi public. _(2026-12-13)_
- [ ] `portfolio` **Bài viết** "NL → SQL trên Data Mesh: 53.8% → 96.2%" + LLMOps tiết kiệm chi phí. _(2026-12-13)_

## ✅❌ Đã làm

- [x] ✅ `quality` **Sửa 3 case AR12 còn fail** (N55, N72, N82): guard dự báo, `tru <kênh>` → `không tính <kênh>` cho LLM, guard tiêu chí cảm tính ("đáng chú ý / nổi bật / bất thường" không kèm chỉ số → hỏi chỉ số, trước LLM). Live full 107 × 2 lượt: **104 → 107 PASS**, 0 câu 🟢 rớt, $0.00079 → $0.00081/câu-lượt. pytest 2636 → 2668 pass. AR12 bão hoà → làm bộ held-out mới. `results/live_d611f9f_rag11_cascade41mini.json`. _(2026-12-13)_
- [x] ✅ `cost` **Eval chia tầng**: smoke `eval/ar12/smoke26.txt` (10 fail + 13 🟢 hỏi lại + 3 đối chứng, đủ 5 nhóm), ~$0.03/lần mini-only; dùng chọn model cascade ($0.07 + $0.39 thay vì 2 lần full). Full 107 chỉ khi chốt. _(2026-12-13)_
- [x] ✅ `cost` **Cascade leo thang theo độ khó** (FrugalGPT): gpt-4o-mini trước; hỏi lại / output hỏng / 5xx → hỏi lại **gpt-4.1-mini**. Full 107 (+ guard phép trừ): **97 → 104 PASS, 0 🟢 rớt**, 7 câu lên 🟢; $0.0005 → $0.00079/câu-lượt, 36% lượt leo thang. Tầng 3 (4o) không đáng (smoke: chỉ +N86, ×15 giá). Đã bật mặc định. `eval/ar12/CASCADE_smoke26.md`. _(2026-12-13)_
- [x] ✅ `quality` **Guard code cho phép cộng/trừ số tiền** ("trừ đi 20 triệu", "trừ 10tr của Facebook"): regex trên bản bỏ dấu, cần số + đơn vị tiền/% nên "trừ Email" / "tru kenh gg" không bị bắt; chạy trước LLM ($0). N83, N86 🔴→🟢 (deterministic), echo 107/107, quét 294 câu eval/tests: 0 bắn nhầm, pytest 2623 → 2635. _(2026-12-13)_
- [x] ❌ `quality` **gpt-4.1-mini làm model Planner chính** (`MODEL_CLASSIFY`): full 107, 2 lượt: 97 → **99** PASS, $0.0005 → $0.00097/câu-lượt, nhưng **3 câu 🟢 rớt** (N30 ready→hỏi lại; N73, N76 từ chối→hỏi lại). Lên 🟢: N02 N03 N10 N27 N55. Bài học: đổi model chính làm lệch các câu đã tune cho mini; muốn dùng model mạnh thì qua cascade. `results/live_b179b7b_rag11_41mini.json`. _(2026-12-13)_
- [x] ✅ `cost` **Đếm token + $ trong `act_eval.py`**: mỗi lượt ghi token in/cached/out theo model + $ (bảng `PRICES`), tổng ở `summary.cost`, `compare` in $ và so được tập con. Trước: không đo; sau: mini-only **$0.0005/câu-lượt** (~80% input cached). pytest 2615 → 2623 pass. _(2026-12-13)_
- [x] ✅ `cost` **`LLM_BASE_URL`** (đặt tên khác `OPENAI_BASE_URL` để SDK không tự áp cho embeddings): chat model gọi được Groq/Gemini/OpenRouter/Ollama chỉ bằng `.env`. Trống = OpenAI như cũ. pytest 2610 → 2615 pass (+5 test), ruff sạch. Chưa đo chất lượng trên provider free. _(2026-12-13)_
- [x] ✅ `devops` **CI trên GitHub-hosted runner**: `runs-on: self-hosted` → `ubuntu-latest`. Trước: job treo `queued` mãi; sau: xanh trong 1m42s, ruff sạch, pytest 2610 pass / 18 skip (= baseline local), test web pass. _(2026-12-13)_

## 🚫 Đã bỏ

- ~~`cost` **Prompt caching**: đặt phần cố định (schema, few-shot) lên đầu prompt~~ 🚫 OpenAI đã tự cache 80–95% input (đo bằng `act_eval.py`), gần như không còn gì để tiết kiệm. _(2026-12-13)_
