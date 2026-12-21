# Prompts

Prompt nằm ở file `.md` tách khỏi code: diff rõ, đọc / review không cần mở Python.
Đọc qua `src.agents.prompts.load_prompt(name)` (cache `@lru_cache`).

| File | Ai dùng |
|---|---|
| `planner.md` | Planner chính (`src/agents/planner.py`) |
| `junk_gate.md` | Junk gate (`src/agents/planner_guards/junk_input.py`) |
| `metric_verifier.md` | Kiểm chỉ số (`src/agents/planner.py`) |
| `refusal_verifier.md` | Kiểm từ chối (`src/agents/planner.py`) |
| `plan_revision.md` | Sửa plan theo feedback (`src/agents/plan_revision.py`) |
| `rag_sql.md` | Nháp SQL RAG, cờ `rag_sql` (`src/agents/rag_sql.py`) |
| `chart_selection.md` | Chọn biểu đồ (`src/services/chart_selection.py`) |
| `verified_claim_synthesis.md` (+ `_examples.json`) | Business insights (`src/services/business_insights.py`) |
| `report_regeneration.md` | Viết lại báo cáo (`src/services/report_regeneration.py`) |
