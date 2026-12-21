# Kiến trúc

Manager hỏi số liệu bằng tiếng Việt → app hiểu câu hỏi thành plan → Analyst duyệt plan → app chạy SQL
template trên DB chỉ đọc → Analyst duyệt báo cáo → Manager nhận báo cáo. LLM không viết SQL chạy thật.

Sơ đồ từng node (LLM / RAG / guard / người duyệt): [docs/PIPELINE.md](docs/PIPELINE.md), sinh từ
`catalog/pipeline.yaml`, test chặn lệch code.

```mermaid
flowchart LR
  web["Next.js (web/)<br/>BFF proxy"] --> api["FastAPI<br/>src/api/routes.py"]
  api --> svc["TicketService<br/>src/services/ticket_service.py"]
  svc --> planner["Planner<br/>guard → LLM trích slot → code phán"]
  svc --> exec["Executor<br/>SQL template, read-only"]
  exec --> mkt[("Postgres marketing")]
  exec --> sales[("Postgres sales")]
  svc --> report["Report builder<br/>đối soát + grounding"]
  svc --> store[("Ticket store<br/>RAM / Postgres")]
```

| Phần | Ở đâu |
|---|---|
| Ticket flow + 2 gate duyệt | `src/services/ticket_service.py`, hợp đồng API `docs/api_contract.md` |
| Hiểu câu hỏi | `src/agents/planner*.py`, guard trước LLM `src/agents/planner_guards/` |
| Chạy truy vấn | `src/services/executor.py`, `src/services/db_connectors.py` (mỗi domain 1 tài khoản reader) |
| Báo cáo | `src/services/report_*.py`, `reconciliation.py`, `business_insights.py` |
| Công tắc | `catalog/flags.yaml` → `src.flags.flag()`, runbook `RUNBOOK.md` |
| Vận hành | monitor `src/services/pipeline_monitor.py`, alert `catalog/alerts.yaml`, $ / ngày `llm_cost.py`, trace `tracing.py` |
| Auth | JWT, `src/services/auth.py` |
| Eval | `eval/README.md` |
