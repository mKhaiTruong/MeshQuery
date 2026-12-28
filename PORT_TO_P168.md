# Port MeshQuery → P-168 (đọc file này trước, Claude bên FinalProject)

> 2026-12-28: `D:\projects\FinalProject` đã xoá khỏi máy. Muốn port tiếp thì clone lại P-168 từ GitHub rồi thay đường dẫn bên dưới.

MeshQuery (`D:\projects\Dreams\MeshQuery`, nhánh `develop`) tách ra từ P-168 tại **`ea940ac`** (merge PR #165).
Clone P-168 trong `D:\projects\FinalProject\P-168` đang đứng đúng commit đó → 2 repo chung lịch sử git.

## 1. Nối repo (không copy tay)

```bash
cd D:/projects/FinalProject/P-168
git remote add meshquery D:/projects/Dreams/MeshQuery   # remote local, chỉ fetch
git fetch meshquery
git log --oneline ea940ac..meshquery/develop             # ~100 commit, đọc theo thứ tự
git diff ea940ac..meshquery/develop -- src tests eval prompts catalog
```

Port trên nhánh riêng: `git switch -c port/meshquery-2026-12-14`, rồi lấy theo thư mục
(`git checkout meshquery/develop -- src tests prompts catalog eval/...`) hoặc cherry-pick theo chủ đề bên dưới.
Theo quy trình P-168 (PR + review), không push thẳng.

## 2. Lấy gì / không lấy gì

| Lấy ✅ | Không lấy ❌ (đồ riêng bản solo) |
|---|---|
| `src/` (42 file), `tests/` (26), `prompts/` (3), `catalog/` (2) | `IDEAS.md`, `poc/`, `.claude/` (memory, skill `/ideas` `/poc`) |
| `eval/ar12/`, `eval/ho1/`, `eval/junk/`, `eval/stars.py`, `eval/HISTORY_BOOK.md`, `eval/planner_runtime.py`, `eval/cost_latency.py` | Phần "🧭 MeshQuery — bản solo" đầu `CLAUDE.md`, file này |
| `web/` (10 file: tách component, không đổi hành vi) , `ruff.toml`, `.env.example`, `.gitignore` | |
| `.github/` (CI `self-hosted` → `ubuntu-latest`): **hỏi team trước** | |

## 3. Đổi gì (theo chủ đề, commit tiêu biểu)

| Chủ đề | Commit | Ý chính |
|---|---|---|
| Cascade model | `30f3ae9` `0c89c32` | gpt-4o-mini trước, hỏi lại / lỗi → gpt-4.1-mini (`PLANNER_CASCADE_MODEL`) |
| Guard trước LLM | `8b33eef` `a6f8b02` `d611f9f` `f7c615f` `6517119` `f345cf8` `ae23435` | cộng/trừ tiền, dự báo, tiêu chí cảm tính, data khách hàng, 2 kỳ khác kênh, ngưỡng thiếu kỳ, tuần thiếu năm, kỳ ngoài vùng data |
| Tách file + registry guard | `e37d0f6` `78515a9` `7cd4fa8` `b75a3c4` | `planner.py` 3011 → ~700 dòng; `planner_guards/` 1 luật 1 file; từ vựng ở `catalog/guard_lexicon.yaml`; `tests/test_file_size.py` chặn > 800 dòng |
| Refusal verifier | `e123140` | mini từ chối → 4.1-mini kiểm "ngoài phạm vi" hay "thiếu thông tin" |
| LLM trích, code phán | `d58cfc4` `d4bd38c` `0ea1b8c` | LLM chỉ trích slot, code quyết READY (`PLANNER_CODE_DECIDES`, bật) |
| Từ vựng dùng chung | `92d436b` `4fe6777` `a55b0ce` | `named_metrics`, `COMPARE_WORDS` + `folded_regex`, `MONEY_UNITS` |
| "Ý bạn là" năm | `68c92e9` `9b58827` | tháng thiếu năm, data có 1 năm → đề xuất 1 click; typo ROAS |
| Tầng 5 + 6 (khung) | `0bd88a1` | text-to-SQL nháp (cờ tắt), `pipeline_monitor` + `GET /api/v1/monitor/pipeline` |
| **Junk gate** | `9a56831` `4bec95d` | câu nhảm → `unsupported`: lexicon → mật độ < 0.25 → gpt-4o-mini guard 2 đầu (bật, `PLANNER_JUNK_FILTER=0` tắt) |

## 4. Eval (đọc README trong từng thư mục)

| Bộ | File | Số mới nhất |
|---|---|---|
| AR12 (107 câu, dev set) | `eval/ar12/planner_unseen_v2.yaml`, runner `eval/ar12/act_eval.py` | live **106–107/107** |
| HO1 (106 câu held-out, câu thật của Khuê + ChatGPT) | `eval/ho1/ho1_v1.yaml`, `BASELINE_HO1.md` | live **104/106** @0bd88a1 (K14 đổi nhãn → `unsupported` 2026-12-14) |
| Câu nhảm (148 câu: 107 junk tier easy/medium/hard + 41 hợp lệ ngắn) | `eval/junk/junk_v1.yaml` | gate: 0 chặn nhầm / 252 hợp lệ, junk 0 `ready` / 214 lượt (POC vòng 4) |

Chạy free trước: `python eval/ar12/act_eval.py run --dataset <yaml> --mode echo --repeats 1 --output out.json --quiet`.
Live tốn tiền (~$0.2–0.3 / bộ / 2 lượt). Luật đọc kết quả: màu 🟢🟡🔴 (`eval/ar12/README.md`), câu 🟢 rớt = fail.

## 5. Kiểm sau khi port

`ruff check src tests` sạch · `pytest -q` (MeshQuery: 2887 pass / 18 skip) · echo AR12 107/107, HO1 106/106.
Lưu ý `tests/conftest.py` tắt junk gate trong test (gate đọc key thật từ `.env`).
