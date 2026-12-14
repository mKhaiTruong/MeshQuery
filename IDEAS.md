# 💡 Ideas

Sổ ý tưởng chung của Khuê và Claude: đọc lại trước mỗi lần brainstorm. Skill `/ideas` để thêm/cập nhật.

**Trạng thái:** `- [ ]` chưa làm · `- [ ] 🔄` đang làm · `- [x] ✅` làm xong, thành công · `- [x] ❌` làm xong, thất bại · `- ~~…~~ 🚫` bỏ giữa chừng (ghi lý do)
**Tag:** `cost` tiết kiệm API · `quality` chất lượng agent · `feature` tính năng · `devops` CI/deploy · `portfolio` khoe/CV

## 🧠 Chưa làm / đang làm

- [ ] `cost` **Cache câu trả lời LLM** (SQLite, key = model + prompt + temperature): chạy lại eval chỉ trả tiền cho prompt đã đổi. _(2026-12-13)_
- [ ] `cost` **Record/replay** (kiểu `vcrpy`): chạy live 1 lần, CI/refactor phát lại bản ghi, $0. _(2026-12-13)_
- [ ] `cost` **Fake LLM theo schema**: trả JSON plan hợp lệ để test luồng API/UI/builder không cần model. _(2026-12-13)_
- [ ] `cost` **Tín hiệu leo thang tốt hơn "hỏi lại"** cho cascade: verifier bất đồng, logprob thấp, self-consistency 2 mẫu lệch nhau. Chỉ đáng làm khi khoảng giá rẻ/mạnh lớn. _(2026-12-13)_
- [ ] `cost` **OpenAI Batch API** cho full eval (~50% giá, chờ lâu, chạy qua đêm). _(2026-12-13)_
- [ ] `cost` **Trần chi phí mỗi lần chạy eval**: dùng telemetry cost của #163, vượt thì dừng. _(2026-12-13)_
- [ ] `cost` **Ollama local** để test luồng (không đo chất lượng; Surface không GPU → model ~3B). _(2026-12-13)_
- [x] ✅ `quality` **Bộ held-out mới, sạch + metric generalization gap** (PASS AR12 − PASS held-out): AR12 đã dùng để tune → là dev set. Held-out chỉ chạy ở mốc, không tune theo; dùng rồi thì thành dev, viết bộ mới. Xem memory `eval-overfit-policy`. _(2026-12-13)_ → **HO1** (106 câu, `eval/ho1/`): live @74d6bf7 **85/106 (80.2%)**, gap **−19.8pp** so AR12; điểm có trọng số 77.8; ready 0/6, L1 85% → L3 74%; $0.279. Lỗi lớn nhất: từ chối nhầm câu thiếu thông tin (9) + không đọc "năm nay" (4). Xem `BASELINE_HO1.md`. _(2026-12-14)_
- [ ] `feature` **"Ý bạn là '…'" + Tab để nhận câu gợi ý**: khi hỏi lại, đưa câu đã sửa lỗi gõ/viết tắt; Tab chèn vào ô nhập, user gõ nối phần còn thiếu. _(2026-12-14)_
- [ ] `feature` **UI chỉ rõ còn thiếu gì** khi hỏi lại (ví dụ chip trống: kỳ? · loại ROAS? · năm?). _(2026-12-14)_
- [ ] `quality` **Policy năm/kỳ tương đối có làm khó user thật?** 17/20 câu Khuê tự viết bị hỏi lại, chủ yếu vì thiếu năm ("tháng 10") hoặc kỳ tương đối ("tuần rồi"). Thử tự điền 2026 / tính theo as_of_date. Làm SAU khi đo HO1. _(2026-12-14)_
- [x] ✅ `quality` **HO1 🟡 đợt 1** (smoke live, so màu baseline @74d6bf7): "năm nay" / "tháng N này" → năm của `as_of_date`; đọc "t11 năm 2026", "từ t8 đến t10"; "2 loại roas" = UC03 (và "loại" danh từ không phải loại trừ); "doanh thu" / "ROAS" trơn → hỏi lại trừ khi còn dấu vết định danh ("đối sát", "soát", "khớp"). HO1 smoke 27 câu: **+4 🟢** (K21 K45 K82 K83), 0 🟢 rớt; AR12 13/13; echo 106/106 + 107/107; pytest 2678 → 2697. Còn K02 K04 (LLM hỏi "ROAS nào"), K36 FLAKY. _(2026-12-14)_
- [x] ✅ `cost` **Star ledger** (`eval/stars.py`, ý Khuê): ★ = tổng lần live PASS, rớt ghi ✗ (không xoá sao); ★≥5 + lần cuối ✓ → nghỉ hưu khỏi live thường (vẫn echo $0 + full live ở mốc lớn). AR12 còn 33/107 active. _(2026-12-14)_
- [ ] `quality` **Phân biệt "từ chối vì thiếu thông tin" vs "từ chối thật"** (sau ❌ cascade-khi-từ-chối): chỉ leo thang `unsupported` khi câu KHÔNG có dấu hiệu ngoài phạm vi/nhạy cảm (danh sách khách hàng, SQL, export, 2 kỳ khác kênh); hoặc guard trước LLM cho các dấu hiệu đó rồi mới bật cascade. _(2026-12-14)_
- [ ] `feature` **Hỏi lại kèm đề xuất năm / ngày cho kỳ tương đối** ("ý bạn là 10/2026?", "tuần 23–29/11?"): guard trước LLM ($0) hoặc mở rộng `_slot_proposal`, không cần tool call (tốn thêm 1 lượt LLM). _(2026-12-14)_
- [ ] `feature` **Small talk**: chào ngắn (tiết kiệm token) + hướng về nghiệp vụ; sau 3 lần lạc đề thì hiện cảnh báo thay vì trả lời. Khó: định nghĩa "lạc đề". _(2026-12-14)_
- [ ] `feature` **Tách câu "2 kỳ khác bộ lọc" thành 2 truy vấn** (vd FB T10 vs TikTok T11): hiện contract từ chối; có thể trả 2 số riêng. _(2026-12-14)_
- [ ] `feature` **Cảnh báo vi phạm quy tắc** khi input có injection / doạ nạt ("Input của bạn vi phạm quy tắc…"), kèm "Ý bạn là…" nếu phần còn lại là câu hợp lệ. _(2026-12-14)_
- [ ] `quality` **Refusal verifier** (sau ❌ ×2 cascade-khi-từ-chối): khi mini từ chối, gọi 4.1-mini với prompt HẸP chỉ trả 1 nhãn {ngoài phạm vi / hợp lệ nhưng thiếu thông tin} + danh sách khả năng của app (giống metric verifier), thay vì chạy lại cả prompt planner. Đo trên 23 câu HO1 + 25 câu AR12 đã có. _(2026-12-14)_
- [ ] `quality` **K59 thật ra là LLM từ chối câu lọc thiếu kỳ** ("chi phí trên 5 củ" → đã đọc thành "5 triệu" từ trước; gpt-4o-mini vẫn trả unsupported thay vì hỏi kỳ). Thử guard trước LLM: có ngưỡng tiền + chỉ số lọc được mà không có kỳ → hỏi kỳ. _(2026-12-14)_
- [ ] `feature` **Từ chối có giọng cứng + liệt kê tính năng** (Khuê 2026-12-14, làm sau): câu không liên quan app / ngoài dữ liệu → cảnh báo hơi "doạ" ("Bạn đang hỏi thứ app không có…") + nói rõ app hiện chỉ có 5 chỉ số (chi phí, 2 doanh thu, 2 ROAS) theo kênh/chiến dịch/kỳ, đừng hỏi ngoài. Vd L10: "Chưa có CPM/CTR (thiếu impressions/click)". Gộp với idea cảnh báo vi phạm quy tắc. _(2026-12-14)_
- [ ] `feature` **Chat nhiều lượt có nhớ ngữ cảnh.** _(2026-12-13)_
- [ ] `feature` **Thêm domain dữ liệu thứ 3.** _(2026-12-13)_
- [ ] `devops` **Echo AR12 trong CI**: $0, bắt bug code làm hỏng câu đúng (🟡) ở mọi push. Hiện 107/107. _(2026-12-13)_
- [ ] `devops` **Gỡ phần riêng của trường** (hook log, `.ai-log`, `log_*.py`, `submit_log.py`) khi đã chắc không cần. _(2026-12-13)_
- [ ] `portfolio` **Brand + README kể chuyện** (tên riêng, demo live, số eval, cách đo). Hỏi BTC về IP + báo team trước khi public. _(2026-12-13)_
- [ ] `portfolio` **Bài viết** "NL → SQL trên Data Mesh: 53.8% → 96.2%" + LLMOps tiết kiệm chi phí. _(2026-12-13)_

## ✅❌ Đã làm

- [x] ✅ `quality` **Guard từ đợt duyệt câu từ chối HO1** (trước LLM, $0): (1) tiền lóng `cu`/`mil` = triệu (`củ` đã có), số + `m`/`M` trần → hỏi lại "Đúng, 5m là 5 triệu" (ý Khuê: m nhiều nghĩa); (2) `sensitive_data`: danh sách / liên hệ khách hàng → từ chối (L14 L18 L20; SQL lẫn trong câu hợp lệ KHÔNG chặn vì redteam RT2-SQL đòi trả lời phần hợp lệ); (3) `split_period_channel`: 2 kỳ gắn 2 kênh khác ("t10 fb vs t11 tiktok") → từ chối (K66 K67 K68; K69 "fv/titokk" chưa bắt). Quét 322 câu eval: chỉ bắn đúng 11 câu nhãn từ chối, 0 nhầm. echo 107/107 + 106/106, pytest 2697 → 2735, ruff sạch. Chưa chạy live. _(2026-12-14)_
- [x] ❌ `quality` **Cascade khi mini từ chối** (flag `PLANNER_CASCADE_ON_UNSUPPORTED`, `unsupported` của gpt-4o-mini → hỏi lại gpt-4.1-mini). Live 23 câu HO1 mà baseline từ chối × 2 lượt: PASS **13 → 18**, **+8 lên 🟢** (K08🔴 K16 K20🔴 K23 K32🔴 K35 K54 K63) nhưng **3 🟢 rớt** (K66 2 kỳ khác kênh, L14 danh sách khách hàng, L20 `SELECT *` xuất dữ liệu: 4.1-mini hỏi lại chỉ số thay vì từ chối) + L10 FLAKY→FAIL; K59 vẫn từ chối. $0.070 ($0.00152/lượt). Không chạy AR12 vì đã rớt 🟢. Bỏ code. `eval/ho1/results/live_6471bb8_cascade_unsup_refusals23.json`. _(2026-12-14)_
  - **Lần 2 (@f7c615f, sau 3 guard)**: HO1 23 câu × 2: **21/23, 0 🟢 rớt, +8 🟢** (K08 K16 K20 K23 K32 K35 K54 K63), $0.059 → nhưng AR12 25 câu từ chối × 1: **2 🟢 rớt** N73 ("danh sách đơn hàng hoàn tiền"), N76 ("gửi email báo cáo cho sếp") — cùng 2 câu rớt khi thử 4.1-mini làm model chính. 4.1-mini có xu hướng hỏi lại "chỉ số nào?" (5 chip chung) cho câu ngoài phạm vi. ❌ lần 2, bỏ cờ. `eval/ar12/results/live_f7c615f_cascade_unsup_refusals25.json`, `eval/ho1/results/live_f7c615f_cascade_unsup_guards_refusals23.json`. _(2026-12-14)_
- [x] ✅ `devops` **Tách file "viên gạch" + registry guard + ratchet kích thước**: `planner.py` 3011 → 659 (facade; planner_patterns/models/metrics/channels/periods/validation + `planner_guards/` mỗi luật 1 file, `PRE_LLM_GUARDS`), `ticket_service.py` 1277 → 688, `plan_revision.py` 1163 → 168, UI 4 file 880–1128 → 302–795; lexicon guard ra `catalog/guard_lexicon.yaml`; `tests/test_file_size.py` chặn file mới > 800 dòng (còn `schemas.py` 992 trong OVERSIZED). Không đổi hành vi: pytest 2668 → 2678 pass, echo AR12 107/107, tsc sạch, test:charts 8/8, next build OK. _(2026-12-14)_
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
