# 💡 Ideas

Sổ ý tưởng chung của Khuê và Claude: đọc lại trước mỗi lần brainstorm. Skill `/ideas` để thêm/cập nhật.

**Trạng thái:** `- [ ]` chưa làm · `- [ ] 🔄` đang làm · `- [x] ✅` làm xong, thành công · `- [x] ❌` làm xong, thất bại · `- ~~…~~ 🚫` bỏ giữa chừng (ghi lý do)
**Tag:** `cost` tiết kiệm API · `quality` chất lượng agent · `feature` tính năng · `devops` CI/deploy · `portfolio` khoe/CV

## 🧠 Chưa làm / đang làm

- [ ] `cost` **Cache câu trả lời LLM** (SQLite, key = model + prompt + temperature): chạy lại eval chỉ trả tiền cho prompt đã đổi. _(2026-12-13)_
- [ ] `cost` **Record/replay** (kiểu `vcrpy`): chạy live 1 lần, CI/refactor phát lại bản ghi, $0. _(2026-12-13)_
- [ ] `cost` **Fake LLM theo schema**: trả JSON plan hợp lệ để test luồng API/UI/builder không cần model. _(2026-12-13)_
- [ ] 🔄 `cost` **Eval chia tầng**: smoke `eval/ar12/smoke26.txt` (10 fail + 13 🟢 hỏi lại + 3 đối chứng, đủ 5 nhóm) chạy **gpt-4o-mini**, ~$0.03/lần (2 lượt); full 107 chỉ khi chốt. Model free chỉ để test luồng. _(2026-12-13)_
- [ ] 🔄 `cost` **Cascade leo thang theo độ khó** (FrugalGPT): `PLANNER_CASCADE_MODEL`, mini hỏi lại / output hỏng / 5xx → hỏi lại model mạnh. Smoke 26 (0 🟢 rớt): mini-only 16 PASS $0.0005/câu-lượt · →gpt-4.1-mini **21** $0.00128 (×2.6) · →gpt-4o 22 $0.0075 (×15). Chọn 4.1-mini; còn chốt full 107 + guard N83 (4.1-mini ra plan 1/2 lượt). Report `eval/ar12/CASCADE_smoke26.md`. _(2026-12-13)_
- [ ] `cost` **OpenAI Batch API** cho full eval (~50% giá, chờ lâu, chạy qua đêm). _(2026-12-13)_
- [ ] `cost` **Prompt caching**: đặt phần cố định (schema, few-shot) lên đầu prompt. _(2026-12-13)_
- [ ] `cost` **Trần chi phí mỗi lần chạy eval**: dùng telemetry cost của #163, vượt thì dừng. _(2026-12-13)_
- [ ] `cost` **Ollama local** để test luồng (không đo chất lượng; Surface không GPU → model ~3B). _(2026-12-13)_
- [ ] `quality` **Sửa 10 case AR12 còn fail** (baseline live @b30ac77: 97/107): 🟡 N03, N09, N10, N27, N82 · 🔴 N02, N55, N72, N83, N86. N23 đã tự lên 🟢. _(2026-12-13)_
- [ ] `quality` **Bộ held-out mới, sạch** (AR12 đã dùng để tune, không còn khách quan). _(2026-12-13)_
- [ ] `feature` **Chat nhiều lượt có nhớ ngữ cảnh.** _(2026-12-13)_
- [ ] `feature` **Thêm domain dữ liệu thứ 3.** _(2026-12-13)_
- [ ] `devops` **Echo AR12 trong CI**: $0, bắt bug code làm hỏng câu đúng (🟡) ở mọi push. Hiện 107/107. _(2026-12-13)_
- [ ] `devops` **Gỡ phần riêng của trường** (hook log, `.ai-log`, `log_*.py`, `submit_log.py`) khi đã chắc không cần. _(2026-12-13)_
- [ ] `portfolio` **Brand + README kể chuyện** (tên riêng, demo live, số eval, cách đo). Hỏi BTC về IP + báo team trước khi public. _(2026-12-13)_
- [ ] `portfolio` **Bài viết** "NL → SQL trên Data Mesh: 53.8% → 96.2%" + LLMOps tiết kiệm chi phí. _(2026-12-13)_

## ✅❌ Đã làm

- [x] ✅ `cost` **Đếm token + $ trong `act_eval.py`**: mỗi lượt ghi token in/cached/out theo model + $ (bảng `PRICES`), tổng ở `summary.cost`, `compare` in $ và so được tập con. Trước: không đo; sau: mini-only **$0.0005/câu-lượt** (~80% input cached). pytest 2615 → 2623 pass. _(2026-12-13)_
- [x] ✅ `cost` **`LLM_BASE_URL`** (đặt tên khác `OPENAI_BASE_URL` để SDK không tự áp cho embeddings): chat model gọi được Groq/Gemini/OpenRouter/Ollama chỉ bằng `.env`. Trống = OpenAI như cũ. pytest 2610 → 2615 pass (+5 test), ruff sạch. Chưa đo chất lượng trên provider free. _(2026-12-13)_
- [x] ✅ `devops` **CI trên GitHub-hosted runner**: `runs-on: self-hosted` → `ubuntu-latest`. Trước: job treo `queued` mãi; sau: xanh trong 1m42s, ruff sạch, pytest 2610 pass / 18 skip (= baseline local), test web pass. _(2026-12-13)_

## 🚫 Đã bỏ

_(chưa có)_
