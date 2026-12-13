# 💡 Ideas

Sổ ý tưởng chung của Khuê và Claude: đọc lại trước mỗi lần brainstorm. Skill `/ideas` để thêm/cập nhật.

**Trạng thái:** `- [ ]` chưa làm · `- [ ] 🔄` đang làm · `- [x] ✅` làm xong, thành công · `- [x] ❌` làm xong, thất bại · `- ~~…~~ 🚫` bỏ giữa chừng (ghi lý do)
**Tag:** `cost` tiết kiệm API · `quality` chất lượng agent · `feature` tính năng · `devops` CI/deploy · `portfolio` khoe/CV

## 🧠 Chưa làm / đang làm

- [ ] `cost` **Cache câu trả lời LLM** (SQLite, key = model + prompt + temperature): chạy lại eval chỉ trả tiền cho prompt đã đổi. _(2026-12-13)_
- [ ] `cost` **Record/replay** (kiểu `vcrpy`): chạy live 1 lần, CI/refactor phát lại bản ghi, $0. _(2026-12-13)_
- [ ] `cost` **Fake LLM theo schema**: trả JSON plan hợp lệ để test luồng API/UI/builder không cần model. _(2026-12-13)_
- [ ] `cost` **Eval chia tầng**: smoke 20–30 câu AR12 đại diện (đủ 🟢🟡🔴, đủ 5 nhóm) chạy **gpt-4o-mini** (model sẽ ship, fix prompt không chuyển được giữa các model) khi thử ý tưởng; full 107 câu chỉ khi chốt. Model free chỉ để test luồng. _(2026-12-13)_
- [ ] `cost` **Đếm token + $ trong `act_eval.py`**: mỗi câu ghi token in/out + $, tổng ở summary. Cần trước cascade (metric $/câu). _(2026-12-13)_
- [ ] `cost` **Cascade leo thang theo độ khó** (FrugalGPT, RouteLLM): Planner chạy gpt-4o-mini trước, chỉ gọi model mạnh khi validator fail / 502 / không chắc. Metric: PASS AR12 + $/câu, so mini-only vs cascade. _(2026-12-13)_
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

- [x] ✅ `cost` **`LLM_BASE_URL`** (đặt tên khác `OPENAI_BASE_URL` để SDK không tự áp cho embeddings): chat model gọi được Groq/Gemini/OpenRouter/Ollama chỉ bằng `.env`. Trống = OpenAI như cũ. pytest 2610 → 2615 pass (+5 test), ruff sạch. Chưa đo chất lượng trên provider free. _(2026-12-13)_
- [x] ✅ `devops` **CI trên GitHub-hosted runner**: `runs-on: self-hosted` → `ubuntu-latest`. Trước: job treo `queued` mãi; sau: xanh trong 1m42s, ruff sạch, pytest 2610 pass / 18 skip (= baseline local), test web pass. _(2026-12-13)_

## 🚫 Đã bỏ

_(chưa có)_
