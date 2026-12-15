# Reliability — DATA-08 / P-168

Kiểm tra trên `develop@ad0e794` (sau #88, #101, #104; đã gồm #61, #94, #95, #100), ngày 06/12/2026. Bản trước: `9d5ecc4`, 27/11.
Phạm vi: luồng ticket UC03 và các intent INT-02 (Manager → Gate 1 → 2 domain → đối soát → Gate 2 → Manager).

Toàn bộ test: **1434 passed / 16 skipped**, đo trên clone sạch `c8629b7`, 06/12 (Python 3.12.7); máy local có thể lệch vài test skip do môi trường (27/11: 622 passed / 5 skipped).
Test bỏ qua vì máy đo không bật DB / thiếu thư viện eval: cần `TICKET_DB_URL` (Postgres ticket + bộ đếm LLM), Postgres nguồn
local, hoặc `eval.postgres_plan_validator`. CI `develop` xanh ở `ad0e794` (06/12).

Câu hỏi của report: khi có chuyện bất thường (bấm trùng, LLM lỗi, DB lỗi, restart, RAG chậm, dùng quá mức), app có giữ đúng
trạng thái và báo lỗi rõ cho người dùng không.

## 1. Cơ chế và bằng chứng

| Tình huống | Cơ chế đang có | Bằng chứng | Giới hạn |
|---|---|---|---|
| Hai Analyst cùng duyệt 1 ticket | Lock theo từng ticket: chỉ 1 thao tác chạy, query chạy đúng 1 lần, người sau nhận 409 | `tests/test_services/test_ticket_service.py::test_concurrent_approvals_run_queries_once`, `tests/test_services/test_session_store.py::test_decide_concurrent_double_approve_only_one_wins` | Lock nằm trong RAM của 1 process; chạy nhiều instance thì không còn đúng |
| Duyệt trên plan / báo cáo cũ (tab cũ, double-click) | Mỗi quyết định gửi kèm revision; lệch revision → 409, không gọi Planner / Reviser | `tests/test_services/test_ticket_service.py::test_stale_revision_is_conflict_at_both_gates`, `::test_gate1_revise_stale_revision_conflicts_before_planner`, `::test_gate2_revise_stale_report_revision_conflicts_before_reviser` | — |
| Thao tác sai thứ tự Gate | Máy trạng thái ticket từ chối → 409 | `tests/test_services/test_ticket_service.py::test_gate_order_conflicts` | — |
| OpenAI lỗi khi tạo ticket | 502 `planner_error` "thử lại", không lưu ticket dở | `tests/test_api/test_routes.py::test_flow_planner_llm_failure_returns_502_without_storing`, `tests/test_services/test_ticket_service.py::test_planner_failure_stores_nothing` | SDK không tự retry (`max_retries=0`, để mỗi lượt đều qua trần LLM); app chỉ retry 1 lần khi JSON sai, lỗi mạng / HTTP → 502 ngay |
| OpenAI lỗi khi revise | Giữ nguyên plan / draft đang có, người dùng thử lại được | `tests/test_services/test_ticket_service_revise.py::test_gate1_revise_planner_failure_keeps_current_plan`, `::test_gate2_revise_failures_keep_draft` | — |
| DB nguồn lỗi hoặc query chậm | `statement_timeout` 10s, transaction chỉ đọc; lỗi → ticket `failed`, chỉ còn cho reject, không ra số | `tests/test_api/gates/test_gates_chips.py::test_source_error_fails_ticket_over_http`, `tests/test_services/test_ticket_service.py::test_source_error_fails_ticket_then_only_reject_allowed` | Không tự chạy lại; Analyst phải revise / Manager gửi lại |
| Dữ liệu 2 nguồn lệch grain | Đối soát dừng, ticket `failed` với lỗi grain | `tests/test_services/test_ticket_service.py::test_grain_mismatch_fails_ticket_with_grain_error` | — |
| Lỗi giữa chừng một thao tác | Thao tác lỗi không ghi gì vào store (không có trạng thái dở) | `tests/test_services/test_ticket_service.py::test_failed_operations_never_save` | — |
| Restart / redeploy backend | Ticket lưu Postgres JSONB (DB `Tickets` trên Railway), lưu 1 lần mỗi thao tác (#42) | `tests/test_services/test_ticket_repository.py::test_postgres_save_get_list_and_survive_restart` (Postgres thật) · live 27/11: tạo ticket → redeploy → ticket còn, đúng trạng thái | Test cần `TICKET_DB_URL`; bị skip trên máy đo 06/12 |
| **Quá trần chi phí LLM — bộ đếm lưu Postgres (#61)** | `LLM_DAILY_CAP` 150 lượt / ngày (giờ VN) → 429 `rate_limited`, không gọi LLM. Bộ đếm lưu Postgres (`PostgresLLMUsageStore`), tăng nguyên tử từng lượt: restart không reset, nhiều instance dùng chung 1 bộ đếm | `tests/test_services/test_llm_budget.py::test_budget_blocks_at_cap_without_counting_more`, `test_ticket_repository.py::test_llm_usage_store_cap_zero_blocks_without_sql`, `::test_postgres_llm_budget_consumes_until_cap_then_blocks`, `::test_postgres_llm_budget_survives_restart`, `::test_postgres_llm_budget_new_day_starts_from_zero` · PR #61 merge `2e72a5f`, 30/11 | 3 test Postgres cần `TICKET_DB_URL` (skip trên máy đo 06/12). Embedding few-shot không đi qua trần. Không đặt `TICKET_DB_URL` thì quay về đếm trong RAM |
| **Làm rõ lặp vô hạn (#94)** | `MAX_CLARIFICATIONS = 3`; lượt thứ 4 → 409 "Đã làm rõ 3 lần, hãy tạo ticket mới…", **không gọi Planner / LLM** | `tests/test_services/test_ticket_service.py::test_fourth_clarification_conflicts_without_calling_planner` · PR #94 merge `f0ced6b`, 05/12 | Revise Gate 1 / Gate 2 chưa có trần lượt tương tự (xem [cost report](cost_performance_report.md) mục 4) |
| **RAG chậm hoặc lỗi — timeout + fallback 2 tầng** | Tầng 1 (tài liệu nghiệp vụ): timeout 0,5 s, lỗi / quá hạn → không chèn context. Tầng 2 (few-shot, embedding): timeout 1,5 s → prompt gốc, lượt tìm chạy nền để cache. Không tầng nào làm request lỗi | `tests/test_agents/test_agentic_rag/test_planner_context.py::test_fallback_preserves_baseline_messages_and_validation`, `tests/test_agents/planner/test_rag.py::test_rag_slow_embedder_times_out_to_base_prompt` · live: mục 3 | Ticket đầu sau mỗi deploy thường rơi về prompt gốc (embed kho few-shot ~4,9 s, đo 06/12 trên `ad0e794`) |
| **Câu hỏi gõ tổ hợp dấu (NFD) / có tên kênh (#100)** | `PlannerTicket` chuẩn hóa câu hỏi về NFC; câu NFD giải cùng kỳ như NFC; che tên kênh trước khi gửi verifier (sửa verifier từ chối nhầm, issue #98) | `tests/test_agents/planner/test_periods.py::test_planner_ticket_normalizes_question_to_nfc`, `tests/test_agents/planner/test_periods.py::test_nfd_question_resolves_same_period_as_nfc`, `test_mask_channels_removes_channel_names_and_prefix` (đã gỡ), `tests/test_api/test_routes.py::test_flow_vietnamese_question_stored_verbatim` · PR #100 merge `5b9431e`, 05/12; live từ 05/12 19:28 (`3e3e25d`) | AR11 đo trước #100; chưa đo lại đầy đủ |
| **Không có log sự kiện trên production (#95)** | `configure_logging` gắn handler stdout cho root logger → Railway giữ được log `ai20k.*` (tạo ticket, quyết định Gate, lỗi API). Log chỉ ghi mã / trạng thái, không ghi nội dung người dùng | `tests/test_api/gates/test_gates_chips.py::test_api_error_logs_status_and_code_only`, `tests/test_services/test_ticket_service.py::test_gate_decisions_log_event_without_user_content` · PR #95 merge `837f10b`, 05/12 · log thật: [`eval/pilot/backend_events.txt`](../eval/pilot/backend_events.txt) | Railway Hobby giữ log 7 ngày; chưa có cảnh báo tự động |
| **Route boilerplate `/chat`, `/chat/resume`, `/status` gọi được công khai** | Trước đây: qua BFF ai cũng gọi được, không role, không qua `LLM_DAILY_CAP`, dùng gpt-4o, trả `str(exc)` khi lỗi. Sửa: mặc định 404 (cờ `LEGACY_CHAT_ENABLED`), ẩn khỏi OpenAPI | `tests/test_api/test_routes.py::test_legacy_routes_are_404_by_default`, `::test_legacy_chat_hidden_even_with_invalid_body`, `::test_legacy_routes_not_in_openapi` · [PR #105](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/105) merge `9099823`, 06/12 (full pytest trên nhánh PR: 1427 passed / 17 skipped) · live 06/12 22:10: `/api/v1/status`, `/api/v1/chat` trả 404 | Bật lại bằng cờ thì vẫn trả `str(exc)` như cũ |

## 2. Vận hành

- Deploy: Railway, 1 instance `backend` + `web` + 3 Postgres (Marketing, Sales, Tickets). Backend không có domain public,
  chỉ `web` gọi qua mạng nội bộ (BFF chuyển mọi path `/api/v1/*`). **Live: backend `9099823` từ 06/12 22:10, đã có #100 và #105.** (Pilot ở mục 3 chạy trên bản trước, `3e3e25d`.)
- CI (workflow `CI`) chạy mỗi PR / push; lần xanh gần nhất trên `develop`: `ad0e794`, 06/12.
- Log: stdout (#95) → Railway, giữ 7 ngày (Hobby). Bản lọc logger `ai20k.*` của đợt pilot lưu ở `eval/pilot/`.
- Health check: có endpoint `/health` + `HEALTHCHECK` trong `Dockerfile`, nhưng Railway không dùng `HEALTHCHECK` của Docker
  và chưa cấu hình healthcheck riêng (theo bản 27/11; chưa kiểm lại 06/12).

## 3. Bằng chứng pilot (production)

Nguồn: [`eval/pilot/`](../eval/pilot/) — [`pilot_usage_summary.md`](../eval/pilot/pilot_usage_summary.md),
[`pilot_tickets.csv`](../eval/pilot/pilot_tickets.csv), [`backend_events.txt`](../eval/pilot/backend_events.txt) (log `ai20k.*`, giờ UTC).
Bản chạy: backend `3e3e25d`, deploy 05/12 19:28; pilot 06/12 11:53 → 21:53 (giờ VN), không đổi code trong suốt pilot.

| Chỉ số | Kết quả | Ý nghĩa |
|---|---|---|
| Ticket | **52** (18 published, 11 unsupported, 7 chờ Gate 2, 7 cần làm rõ, 5 chờ Gate 1, 4 rejected) | Không ticket nào kẹt ở trạng thái lỗi / `failed` |
| Lỗi 5xx | **0** | Không có lỗi phía server, kể cả 502 `planner_error` |
| 403 `forbidden` | 8 | RBAC chặn đúng: `ana_mkt` (chỉ domain marketing) mở ticket có domain sales — log `rbac forbidden … denied=[sales]` |
| 422 `invalid_request` | 6 | Body sai schema / sai so với state, app từ chối có chủ đích |
| 409 `conflict` | 3 | Sai trạng thái / revision (bấm trùng, tab cũ) |
| 422 `needs_clarification` / `unsupported` | 3 / 1 | Revise Gate không hiểu góp ý → hỏi lại / từ chối, giữ nguyên plan / draft |
| Làm rõ | 13 ticket, tổng 24 lượt, tối đa 3 lượt / ticket | Có ticket chạm đúng trần 3 lượt (#94); không ticket nào vượt trần |
| RAG timeout | **1 lần**, lúc cold start ngay sau deploy (`planner_rag_retrieval_timeout after 1.5s; using base prompt`, 05/12 12:31:45 UTC = 19:31 giờ VN) | Ticket kế đó được tạo bình thường 2 s sau (`ticket created … status=unsupported`), không lỗi. Đây là 1 trong 4 ticket kiểm tra sau deploy, không tính vào 52 ticket pilot |
| Guardrail | 1 lần `injection marker … types=vi_ignore_instructions` | Chỉ ghi log (không chặn), log không chứa nội dung câu hỏi |

Mọi 4xx đều là app chặn có chủ đích (RBAC, schema, revision, làm rõ), không phải sự cố.

## 4. Kết luận

Các lỗi có thể đoán trước (bấm trùng, revision cũ, LLM / DB lỗi, restart, RAG chậm, câu hỏi NFD, làm rõ lặp) đều trả mã lỗi
rõ hoặc giữ nguyên dữ liệu, không để ticket ở trạng thái dở; mỗi cơ chế có test. So với 27/11, đã đóng 2 giới hạn cũ:
bộ đếm LLM không còn reset khi restart (#61) và đã có log sự kiện trên production (#95) — pilot 06/12 cho 52 ticket, 0 lỗi 5xx.

Còn mở (giữ trong hồ sơ Gate 3):

- Lock duyệt nằm trong RAM 1 process — chưa chạy nhiều instance.
- Không retry tự động khi OpenAI / DB nguồn lỗi (người dùng thử lại).
- Revise Gate 1 / Gate 2 chưa có trần lượt; embedding không qua `LLM_DAILY_CAP`.
- Chưa có health check phía Railway và cảnh báo tự động từ log.
- Test Postgres thật (ticket store, bộ đếm LLM) bị skip khi không có `TICKET_DB_URL`.
