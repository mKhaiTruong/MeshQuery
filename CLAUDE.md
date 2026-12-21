# 🧭 MeshQuery — đọc trước (bản solo của Khuê, từ 2026-12-13)

> Phần dưới mục này là CLAUDE.md gốc của template/khoá học P-168: vẫn đúng về kỹ thuật, nhưng các luật team (emp/root, reviewer, log nộp trường) **không còn áp dụng**.

- **Bối cảnh**: P-168 (VinUni AI20K, DATA-08) đã demo xong, team giải tán. Khuê làm tiếp một mình: vừa làm sản phẩm thật, vừa làm portfolio AI Engineer (khoe được cả data, backend, devops).
- **Remote**: `origin` = `mKhaiTruong/MeshQuery` (**PUBLIC** từ 2026-12-16, dự án cá nhân; đừng commit secret / đồ riêng tư) (push vào đây, nhánh chính `develop`) · `school` = repo trường, **không bao giờ push**.
- **Ý tưởng**: `IDEAS.md` + skill `/ideas`. Đọc trước khi brainstorm; ý tưởng được giữ → ghi ngay; xong experiment → cập nhật ✅/❌ kèm số.
- **POC**: skill `/poc` (thẻ POC + bảng đối chiếu + GO/NO-GO, lưu `poc/<ngày>-<slug>/`); bước 0 tự đánh giá có cần POC không.
- **Experiment**: chốt baseline + metric trước khi code, báo bảng so sánh. Eval theo màu Green/Yellow/Red (memory bên dưới).
- **Provider (từ 2026-12-15)**: thẻ VietinBank bị OpenAI từ chối → gọi `openai/*` qua **OpenRouter** (`LLM_BASE_URL` + `OPENROUTER_API_KEY`, ép provider OpenAI, không fallback). Smoke26 @02e7c08: 0 🟢 rớt thật so @0bd88a1 (N27 lỗi cũ, N09 nhiễu 5/6), $ cùng 26 câu ×1.28 (4.1-mini cache hit thấp hơn). Quay về OpenAI: để trống `LLM_BASE_URL`, bỏ tiền tố `openai/`.
- **Chi phí API là giới hạn chính**: test bằng mock (unset `OPENAI_API_KEY`, `PLANNER_LLM`); không gọi API trả phí nếu Khuê chưa đồng ý; chạy tiền thật chỉ để chốt số.
- **Baseline hiện tại**: `.venv` (uv, Python 3.11) → `ruff check src tests` sạch, `pytest -q -n 8` **3176 pass / 18 skip** (@89858fe, S16 ~48s; venv dựng lại 2026-12-21 bằng `uv venv .venv --python 3.11` + `uv pip install -r requirements.txt`; song song bằng pytest-xdist: Surface 122s → ~42s, `-n 8` nhanh nhất, `-n auto` = 16 chậm hơn chút; debug 1 test thì bỏ `-n`) (+ CI GitHub-hosted xanh).
- **Baseline live chính thức MỚI @de0e49a (2026-12-15 tối, OpenRouter, ép provider OpenAI cho MỌI lời gọi)**: AR12 **105/107** (N27 FAIL 2/2 = hỏi lại kênh, giống hồi gọi OpenAI trực tiếp @0bd88a1; N20 FLAKY 1/2 plan lệch; N09 N10 lên PASS), HO1 **105/106** (L10 FLAKY: CPM/CTR lượt hỏi lại thay vì từ chối). Code Planner không đổi so @96b8250 (chỉ đổi cách đọc cờ) → các câu rớt là nhiễu LLM / do ép provider. $ AR12 0.211 (0.00098/câu-lượt), HO1 0.294 (0.00139). p50 / p95 (`--workers 4`): AR12 4.4s / 8.6s, HO1 5.8s / 8.7s. Cache hit 4.1-mini: AR12 64% (cũ 60%), HO1 76% (cũ 74%). So màu từ nay với `results/live_de0e49a_openrouter_full.json` của mỗi bộ.
- **Baseline @96b8250** (ép provider chỉ cho Planner chính): AR12 105/107 (FLAKY N09 N10), HO1 106/106, $0.209 / $0.300.
- **Baseline cũ @0bd88a1 (2026-12-14, OpenAI trực tiếp)**: HO1 **104/106** (FLAKY K08 K14, 0 FAIL, $0.287), AR12 **106/107** (N27 FAIL 2/2, chạy lại 3 lượt = FLAKY 2/3 ready; code path không đổi → nhiễu LLM, $0.184). **Junk gate bật mặc định** (2026-12-14, `planner_guards/junk_input.py`, `PLANNER_JUNK_FILTER=0` để tắt; HO1 K14 nhãn mới `unsupported`). Kiến trúc 6 tầng đủ khung: (5) RAG-SQL cờ `PLANNER_RAG_SQL` (tắt), (6) `pipeline_monitor` + `GET /api/v1/monitor/pipeline`.
- **Eval AR12** (107 câu, màu 🟢🟡🔴): `eval/ar12/` + README. Echo (free) 107/107; **baseline live @d611f9f: 107/107 PASS** (cascade gpt-4o-mini → gpt-4.1-mini, mặc định bật; RAG 1/1, 2 lượt; $0.00081/câu-lượt), so màu với `colors_baseline_d611f9f.yaml`. AR12 đã bão hoà (là dev set) → đo generalization bằng bộ held-out mới. Thử ý tưởng: smoke `eval/ar12/smoke26.txt` trước.
- **Code map** (file src ≤ 800 dòng, `tests/test_file_size.py` chặn): `planner.py` = facade + `analyze_ticket`/cascade; luật trước LLM = `src/agents/planner_guards/` (1 luật 1 file; tầng 1 `INPUT_GUARDS` chỉ chặn vi phạm, còn lại `BUSINESS_RULES` có `kind` unsupported/ask; từ vựng ở `catalog/guard_lexicon.yaml`); `planner_validation.py` = `_validate_analysis`; `planner_channels/periods/metrics.py` = đọc kênh / kỳ / chỉ số. `ticket_service.py` = `TicketService` (+ `ticket_adapters/records/errors/insights.py`). Từ vựng dùng chung (1 nguồn, đừng chép regex): nhãn metric `planner_metrics.named_metrics`, từ so sánh `planner_patterns.COMPARE_WORDS` (+ `folded_regex` cho bản bỏ dấu), đơn vị tiền `capability_parameters.MONEY_UNITS`. Monkeypatch phải trỏ module đang GỌI hàm, không phải facade.
- **Công tắc**: mọi cờ ở `catalog/flags.yaml` (env ghi đè, đọc qua `src.flags.flag(name)`; cấm `getenv` cờ trực tiếp, `tests/test_flags.py` chặn). Thêm cờ → sửa YAML + `python -m src.flags` (sinh `RUNBOOK.md`). **Luật: default trong flags.yaml = cấu hình shipping = eval baseline** (RAG 2 tầng bật mặc định từ 2026-12-15, live eval không cần tiền tố `PLANNER_RAG_*=1`); `.env` chỉ để ghi đè local / khẩn cấp. Test pin RAG tắt trong `tests/conftest.py` để chạy offline. Cầu dao tổng `LLM_KILL_SWITCH=1` → 503 `llm_disabled`, 0 lời gọi LLM. Xem giá trị thật: `GET /api/v1/monitor/flags` (cờ `secret` hiện `***`). **Cảnh báo**: luật ở `catalog/alerts.yaml` (stage/outcome glob, ngưỡng / cửa sổ / cooldown) → Discord qua `ALERT_DISCORD_WEBHOOK` (rỗng = chỉ log + đếm stage `alert`). $ thật / ngày: `src/services/llm_cost.py` (bảng giá dùng chung eval + app) → cờ `llm_daily_usd_alert` → alert `llm_spend_*`. **RAG-SQL**: nháp LLM qua `src/agents/rag_sql_guard.py` (sqlglot; bộ bẫy `eval/rag_sql_guard/run.py`).
- **Ghi / phát lại LLM (2026-12-16)**: `act_eval.py run --mode live --llm-cache readwrite` (chỉ trả tiền prompt chưa ghi) / `--llm-cache replay` ($0, không cần key, prompt lạ → lỗi, `--strict` fail). Bản ghi `eval/.llm_cache/`, mỗi lượt lặp 1 slot riêng. Đổi code không đụng prompt → replay là đủ; đổi prompt / model → readwrite.
- **Trace từng node (2026-12-15)**: `src/services/tracing.py` (OpenTelemetry + OpenInference, cờ `TRACING_ENABLED` tắt = no-op). UI: `uvx --from arize-phoenix phoenix serve` → http://127.0.0.1:6006. Debug 1 câu: `python scripts/trace_question.py "<câu>" --replay '<json output LLM>'` ($0, kill switch bật) hoặc `--live`. Eval: `TRACING_ENABLED=1 python eval/ar12/act_eval.py run …`. Node mới → `@traced(...)` / `with node(...)`. Đổi sang Langfuse = đổi `TRACING_ENDPOINT`.
- **Auth (2026-12-16)**: JWT thật, `src/services/auth.py` + `catalog/users.yaml` (demo, mật khẩu `demo123`, cấm ở production). Shipping `AUTH_MODE=jwt` (chỉ Bearer từ `POST /api/v1/auth/login`); test pin `mock` trong `tests/conftest.py` (header X-Role / X-User); eval in-process dùng `auth.bearer_headers(user_id)`. Băm mật khẩu: `echo pw | python -m src.services.auth hash`. Web: `NEXT_PUBLIC_USE_MOCK=0` → login gọi backend, token sessionStorage theo tab.
- **Hook log của trường**: ĐÃ GỠ 2026-12-16 (trước khi public). `.ai-log/session.jsonl` local cũ vẫn gitignore.
- **Memory** của repo: `.claude/memory/` (ổ D, không ghi vào `~/.claude`). Lịch sử dài của P-168: `D:\projects\FinalProject\MANAGER_LOG.md`.
- Làm xong feature → commit + push `origin` + chạy `bash D:/projects/claude-backup/backup.sh`.

@.claude/memory/meshquery-handoff.md
@.claude/memory/meshquery-solo-continuation.md
@.claude/memory/p168-eval-act-as-expected.md
@.claude/memory/visual-design-taste.md
@.claude/memory/low-risk-first-cheap-smoke.md

---

# CLAUDE.md — Project context cho Claude Code (C4/C5)

> Inspire team 001 (PROJECT_CONTEXT Quick Rehydrate) + team 008 (CLAUDE.md structure).

## Quick Rehydrate (≤ 60s)

Đọc nhanh khi mất context:
- **Đây là**: AI20K Agent Template — starter code cho học viên VinUni build AI Agent.
- **Stack**: Python 3.12, FastAPI, LangGraph 1.x, LangChain 1.x, Pydantic v2.
- **Mock-first**: agent chạy được KHÔNG cần OPENAI_API_KEY (xem `src/services/llm.py`).
- **Chạy server**: `uvicorn src.main:app --reload` → http://localhost:8000/docs
- **Chạy test**: `pytest tests/ -v`
- **Chạy eval**: `python eval/run_eval.py`

## Current Invariants (để không drift)

- **Source of truth kỹ thuật**: code trong `src/`. File `.md` (kể cả file này) chỉ là
  tóm tắt — khi mâu thuẫn, CODE WINS (inspire team 011 source-of-truth rule).
- **Agent graph**: `src/agents/graph.py` — ReAct harness loop: guardrail → reason → act
  (tools, HITL interrupt cho risky tools) → assess → finalize (escape hatch max-iterations).
  Pattern pipeline thay thế: safety → retrieve → synthesize → validate (nodes/ còn lại,
  dùng khi cần RAG pipeline tuyến tính thay vì ReAct loop). Đừng thêm node mà không cập nhật state schema.
- **Prompts**: nằm ở `prompts/*.md` (external file, `{{placeholder}}`). KHÔNG nhúng
  prompt dài trong Python string.
- **Safety guardrail**: DANGER_KEYWORDS ở `nodes/safety_node.py`. Domain-specific →
  team phải cập nhật theo app của mình.
- **Logging hooks**: hook log của khoá học đã gỡ (MeshQuery là dự án cá nhân).

## Commands hay dùng

```bash
make test          # pytest
make lint          # ruff check
make run           # uvicorn
python eval/run_eval.py
```

Slash commands (Claude Code): `/feature`, `/eval` (xem `.claude/commands/`).

## Kiến trúc

```
src/agents/
  graph.py            # LangGraph orchestration (retry loop, safety gate)
  state.py            # AgentState TypedDict
  prompts.py          # loader + SHARED_RULES
  personas.py         # persona registry (frozen dataclass)
  nodes/              # reason, act, assess, human_review, finalize (ReAct loop)
  #                     # + safety, retrieve, synthesize, validate (pattern pipeline)
  tools/knowledge.py  # @tool: search_knowledge (RAG+citation), calculate (safe eval)
prompts/              # system_prompt.md, safeguards.md, citation_rules.md
eval/                 # golden_dataset + runner + LLM-judge + cost + thresholds
```

## Quyết định kỹ thuật (ADR ngắn)

- **Mock-first LLM**: để template chạy được ngay khi clone → giảm friction sinh viên.
- **External prompt files**: tách prompt khỏi code → mentor review được, diff rõ.
- **Defence-in-depth safety**: guardrail ở cả prompt (safeguards.md) LẪN code
  (safety_node) → chống jailbreak bỏ qua 1 lớp.
- **Retry loop trong graph**: dùng conditional edge thay vì try/except đệ quy.
