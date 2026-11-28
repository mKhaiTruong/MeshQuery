# Reliability — DATA-08 / P-168

Kiểm tra trên `develop` commit `9d5ecc4` (sau #41, #42), ngày 27/11/2026. Phạm vi: luồng ticket UC03
(Manager → Gate 1 → 2 domain → đối soát → Gate 2 → Manager). Toàn bộ test local: **622 passed / 5 skipped**
(5 test bỏ qua vì máy chạy không bật DB / thiếu thư viện: 3 cần Postgres Marketing local, 1 cần `pglast` của eval,
1 cần `TICKET_DB_URL`. Test store ticket với Postgres thật đã chạy riêng qua tunnel ngày 26/11: pass).

Câu hỏi của report: khi có chuyện bất thường (bấm trùng, LLM lỗi, DB lỗi, restart), app có giữ đúng trạng thái
và báo lỗi rõ cho người dùng không.

| Tình huống | Cơ chế đang có | Bằng chứng | Giới hạn |
|---|---|---|---|
| Hai Analyst cùng duyệt 1 ticket | Lock theo từng ticket: chỉ 1 thao tác chạy, query chạy đúng 1 lần, người sau nhận 409 | `tests/test_services/test_ticket_service.py::test_concurrent_approvals_run_queries_once`, `tests/test_services/test_session_store.py::test_decide_concurrent_double_approve_only_one_wins` | Lock nằm trong RAM của 1 process; chạy nhiều instance thì không còn đúng |
| Duyệt trên plan / báo cáo cũ (tab cũ, double-click) | Mỗi quyết định gửi kèm revision; lệch revision → 409, không gọi Planner / Reviser | `test_ticket_service.py::test_stale_revision_is_conflict_at_both_gates`, `::test_gate1_revise_stale_revision_conflicts_before_planner`, `::test_gate2_revise_stale_report_revision_conflicts_before_reviser` | — |
| Thao tác sai thứ tự Gate | Máy trạng thái ticket từ chối → 409 | `test_ticket_service.py::test_gate_order_conflicts` | — |
| OpenAI lỗi khi tạo ticket | 502 `planner_error` "thử lại", không lưu ticket dở | `tests/test_api/test_routes.py::test_flow_planner_llm_failure_returns_502_without_storing`, `test_ticket_service.py::test_planner_failure_stores_nothing` | Chưa có retry tự động phía app (chỉ retry mặc định của SDK) |
| OpenAI lỗi khi revise | Giữ nguyên plan / draft đang có, người dùng thử lại được | `test_ticket_service.py::test_gate1_revise_planner_failure_keeps_current_plan`, `::test_gate2_revise_failures_keep_draft` | — |
| DB nguồn lỗi hoặc query chậm | `statement_timeout` 10s, transaction chỉ đọc; lỗi → ticket `failed`, chỉ còn cho reject, không ra số | `tests/test_api/test_ticket_gates.py::test_source_error_fails_ticket_over_http`, `test_ticket_service.py::test_source_error_fails_ticket_then_only_reject_allowed` | Không tự chạy lại; Analyst phải revise / Manager gửi lại |
| Dữ liệu 2 nguồn lệch grain | Đối soát dừng, ticket `failed` với lỗi grain | `test_ticket_service.py::test_grain_mismatch_fails_ticket_with_grain_error` | — |
| Lỗi giữa chừng một thao tác | Thao tác lỗi không ghi gì vào store (không có trạng thái dở) | `test_ticket_service.py::test_failed_operations_never_save` | — |
| Restart / redeploy backend | Ticket lưu Postgres JSONB (DB `Tickets` trên Railway), lưu 1 lần mỗi thao tác (#42) | `tests/test_services/test_ticket_repository.py::test_postgres_save_get_list_and_survive_restart` (Postgres thật) · ✅ live 27/11: tạo ticket → redeploy backend → ticket vẫn còn, đúng trạng thái | — |
| Quá trần chi phí LLM | 150 lượt / ngày (giờ VN) → 429 `rate_limited`, không gọi LLM | `tests/test_services/test_llm_budget.py::test_budget_blocks_at_cap_without_counting_more` | Bộ đếm trong RAM: restart thì reset; nhiều instance thì mỗi bản đếm riêng |

## Vận hành

- Deploy: Railway, 1 instance `backend` + `web` + 3 Postgres (Marketing, Sales, Tickets). Backend không có domain public,
  chỉ `web` gọi qua mạng nội bộ. Live đang chạy `9d5ecc4`.
- CI `lint-and-test` chạy mỗi PR; lần xanh gần nhất trên `develop`: `bb7476b` (runner self-hosted đôi khi kẹt hàng đợi
  → nhóm chạy lại toàn bộ test local trước khi merge).
- Log: Railway Hobby giữ 7 ngày.
- Health check: có endpoint `/health` + `HEALTHCHECK` trong `Dockerfile`, nhưng Railway không dùng `HEALTHCHECK` của Docker
  và chưa cấu hình healthcheck riêng.

**Kết luận:** Các lỗi có thể đoán trước (bấm trùng, revision cũ, LLM / DB lỗi, restart) đều trả mã lỗi rõ hoặc giữ nguyên
dữ liệu, không để ticket ở trạng thái dở; mỗi cơ chế có test. Chưa có: chạy nhiều instance, retry tự động, health check phía Railway,
số liệu lỗi đo trên production (cần log sự kiện). Các giới hạn này phải giữ trong hồ sơ Gate 3.
