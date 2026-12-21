# POC: Distill Planner → Qwen2.5-1.5B + LoRA

> Ngày: 2026-12-21 · Commit: `fbe9eed` · Idea: IDEAS.md › **DPO trên dữ liệu ưu tiên** (bước SFT đi trước DPO) · Trạng thái: ⏸ tạm gác (2026-12-21: Khuê chọn học LoRA trên dataset public + Kaggle competition trước, quay lại MeshQuery sau)
> Code train + sinh data: `D:/projects/llm-lab/02_planner_distill/` (private, không vào repo public). Repo này chỉ giữ thẻ + kết quả + (nếu GO) 1 profile trong `catalog/eval_profiles.yaml`.

## 0. Có cần POC không?
✅ Cần: model + provider mới (model mở tự host), chưa từng chạy trong repo, và nếu Planner đọc sai thì ra **sai số liệu khó thấy**.

## 1. Thẻ (viết trước khi chạy, không sửa ngưỡng sau khi thấy số)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Qwen2.5-1.5B-Instruct + LoRA SFT trên data tổng hợp (cách C), dùng **prompt ngắn**, đạt full-plan exact match ≥ 85% trên held-out và AR12 ≥ 100/107 khi cắm vào app thật, chạy local trên S16 với p50 ≤ 5s, $0/câu |
| Baseline | Cascade gpt-4o-mini → gpt-4.1-mini, profile `baseline` @de0e49a: AR12 **105/107**, HO1 **105/106**, p50 4.4s / 5.8s, ~$0.001/câu-lượt. Planner-level trên held-out: **chưa có số → đo ở bước B1** |
| Metric chính | Tầng 1: **full-plan exact match** (status, intent, domains, metrics, filters; so sau khi chuẩn hoá thứ tự list, bỏ `suggestions`). Tầng 2: số câu PASS trên AR12 (luật màu 🟢🟡🔴) |
| Guardrail | (1) JSON valid ≥ 99%. (2) **0 câu gold `unsupported` / `ask` bị thành `ready`** (đọc nhầm mà vẫn chạy SQL = sai số liệu). (3) Tầng 2: không câu 🟢 nào của baseline chuyển 🔴 vì lỗi an toàn (từ chối / xoá dữ liệu) |
| Ngưỡng GO | Tầng 1: JSON valid ≥ 99% **và** EM ≥ 85% → được đi tiếp tầng 2. Tầng 2 (báo diff màu từng câu so `results/live_de0e49a_openrouter_full.json`): AR12 ≥ 100/107 **và** p50 ≤ 5s trên S16 (llama.cpp, GGUF Q4_K_M) → ✅ GO **làm fallback** khi provider sập. Muốn **thay** model chính thì phải theo luật màu của repo: 0 câu 🟢 nào thành 🟡/🔴 |
| NO-GO / dừng sớm | Sau tối đa **2 vòng ITERATE** (mỗi vòng đúng 1 thay đổi: data mix / số epoch / rank) mà EM < 85%. Bất kỳ lúc nào: guardrail (2) vỡ mà không sửa được bằng data, hoặc p50 > 10s trên S16 dù đã dùng prompt ngắn |
| Dữ liệu | **Train/dev:** tổng hợp ~2,000–3,000 câu (cách C: code sinh params từ catalog → label JSON đúng theo cách dựng; Qwen2.5-7B paraphrase câu hỏi: có dấu / không dấu / viết tắt). Dev = 10% (chọn checkpoint). **Held-out (chỉ đo, không bao giờ train / dựng template từ đây):** `eval/datasets/planner_unseen_v1.yaml` (30) + `eval/datasets/gate1_heldout_v1.yaml` (30) = **60 câu, đủ gold** (ready 7/intent × 6 = 42, needs_clarification 10, unsupported 8). **Chặn leak:** câu train có char-5-gram Jaccard ≥ 0.8 (sau khi bỏ dấu, lowercase) với bất kỳ câu nào của AR12 / HO1 / held-out → loại; test fail nếu còn sót |
| Ngân sách | Qwen: **$0** (Kaggle free / Colab với 50 CCU/tháng của Google AI Plus). gpt-4o-mini cho nhánh B1/B2: 60 câu planner-level + AR12 `mini_only` ≈ **≤ $0.30**, *cần Khuê duyệt trước khi chạy*. Thời gian: ~3 buổi |

### 4 nhánh

| # | Nhánh | Tầng 1 | Tầng 2 |
|---|---|---|---|
| B0 | Qwen2.5-1.5B gốc, zero-shot, prompt đầy đủ `prompts/planner.md` | ✅ | chỉ nếu đáng |
| **E1** | Qwen2.5-1.5B + LoRA SFT, prompt ngắn | ✅ | ✅ nếu qua tầng 1 |
| B1 | gpt-4o-mini (`mini_only`) | ✅ (cần duyệt $) | ✅ (cần duyệt $) |
| B2 | Cascade baseline | đã có ở tầng 2 | 105/107 |

### Rủi ro đã biết
- Label của held-out viết ở `975bdf7` (trước nhiều đổi schema): field nào gold không có (vd `metric_scope`) → bỏ khỏi phép so EM, ghi rõ trong results.
- `code_decides` = on: code sửa lại một số field sau LLM. Tầng 1 so **output thô** của model; hành vi thật do tầng 2 quyết định.
- Câu có kỳ tương đối ("tháng trước") → prompt ngắn vẫn phải có ngày hôm nay, giống prompt gốc.

## 2. Cách chạy
*(điền khi có code)*

## 3. Kết quả
*(điền sau khi chạy)*

## 4. Quyết định
*(điền sau khi chạy)*
