# 🔐 Quyền của agent: LLM được làm gì, chạm vào đâu

> Go-live › quyền hạn agent. `tests/test_agent_permissions.py` giữ file này khớp code: thêm lời gọi LLM mới
> mà không ghi vào bảng 1 → test fail.

**Nguyên tắc:** "LLM trích, code phán". LLM chỉ đọc câu hỏi / bảng kết quả và trả JSON hoặc chữ. LLM **không có tool**,
**không viết SQL** (SQL lấy từ template duyệt sẵn), **không ghi** gì cả. Mọi thao tác ghi là code của app, sau khi
người dùng bấm duyệt (Gate 1 plan, Gate 2 báo cáo).

## 1. Lời gọi LLM (đều đi qua `get_llm` + `llm_budget.consume()` + cầu dao `LLM_KILL_SWITCH`)

| Module | Việc của LLM | Đầu vào | Đầu ra | Tool | Ghi? |
|---|---|---|---|---|---|
| `src/agents/planner.py` | Planner: trích slot (intent, kênh, kỳ, chỉ số); cascade + refusal verifier | câu hỏi (đã chuẩn hoá) + ví dụ few-shot | JSON theo schema, code kiểm (`planner_validation`) | ❌ | ❌ |
| `src/agents/planner_guards/junk_input.py` | Gate câu nhảm | câu hỏi bọc `<message>` | đúng 1 chữ `junk` / `data_request`, sai format → cho qua | ❌ | ❌ |
| `src/services/business_insights.py` | Nhận xét trên bảng kết quả | bảng số đã chạy xong | JSON, tắt được (`BUSINESS_INSIGHTS_ENABLED`) | ❌ | ❌ |
| `src/services/chart_selection.py` | Chọn kiểu biểu đồ | tên cột + vài dòng | 1 lựa chọn trong danh sách, sai → luật mặc định | ❌ | ❌ |
| `src/services/report_regeneration.py` | Phân loại feedback Gate 2: ready / requires_replan / needs_clarification | feedback + evidence đã gắn | JSON quyết định; bản nháp dựng lại từ evidence có sẵn, kiểm `validate_report_grounding` | ❌ | ❌ |
| `src/agents/rag_sql.py` | Tầng 5 (cờ `rag_sql`, **tắt**): chỉnh 1 SQL mẫu đã kiểm thành nháp `SELECT` | câu hỏi + SQL mẫu gần nhất (`golden/sql`) | 1 câu SQL → SQL Guard → hàng đợi Analyst, **không chạy** | ❌ | ❌ |
| `src/agents/nodes/reason_node.py` | (khung ReAct của template, **không** nằm trong luồng ticket) | — | quyết định tool | `search_knowledge`, `calculate`, `send_email` (HITL) | ❌ |
| `src/agents/nodes/finalize_node.py` | (khung ReAct của template) | — | câu trả lời cuối | ❌ | ❌ |
| `src/agents/nodes/synthesize_node.py` | (pipeline RAG của template) | — | câu trả lời | ❌ | ❌ |

Embedding (`src/agents/example_retriever.py`, cờ `rag_examples`): chỉ biến câu hỏi thành vector, cũng chịu cầu dao.

## 2. Dữ liệu

| Nguồn | Ai đọc / ghi | Bảo vệ |
|---|---|---|
| DB marketing, DB sales | App đọc bằng user **reader** | session `default_transaction_read_only=on` + `statement_timeout` (`db_connectors._engine_for`); connector chỉ nhận đúng 1 câu `SELECT` (`_select_statement`); ACL reader dò bằng `tests/test_security_db_permissions.py` |
| SQL chạy | Chỉ template trong `catalog/template_manifest.yaml` + `golden/sql/*.sql` | mọi file là 1 câu SELECT (test); tham số bind, không nối chuỗi |
| RAG-SQL (tầng 5) | **Tắt** (`PLANNER_RAG_SQL`) | nháp qua `rag_sql_guard.check_rag_sql` (sqlglot: 1 SELECT, không DML/INTO/FOR UPDATE/UNION, bảng + cột đúng domain đọc từ `db/<domain>/init/00_schema.sql`, whitelist hàm, `LIMIT` ≤ 1000; bộ `eval/rag_sql_guard/` chặn 25/25, chặn nhầm 0/10) rồi vào hàng đợi, **không chạy**; còn thiếu UI Analyst duyệt → chưa bật ở production |
| DB ticket (Postgres) | Code app ghi ticket / plan / báo cáo / bộ đếm lượt LLM | LLM không có đường ghi; trạng thái đổi qua `TicketService` sau khi người dùng duyệt |

## 3. Người dùng

| Mục | Hiện tại | Trước pilot thật |
|---|---|---|
| Xác thực | ⚠️ mock: header `X-Role` / `X-User` khớp `MOCK_USERS` (`routes.py`) | JWT / OAuth (IDEAS) |
| Phân quyền | Manager tạo ticket; Analyst duyệt plan (Gate 1) và báo cáo (Gate 2); domain bị cấm → 403 | giữ, gắn với tài khoản thật |
| Tắt khẩn cấp | `LLM_KILL_SWITCH=1` → 503, 0 lời gọi LLM (`RUNBOOK.md`) | thêm lệnh Railway CLI vào runbook |
