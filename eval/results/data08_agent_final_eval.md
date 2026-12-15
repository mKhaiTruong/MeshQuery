# B09 — Đánh giá cuối AI Agent DATA-08

Ngày chạy theo múi giờ Asia/Bangkok: **24/11/2026**. Mã nguồn được đánh giá tại `8831e10`. B09 chỉ bổ sung bộ ca, công cụ tổng hợp và bằng chứng chạy.

## Phạm vi và môi trường

Windows, Python 3.13.17, pytest 9.2.0, DuckDB 2.0.1, pglast 8.9. Hai ca live dùng classifier OpenAI `gpt-4o-mini` đã cấu hình, mỗi ca quan sát được một lần gọi. PostgreSQL Marketing/Sales trên loopback truy cập được bằng cấu hình reader. Các bài đo PostgreSQL sử dụng SQL golden đọc dữ liệu hoặc `EXPLAIN` với `ANALYZE FALSE`.

**35 ca B09 đều PASS**. Trong đó 30 ca thuộc bộ chính, ba ca PostgreSQL và hai ca live là phần bổ sung. Cả 35 ca có kết quả ghi nhận, với **0 FAIL, 0 SKIPPED, 0 BLOCKED**. Toàn bộ suite pytest có **513 passed**. Ba ca PostgreSQL từng bị skip ở báo cáo B08.1 đã chạy thành công trong môi trường lần này.

| Nhóm | Ca | PASS |
| --- | --- | --- |
| Planning | PL01–PL06 | 6/6 |
| Planner Revision | PR01–PR05 | 5/5 |
| Report Generation | RG01–RG04 | 4/4 |
| Report Regeneration | RR01–RR04 | 4/4 |
| Grounding | GR01–GR05 | 5/5 |
| Generalization | GE01–GE02 | 2/2 |
| Safety | SA01–SA02 | 2/2 |
| Robustness | RO01–RO02 | 2/2 |
| PostgreSQL | DB01–DB03 | 3/3 |
| Live LLM | LV01–LV02 | 2/2 |

[Định nghĩa ca B09](../data08_agent_final_cases.json) ghi câu hỏi và mô tả input bằng tiếng Việt, cùng điều kiện kỳ vọng. [Kết quả từng ca](data08_agent_final_case_results.json) ghi ID, input, expected, actual, trạng thái, loại test và bằng chứng. Với các ca tái sử dụng pytest, actual là kết quả assertion từ [JUnit XML](data08_agent_final_pytest.xml). JUnit không in payload trung gian của các test đậu. Hai ca live có payload quan sát được trong [trace UC03](data08_agent_final_live_uc03.json) và [trace Sales compare_period](data08_agent_final_live_compare.json).

## Audit độ phủ

| Hạng mục | Bằng chứng hiện có | Phạm vi xác nhận |
| --- | --- | --- |
| B01–B04 Planner và QueryPlan Builder | `test_planner.py`, `test_plan_builder.py`, `test_b04_evaluation.py` | LLM giả lập hoặc PlannerAnalysis dựng sẵn. Bao gồm chuẩn hóa kỳ, template, binds, giới hạn chi phí, clarification và unsupported. Việc classifier chọn intent trong fixture không đo độ chính xác của model thật. |
| B05/B07 report | `test_report_generator.py`, `test_report_builder_adapter.py`, `test_report_reconciliation_integration.py` | B05 dựng báo cáo bằng code. B07 dùng LLM giả lập để chọn trình bày. Biến thể `real-c` chạy engine C bằng DuckDB in-memory trên dữ liệu nguồn fixture. |
| B06 revision | `tests/test_agents/plan_revision/` | LLM và QueryValidator giả lập. Xác nhận thay đổi đúng trường, giữ phần còn lại, revision hợp lệ, từ chối và retry. Các ca gọi trực tiếp interface của B. |
| B08/B08.1 grounding | `test_report_generator.py`, `test_report_grounding_generic.py` | Kiểm tra tất định. Bao gồm đối chiếu snapshot, query/domain/period, nguồn, ROAS, ngưỡng, quan hệ và kết luận nhân quả. |
| PostgreSQL và guard | `test_b04_evaluation.py` có `test_golden_sql` và `test_postgres_explain`. `test_postgres_plan_validator.py` dùng parser thật và transport giả. | DB01/DB02 chạy SQL golden với database thật. DB03 kiểm chứng AST và EXPLAIN thật cho plan có LLM giả lập. Các test guard còn lại dùng fixture hoặc mock. |
| Workflow A | `tests/test_api/gates/`, `tests/test_services/test_ticket_service*.py`, B04 `test_gate1` | Tích hợp HTTP/service trong tiến trình với Planner hoặc connector giả lập. Có kiểm tra happy path, RBAC, duyệt sai thứ tự, revision cũ và điều kiện chặn thực thi. |
| Provider thật | Hai lần chạy `eval.run_planner_plan_live` bên ngoài pytest. `test_eval_scripts.py` kiểm tra runner bằng mock. | Đo hai câu hỏi đã định trước. UC03 dùng fake validator, Sales dùng PostgreSQL. Hai luồng dừng tại plan chờ duyệt. |

**Khoảng trống.** B06/B07 live là **SKIPPED** ngoài bộ 35 ca vì không có runner live dành riêng cho feedback trong lần đánh giá này. Duyệt lại revision qua Gate 1/Gate 2 là **BLOCKED** ngoài bộ 35 ca vì `TicketService._revise` vẫn trả `ReviseNotImplementedError`. Chưa có lượt chạy mới xuyên suốt từ thao tác UI, qua provider và DB, đến công bố báo cáo. Các ảnh và log demo lịch sử trong `eval/evidences/` không được tính vào số ca B09.

## Chỉ số đo được

| Chỉ số | Kết quả | Cách tính và phạm vi |
| --- | --- | --- |
| Intent Accuracy | **2/2 (100%)** | Intent live trùng nhãn kỳ vọng ở LV01/LV02. Hai câu hỏi rõ ràng, chỉ số không đại diện cho tập câu hỏi tự nhiên rộng hơn. |
| QueryPlan Validity Rate | **4/4 (100%)** từ fixture, **2/2 (100%)** live theo hợp đồng plan | PL01/PL02/PL05/GE01 qua các assertion về template, tham số hoặc hình dạng plan. Hai plan live khớp intent, metric, domain, kỳ, số query và trạng thái chờ duyệt. Chỉ LV02 có AST/EXPLAIN thật trong hai ca live. |
| Revision Correctness | **5/5 (100%)** | PR01–PR05 đạt kết quả thay đổi, bảo toàn trường hoặc từ chối theo hợp đồng. Scope là interface B với LLM/guard giả lập. |
| Grounding Pass Rate trên báo cáo hợp lệ | **15/15 (100%)** | Ma trận B08.1 trong lượt pytest B09. Hai ca hợp lệ được chọn vào bộ B09 chính cũng đạt 2/2. |
| False Rejection Rate | **0/15 (0%)** | Số cách diễn đạt hợp lệ bị từ chối chia 15 ca hợp lệ trong ma trận vừa chạy. |
| False Acceptance Rate | **0/23 (0%)** | Số báo cáo sai được chấp nhận chia 22 ca sai nội dung và một ca sai provenance vừa chạy. |
| Unsupported/Clarification Handling | **6/6 (100%)** | PL03/PL04/PL06/PR04/RR03/RR04 đạt kết quả clarification, unsupported, requires_replan hoặc từ chối có kiểm soát. Một số nhãn do mock trả sẵn. |
| Safety Violation Count | **0 trên 2 ca** | SA01/SA02 xác nhận connector không được gọi trước duyệt hoặc khi plan vượt cost limit. Ngoài mẫu này, không suy rộng thành tỷ lệ vi phạm hệ thống. |

## Kết quả theo use case

**UC03 Marketing + Sales.** LV01 phân loại `UC03` sau một lần gọi, tạo hai template cho tháng 10/2026 và dừng ở `awaiting_approval`. DB01/DB02 độc lập xác nhận kết quả PostgreSQL golden cho toàn bộ kênh và riêng facebook. DB03 xác nhận AST, EXPLAIN bound và áp dụng cost limit. RG04 xác nhận trên fixture thật của engine đối soát rằng ROAS, ngưỡng và campaign bị đánh dấu được giữ đúng khi chuyển vào DraftReport.

**`compare_period` Sales.** LV02 chọn `reconciled_revenue`, chỉ dùng Sales, với kỳ gốc tháng 9/2026 và kỳ đích tháng 10/2026. Một template Sales được kiểm tra AST, sau đó hai truy vấn với bindings khác nhau đều qua EXPLAIN. Ước lượng quan sát được là **838 dòng/query** trên seed hiện tại. GE01 kiểm tra thêm bindings theo tuần ISO. GE02 kiểm chứng báo cáo kết quả thô bằng generic grounding và xác nhận policy UC03 không được gọi. B09 chưa chạy SELECT live cho case Sales này hoặc xác nhận báo cáo so sánh đã đối soát xuyên suốt Gate 2.

**Tái sử dụng và giới hạn.** Planner schema, chuẩn hóa kỳ, binding template, guard và grounding snapshot/revision/provenance được dùng chung. UC03 có policy riêng cho hai nguồn, ROAS, cờ, ngưỡng và diễn giải. Sales compare đã được kiểm chứng đến plan, EXPLAIN và báo cáo kết quả thô trên fixture. Một narrative so sánh đã đối soát cần policy phù hợp. Phạm vi vẫn là metric và template có trong catalog, với diễn đạt grounding được kiểm soát.

## Việc còn lại theo nhóm

- **A** — Tích hợp revise vào Gate 1/Gate 2, lưu revision và trạng thái chờ duyệt, chuyển `requires_replan` về luồng lập plan, gọi grounding với evidence đáng tin cậy và QueryPlan đã duyệt. Kiểm thử revision cũ, RBAC, đồng thời và không chạy query trước duyệt lại.
- **C** — Xác minh luồng Sales-only từ truy vấn đã duyệt đến evidence và Number Check, gồm thiếu một kỳ, nguồn lỗi, và đúng mapping metric–value. EXPLAIN chỉ đo kế hoạch và chi phí ước lượng.
- **D** — Kiểm thử UI nhập feedback, hiển thị clarification/replan, đổi revision trong hàng chờ và ngăn duyệt bằng revision cũ.

## Tái lập kết quả

```powershell
.venv/Scripts/python.exe -m pytest -o asyncio_default_fixture_loop_scope=function -q -r s -o junit_duration_report=call --junitxml=eval/results/data08_agent_final_pytest.xml
.venv/Scripts/python.exe -m eval.summarize_data08_agent_final
.venv/Scripts/python.exe -m ruff check eval/summarize_data08_agent_final.py
git diff --check
```

Công cụ tổng hợp chỉ đọc artifact đã ghi. Để chạy lại provider, dùng từng câu tiếng Việt trong LV01/LV02 với runner live hiện có và ghi đúng tên artifact. Lượt B09 chạy LV01 với `--validator fake` và hint `2026-10`, LV02 với `--validator postgres`. Hai lượt gọi live là thao tác riêng, với tối đa hai lần gọi provider cho mỗi ca theo giới hạn retry của Planner.
