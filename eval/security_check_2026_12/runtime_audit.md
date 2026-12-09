# Security check 12/2026 — audit trail, durability và quota

Phần **1 + 2 + 4 của [issue #116](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/116)**,
C (@son309), reviewer A/B; kiểm tra local ngày **09/12/2026** trên
`develop@31cac2697c4fa8f957d192d202533f81fc08ce56`, nhánh `test/security-audit-and-runtime`.
Đây là kết quả kiểm tra, test và phân tích. Các phương án sửa bên dưới **chưa được triển khai**.

## 1. Đối chiếu phạm vi và PR

| Yêu cầu #116 | Đầu ra trong nhánh |
|---|---|
| Việc 1: bảng hành động → có log không → ở đâu → thiếu gì; test cho log đã có | Bảng mục 2; test mới [test_security_audit_runtime.py](../../tests/test_api/test_security_audit_runtime.py) |
| Việc 2: RAM/Postgres, trạng thái có thể mất/kẹt, hậu quả và cách xử lý; chỉ phân tích | Bảng điểm gián đoạn và phương án ở mục 3; không thêm cơ chế recovery |
| Việc 4: chứng minh trần chung/theo user; đề xuất con số và chỗ cần sửa | Bằng chứng code/test và đề xuất ở mục 4; không sửa quota |
| Báo cáo trong `docs/guardrails_safety_report.md` | Mục 3.5–3.8 của [báo cáo chung](../../docs/guardrails_safety_report.md) |

Đã đọc yêu cầu issue và PR liên quan:

- [#95](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/95): quy ước log quyết định và lỗi API;
  chỉ metadata, không ghi câu hỏi/feedback/SQL/số liệu nghiệp vụ.
- [#118](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/118): DB/scan đã merge;
  giữ nguyên artifact của lần kiểm 08/12.
- [#124](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/124): proposal/confirm đã merge;
  `pending_plan` chờ xác nhận, confirm không gọi lại LLM và vẫn vào Gate 1.
- PR đang mở [#43](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/43) sửa
  `docs/pilot/go_no_go.md` và `docs/runbook-mvp1.md`, không trùng file của nhánh này tại lúc kiểm.

Chỉ thêm test, tài liệu và kết quả kiểm tra. Không đổi `src/`, schema/seed, dependency,
cấu hình môi trường, API contract, prompt, dataset GS01/RT2 hoặc Technical Book.
Không kiểm chứng Railway, không restart server/DB thật, không gọi LLM trả phí.
Các tham chiếu dòng nguồn dưới đây áp dụng cho base SHA nêu trên.

## 2. Audit trail: có sự kiện, chưa đủ hồ sơ ai/lúc nào/revision

**Kết luận: PARTIAL.** Các log hiện có giúp đối chiếu thao tác nhưng chưa phải một lịch sử audit bền, đầy đủ.
Timestamp là `logging.LogRecord.created`, được `LOG_FORMAT` render thành `asctime` ở
[main.py:13–35](../../src/main.py#L13). Format mặc định không ghi timezone;
các sự kiện INFO còn phụ thuộc `LOG_LEVEL` và hệ thống thu/giữ stdout. Đợt này chỉ xác minh local bằng `caplog`.
`Ticket.created_at/updated_at` là mốc trạng thái, không phải danh sách thời điểm của mọi thao tác.

| Hành động | Có ghi không / ai | Ở đâu, revision và dữ liệu còn lại | Thiếu gì |
|---|---|---|---|
| Tạo ticket | Có: `ticket created id=… by=… status=…` sau `save`; nhận diện Manager | [create:638–668](../../src/services/ticket_service.py#L638); `Ticket.created_by/created_at`, plan hiện tại nếu có | Log không ghi role/revision; tạo bị lỗi hoặc bị 429 trước cấp ID không có sự kiện tạo thành công |
| Gate 1 approve | Có: `_log_decision` sau `save`, có actor/role/action/status; thêm `gate1 approved` trước `save` | [decide_plan:744–799](../../src/services/ticket_service.py#L744), [_apply_results:1011](../../src/services/ticket_service.py#L1011); lưu plan approved + kết quả/draft hoặc failed | Log quyết định không có plan revision, request ID; `QueryPlan` không có actor/thời điểm duyệt; approve có thể kết thúc failed nên phải đọc status/error |
| Gate 1 revise thành công | Có actor/role trong decision; log phụ `plan revised … revision=old->new` | [_revise:900–939](../../src/services/ticket_service.py#L900); plan cũ vào `plan_history` dưới dạng superseded, plan mới chờ duyệt | Phải ghép nhiều dòng theo ticket; history không có actor/time của từng lần; log phụ phát trước `save` |
| Gate 1 reject | Có decision với actor/role và `ticket rejected` | [decide_plan:780](../../src/services/ticket_service.py#L780), [_reject:981](../../src/services/ticket_service.py#L981); trạng thái rejected và feedback nằm trong record | Không có revision trong decision hoặc actor reject trong record; feedback không đưa vào log |
| Gate 2 approve | Có decision và `ticket published`, đều sau `save` | [decide_report:802–870](../../src/services/ticket_service.py#L802); `PublishedReport.approved_by/published_at`, draft gần nhất còn trong record | Log không ghi plan/report revision; publish chỉ giữ người duyệt cuối, không thay thế lịch sử mọi hành động |
| Gate 2 revise thành công | Có decision với actor/role; `report revised` ghi report ID, old->new revision | [_revise_report:941–979](../../src/services/ticket_service.py#L941); draft mới thay draft cũ | Chưa có `report_history`; không còn toàn bộ nội dung draft cũ trong record. Nhánh `requires_replan` tăng plan revision và xóa draft/results, cần phân biệt với sửa presentation |
| Gate 2 reject | Có decision với actor/role và `ticket rejected` | [decide_report:838](../../src/services/ticket_service.py#L838); giữ draft gần nhất, plan rejected, ticket.feedback | Không ghi plan/report revision hoặc actor reject trong record; không có lịch sử các draft trước |
| 403 thiếu domain (RBAC) | Có WARNING `rbac forbidden … user=… denied=…`; HTTP có INFO `api error … status=403 code=forbidden` | [_authorized_plan:873–883](../../src/services/ticket_service.py#L873), [routes:306–329](../../src/api/routes.py#L306); không thay state | Không ghi endpoint/action, role, revision, request ID; không có event bền cho lần bị chặn |
| 429 hết quota | Có WARNING `llm daily cap reached … reason=…` và INFO `api error … status=429 code=rate_limited` | [routes:333–336](../../src/api/routes.py#L333); create có `ticket=None`, revise có ticket ID; không gọi provider sau khi bị chặn | Không có actor/role/action/revision; thiếu request ID để nối lỗi create với người gửi |
| 403 sai role (bổ sung phân biệt) | Handler `wrong_role` trả 403 nhưng không phát log audit ứng dụng | [wrong_role_handler:194–201](../../src/api/routes.py#L194); dependency chặn trước service | Không được dùng bằng chứng 403 domain để kết luận mọi loại 403 đã được audit; access log HTTP nếu có cũng chưa đủ actor/revision |
| Clarify / confirm (#124, bổ sung) | `ticket clarified` hoặc `ticket_proposal_confirmed … metric=…` | [clarify:670–740](../../src/services/ticket_service.py#L670); giữ `clarifications`; confirm chuyển pending plan vào Gate 1 | Log thiếu actor/role/revision; `clarifications` chỉ là nội dung theo thứ tự, không có metadata mỗi lượt. Confirm ghi log trước `save` |

### 2.1. Test cho các log hiện có

Test mới dùng service thật/route thật, collaborator giả; kiểm tra ID, actor khi log đang có actor,
action, trạng thái kết quả và timestamp do formatter tạo; không nhận là đã bổ sung trường còn thiếu:

- `test_audit_create_identifies_saved_ticket_and_actor`: 3 kết quả ready/clarify/unsupported.
- `test_audit_each_gate_decision_records_actor_action_and_result`: đủ 6 nhánh approve/revise/reject ở 2 Gate;
  đối chiếu revision phụ và plan superseded khi revise.
- `test_audit_repeated_gate2_revise_preserves_revision_trace`: 2 lượt sửa report có trace 1→2→3,
  tách report revision khỏi plan revision; không nhận rằng có lưu đủ report history.
- `test_audit_refused_revise_has_no_success_decision` và `test_audit_stale_revision_has_no_completed_decision`:
  thao tác thất bại không được hiểu là một quyết định đã hoàn tất, state giữ nguyên.
- `test_audit_domain_403_has_actor_and_http_event_without_state_change`: mở plan, Gate 1, Gate 2;
  kiểm log thiếu domain có actor và không chạy thêm LLM/thay state.
- `test_audit_quota_429_logs_denial_without_call_or_mutation`: tạo ticket, revise Gate 1 và revise Gate 2;
  kiểm cả WARNING/INFO, state và số lần gọi provider không tăng.
- `test_audit_wrong_role_403_does_not_complete_decision`: phân biệt chặn role ở dependency với chặn domain.
- `test_audit_proposal_confirm_logs_transition_without_spending_quota`: luồng mới #124 vẫn chạy khi quota bằng 0.

Mọi nhóm trên kiểm log sự kiện không chứa câu hỏi, feedback riêng tư hoặc SQL của ca thử khi có log.
Đây không phải kiểm toán mọi logger/dữ liệu hoặc chứng minh toàn app không thể lộ thông tin.

### 2.2. Đề xuất cho A/B, chưa sửa

1. Chuẩn hóa một event cho cả thành công/bị từ chối: `event_id`, `request_id`, `ticket_id` nếu đã có,
   `actor_user_id/role`, `action/endpoint`, `event_time_utc`, plan revision trước/sau,
   report ID/revision trước/sau, `outcome/status/error_code`. Create lỗi dùng request ID khi chưa có ticket ID.
2. Giữ nguyên tắc metadata-only; không chép câu hỏi, feedback, SQL, credential hoặc hàng số liệu vào log event.
3. Nếu cần lịch sử bền: cân nhắc bảng append-only/outbox cùng transaction cập nhật ticket, quyền ghi/đọc và retention rõ ràng.
   Hiện các log phụ có thể xuất hiện trước commit, còn log decision sau commit có cửa sổ crash trước khi phát stdout;
   log và dữ liệu ticket chưa là một transaction chung. Lưu snapshot JSONB không tự tạo event journal.
4. Bổ sung metadata cho rejected/revised history và cân nhắc report history nếu cần truy lại nội dung từng revision;
   các thay đổi này đụng schema/service/repository, cần A/B duyệt riêng.

## 3. Durable execution: giữ snapshot khác với tiếp tục công việc

**Phân tích code, không mô phỏng kill/restart process hoặc chạy recovery.**

- `TICKET_DB_URL` rỗng → [InMemoryTicketRepository:486](../../src/services/ticket_service.py#L486): toàn bộ ticket
  và lock trong RAM. Restart mất cả ticket ở trạng thái chờ, kết quả, history và report.
- Có URL → [PostgresTicketRepository:94–176](../../src/services/ticket_repository.py#L94): mỗi `save`
  upsert snapshot JSONB trong `engine.begin()`; commit thành công thì một repository/process mới có thể đọc lại.
  Giữ `pending_plan/pending_bindings` của #124 qua serialization của `TicketRecord`;
  không cần coi pending plan là một plan đã được duyệt.
- [get_ticket_repository:250](../../src/api/routes.py#L250) chỉ chọn store;
  [lifespan:41–48](../../src/main.py#L41) chỉ gắn store quota. Không có bước quét/resume job dở dang.
- [TicketStatus:104](../../src/models/schemas.py#L104) không có `running`, `executing` hoặc `publishing`.
  Gate 1 đợi `asyncio.to_thread(execute_plan, …)` rồi mới áp kết quả và `save`.
  Không có checkpoint cho từng query, job ID, lease hay durable queue.

| Điểm gián đoạn | Với RAM sau restart | Với Postgres sau restart | Hậu quả đối với người dùng |
|---|---|---|---|
| Đang Planner tạo ticket, chưa `save` | Chưa có ticket để khôi phục | Chưa có snapshot mới | Request có thể lỗi/ngắt, không có ID để tìm; lượt LLM đã consume có thể vẫn bị tính nếu dùng store bền |
| Đã lưu `needs_clarification` (kể cả proposal) hoặc `awaiting_plan_approval` | Mất ticket | Đọc lại snapshot đã commit; pending proposal chưa thành active plan | Có thể tiếp tục thao tác từ state đã lưu; không có tác vụ nền để tự chạy |
| Gate 1 approve đang chạy SQL / đang dựng draft / đã có results trong RAM nhưng chưa `save` | Mất ticket và results | Snapshot cũ thường vẫn `awaiting_plan_approval`, plan chưa approved; kết quả trung gian không được lưu | Ý định approve/job đang chạy không có checkpoint; Analyst có thể phải approve lại. Không gọi đây là ticket `running` bị kẹt vì enum không có state đó |
| Đang revise plan/report hoặc confirm proposal, chưa `save` | Mất toàn bộ | Giữ revision/draft/pending cũ đã commit; mutation chỉ trong process bị mất | Người dùng có thể thấy bản cũ và phải gửi lại; nội dung revise chưa commit không truy lại được từ snapshot |
| Đã commit `awaiting_report_review` hoặc `failed` | Mất ticket | Giữ draft/results hoặc lỗi; Gate 2 / revise / reject có thể tiếp tục theo contract | Không tự chạy lại query; `failed` vẫn cần Analyst revise hoặc reject |
| Đang approve/reject Gate 2, chưa commit | Mất ticket | Giữ state trước quyết định, thường `awaiting_report_review` | Người dùng có thể phải thực hiện lại sau khi tải state mới |
| Commit thành công nhưng client chưa nhận response (mọi thao tác) | Restart vẫn làm mất dữ liệu RAM | Giữ state mới (published/rejected/revision mới…) | Kết quả thao tác với client chưa chắc chắn: phải GET lại; gửi lại có thể 409 do state/revision đã đổi |

Giới hạn quan trọng:

- Postgres lưu **trạng thái chờ cũ**, không tự biết Analyst đã approve nhưng chưa lưu kết quả.
  Không có recovery worker nên trạng thái đó có thể nằm chờ mãi nếu không có người thao tác.
  Postgres ticket persistence không tương đương durable execution / exactly-once.
- Khóa [TicketService:575–576](../../src/services/ticket_service.py#L575) và `_TICKET_LOCKS` chỉ trong process.
  Hai worker/instance có thể đọc cùng revision; [save:155](../../src/services/ticket_repository.py#L155)
  upsert không có điều kiện compare-and-swap theo revision. Rủi ro chạy lặp/last-write-wins là suy luận từ code,
  chưa chạy thử multi-worker trong đợt này.
- Query hiện dùng reader; chạy lại vẫn có thể tốn tài nguyên và cho kết quả khác khi dữ liệu nguồn thay đổi.
  Không nên tự resume/retry chỉ từ state chờ duyệt mà suy ra người dùng đã cấp phép chạy.
- Schema/JSON không tương thích có thể làm `list_newest_first` bỏ qua ticket lỗi và log tên lỗi;
  `get(id)` vẫn raise ([repository:129–153](../../src/services/ticket_repository.py#L129)). Đây là rủi ro hiển thị,
  không phải một trạng thái `TicketStatus` mới và không có bằng chứng nó đã xảy ra trên live.

### 3.1. Những cách có thể làm, để A/B chọn

| Phương án | Điều kiện / giới hạn |
|---|---|
| Giữ `TICKET_DB_URL` đúng + giám sát/backup store | Giữ snapshot qua restart; không khôi phục tác vụ. Cấu hình và kiểm chứng Railway do A thực hiện |
| Sau lỗi/mất kết nối, GET lại state; hướng dẫn tiếp tục/revise/reject | Hợp với contract hiện tại; không hứa có nút “chạy lại” khi UI/API chưa có |
| Lưu execution intent/job với plan revision, attempt ID, thời điểm bắt đầu/deadline | Muốn phát hiện job kẹt phải có marker đã commit trước khi chạy; không quét mọi `awaiting_plan_approval` như job lỗi |
| Lease/timeout + startup sweeper/worker | Chỉ xét job thực sự có marker; chuyển sang trạng thái phục hồi có kiểm soát hoặc yêu cầu người duyệt chạy lại; xử lý query cũ còn chạy và không vượt Gate |
| Idempotency key + atomic revision/status check hoặc lock DB | Tránh request lặp và hai instance ghi đè; cần thiết kế transaction và test concurrency/crash riêng |
| Checkpoint/retry có kiểm soát | Ràng buộc cùng plan revision, quyền domain và thời điểm dữ liệu; không tuyên bố exactly-once chỉ nhờ `save` JSONB |

Không phương án nào ở bảng trên được cài đặt hoặc áp lên live trong nhánh này.

## 4. Quota LLM: chung toàn app, chưa có giới hạn mỗi user

**Đã xác nhận bằng code và test offline.**

| Điểm kiểm tra | Bằng chứng / kết luận |
|---|---|
| Cap cấu hình | [Settings.llm_daily_cap](../../src/config.py#L38): mặc định `LLM_DAILY_CAP=150`; giá trị live 300 là thông tin issue #116, chưa đọc Railway trong lần này |
| Phạm vi counter | [LLMDailyBudget:113](../../src/services/llm.py#L113): singleton `llm_budget`, `consume()` không nhận user ID; mọi Planner/revise/regenerate dùng chung |
| Qua HTTP giữa hai user | [test_cap_is_global_across_users](../../tests/test_api/test_llm_rate_limit.py#L52): Manager dùng cap=1, Analyst revise bị 429; provider không được gọi thêm |
| Persistence | Không có store: counter trong process, restart về 0 và các process không dùng chung. Có `PostgresLLMUsageStore`: khóa dòng/upsert atomic theo `day`, nhiều instance cùng store chia sẻ counter; không có cột user |
| Khi nào trừ lượt | [run_classifier:1980–2022](../../src/agents/planner.py#L1980), [report_regeneration:50–85](../../src/services/report_regeneration.py#L50): trừ trước mỗi lượt gọi provider; retry cũng trừ; verifier gọi classifier nên cũng có thể tốn thêm |
| Không phải số ticket | Một request có thể gọi nhiều lần; một số lỗi provider xảy ra sau consume vẫn đã tính lượt. Injected/stub LLM không bị đếm như provider thật |
| Thao tác không cần LLM | Gate approve/reject không chạy classify; confirm proposal #124 không gọi lại Planner, không tiêu quota; các ca 403/429 được kiểm không gọi provider thêm |
| Proposal verifier hết quota | Nhánh `analysis.proposed` bắt budget error và bỏ proposal ([planner:1884–1889](../../src/agents/planner.py#L1884)); không phải mọi hết quota đều thành HTTP 429 |
| Giới hạn coverage | Embedding và legacy chat không thuộc counter này; legacy mặc định tắt. Không kiểm token/hóa đơn hay cấu hình tracing/live trong đợt này |

### 4.1. Đề xuất con số và vị trí cần sửa (chưa triển khai)

Đề xuất A/B cân nhắc **50 lượt gọi LLM/user/ngày**, giữ **trần chung 300/ngày** nếu tiếp tục cấu hình
đã nêu trong issue. Cả hai cùng reset theo ngày UTC+7 như hiện tại. Đây là lượt gọi provider, không phải 50 ticket;
retry và verifier phải dùng cùng danh tính người khởi tạo thao tác. Một user hợp lệ khi đó có thể dùng tối đa
50/300 lượt, các user khác vẫn còn phần ngân sách chung; con số cần chốt lại theo số người dùng và chi phí thực tế.

| Vị trí dự kiến sửa nếu A/B đồng ý | Nội dung cần thiết kế |
|---|---|
| `src/config.py` | Thêm `LLM_USER_DAILY_CAP` (đề xuất 50), giữ cap chung riêng; không tự đổi default/live ở PR audit |
| `src/services/ticket_service.py`, `src/api/routes.py` | Truyền actor của từng thao tác create/clarify/revise vào ngữ cảnh budget; Analyst revise phải tính cho Analyst, không mặc định tính cho Manager tạo ticket |
| `LlmPlanner`/`LlmReportReviser`, `planner.run_classifier`, `report_regeneration._interpret_feedback` | Chuyển user context đến mọi attempt/retry/verifier qua injection/request context an toàn; không dùng một biến actor global dùng chung giữa các request |
| `src/services/llm.py` (`LLMDailyBudget`, `LLMUsageStore`) | Kiểm và consume đồng thời cap chung/cap user; chỉ một counter tăng là trạng thái lỗi, phải tránh |
| `src/services/ticket_repository.py` (`PostgresLLMUsageStore`) | Thiết kế lưu theo `(day, user_id)` bên cạnh counter chung, consume cả hai trong cùng transaction; xử lý rollback, concurrency và multi-instance |
| Test + tài liệu contract | Kiểm user A hết phần của mình nhưng B còn dùng được; global cap vẫn chặn tất cả; retry/verifier, đổi ngày, restart, concurrency và response 429; A/B chốt có cần sửa message/API contract hay không |

Danh tính hiện lấy từ header mock `X-User/X-Role` và danh sách user demo. Cap theo user này chỉ hỗ trợ
chia ngân sách demo, chưa chống được người biết ID của user khác giả header. Issue #116 yêu cầu ghi Known
limitations, không triển khai auth thật trước Final. Không nâng cấp auth trong nhánh audit.

## 5. Tái hiện và giới hạn bằng chứng

Chạy từ root bằng PowerShell, dùng Python của app. Key bên dưới là placeholder test;
LLM/connector trong test mới là fake. Đặt `TICKET_DB_URL` rỗng để test ticket repository không dùng DB cấu hình từ máy.
Full suite còn có test/probe Marketing/Sales riêng; các ca cần DB/thư viện không sẵn có được ghi skip:

```powershell
$env:APP_ENV = 'test'
$env:OPENAI_API_KEY = 'test-key'
$env:TICKET_DB_URL = ''
$env:PLANNER_RAG_ENABLED = '0'
.\.venv\Scripts\python.exe -m pytest tests/test_api/test_security_audit_runtime.py -q --tb=short --basetemp .pytest_cache/security-runtime-review-new
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short --basetemp .pytest_cache/security-runtime-review-full --junitxml logs/security-runtime-review.xml
.\.venv\Scripts\python.exe -m ruff check src/ tests/
```

**Kết quả: 20 test mới đạt; full suite 2009 passed, 17 skipped, 0 failed/error (64,14 giây).**
Ruff phạm vi CI (`src/`, `tests/`) sạch; Ruff toàn repo còn 11 finding có sẵn ở `scripts/` và `eval/`.
Kết quả full suite, test quota có sẵn, phiên bản Python và hash file test được lưu trong
[runtime_validation.json](runtime_validation.json). JUnit đầy đủ nằm dưới `logs/` đã ignore; chỉ xuất metadata kiểm tra,
không đưa nội dung log hội thoại hoặc credential vào artifact. Các test Postgres cần DB có thể skip;
không dùng các test bị skip làm bằng chứng đã kiểm restart/DB thật. Các skip gồm test repository/quota Postgres,
golden SQL/seed cần DB và module PostgreSQL validator cần thư viện eval.
Lỗi lint có sẵn ngoài phạm vi CI không sửa ở nhánh này.

Không tạo/mở issue hoặc gửi nhận xét thay A/B. PR sau này dùng `Refs #116` để reviewer chốt kết quả.
GS03 live/checklist sau deploy (#113), xử lý dependency findings và xác minh quyền DB live vẫn là các phần riêng.
