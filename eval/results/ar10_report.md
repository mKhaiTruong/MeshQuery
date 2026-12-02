# AR10 — Minimal Agentic Retrieval Loop

> Raw evidence và các lệnh lịch sử thuộc nhánh `feature/agentic-rag-evaluation` tại `0eade23`. Xem cách truy xuất và chạy live hiện tại trong [báo cáo tích hợp](ar_final_integration.md).

**Controller PASS unit/integration. Nghiệm thu live chưa đủ và hiệu quả thực nghiệm FAIL.** Controller xử lý được `retrieve_more` trong kiểm thử mô phỏng và qua API với classifier được inject. Provider thật không phát `retrieve_more` ở lượt dev cuối, held-out hoặc các ticket API. Loop ON giảm Overall PASS từ 18/26 xuống 14/26 và tăng lỗi output cuối từ 0 lên 11. Giữ flag OFF mặc định.

## Phạm vi và cấu hình đã khóa

`PLANNER_AGENTIC_RAG_ENABLED=1` bật loop khi RAG cũng bật và Knowledge Scope hợp lệ. Khi flag tắt hoặc scope không hợp lệ, Planner dùng đường AR09. Keyword vẫn là mặc định. Không thay đổi prompt baseline trên đĩa, auth, QueryPlan, approval gate, Knowledge Base, AR02 hay cấu hình Semantic/Hybrid.

Loop bắt đầu bằng Keyword và gộp analysis với `knowledge_decision` ngay trong lượt classifier đầu tiên. Lượt ON dùng một schema Structured Outputs chung. Hai lượt thử JSON mode trên dev cho thấy schema tách rời khiến model thường bỏ trường quyết định. Lượt OFF và lượt phân tích lại vẫn dùng JSON mode baseline. Lượt đầu giữ giới hạn hai attempts. Lookup bổ sung và lần phân tích lại có ngân sách chung tối đa 8 giây mặc định, cấu hình qua `PLANNER_AGENTIC_EXTRA_TIMEOUT_SECONDS`. Lookup tối đa một lần, re-analysis tối đa một lần, vẫn tính daily quota và có thể giữ analysis ban đầu khi lỗi.

Model chỉ đề xuất query tìm kiếm kiến thức và backend Semantic/Hybrid. Controller giữ Knowledge Scope từ request, đọc lại catalog hiện tại trước khi merge, giữ tối đa hai tài liệu đầu của context ban đầu và thử chèn một tài liệu mới từ ranking bổ sung. Context Builder vẫn giới hạn 4 tài liệu và 2.400 byte. Không gọi re-analysis nếu tài liệu mới không vào được context. Re-analysis chỉ thấy ticket gốc cùng context cuối. Log runtime loại lý do tự do và query viết lại, còn artifact eval trên câu hỏi thử nghiệm lưu chúng để kiểm chứng.

Architecture dùng lại `KnowledgeRetriever`, Budgeted Context Builder, Keyword, Semantic và Hybrid. Không chạy SQL hoặc duyệt plan trong loop. Cấu hình cuối được khóa sau thử nghiệm dev và trước hai lượt held-out. Thử schema rời (`ar10_dev.json`, nhánh evaluation) · Thử JSON schema hợp nhất trong prompt (`ar10_dev_final.json`, nhánh evaluation) · Dev với Structured Outputs (`ar10_dev_structured.json`, nhánh evaluation)

## Kết quả held-out

| Chỉ số | Keyword, Loop OFF | Keyword, Loop ON |
| --- | ---: | ---: |
| Overall PASS | 18/26 | 14/26 |
| Plan Exact Match | 13/18 | 10/18 |
| Clarification và hard negatives PASS | 5/8 | 4/8 |
| Intent / Metric / Domain / Period / Filter Accuracy | 14/20 mỗi chỉ số | 11/20 mỗi chỉ số |
| Clarification Accuracy | 21/26 | 15/26 |
| QueryPlan qua guard SELECT-only | 14/14 | 10/10 |
| Terminal output failures | 0 | 11 |
| Fallback / tài liệu trái quyền | 0 / 0 | 0 / 0 |
| End-to-end latency p50 / p95 | 1.755 / 2.059 ms | 3.044 / 5.470 ms |
| LLM calls | 26 | 37 |
| LLM input / output / tổng token | 97.327 / 1.535 / 98.862 | 188.533 / 4.165 / 192.698 |
| Query embedding tokens | 0 | 0 |

Overall chấm trạng thái, tham số có nhãn và kết quả Builder. Terminal failures được tính sai trong mẫu số áp dụng. Lượt ON có 12 quyết định `continue`, 3 `unsupported` hợp lệ và 11 lỗi trước khi chốt quyết định. 10 ca lặp `value_error` ở hai attempts, chủ yếu vì model đặt câu hỏi cho người dùng trong trường truy vấn retrieval và để trống suggestions. Ca AR02_48 lặp lỗi `metric_scope_requires_query_metric`. Cả 11 ca dùng hết retry ở lượt đầu. Bốn ca baseline đúng chuyển sang lỗi kỹ thuật là AR02_08, 19, 21 và 49. Không có ca sai chuyển đúng.

**Hiệu quả retrieval bổ sung:** 0/26 ca kích hoạt, 26/26 không kích hoạt, 0 ca có tài liệu mới, 0 ca merge, 0 lượt re-analysis. Sai → đúng và đúng → sai sau retrieval đều có **0 ca quan sát**; không có mẫu số để ước lượng hiệu quả của bước bổ sung. Lượt ON tốn thêm 11 LLM calls, 93.836 token và khoảng 1,29 giây p50, dù không chạy embedding. Overhead phát sinh ở quyết định/schema và retry của lượt đầu. Chưa thực hiện đối chứng re-analysis không thêm tài liệu vì không có ca live kích hoạt. Raw OFF (`ar10_held_out_off.json`, nhánh evaluation) · Raw ON (`ar10_held_out_on.json`, nhánh evaluation) · So sánh từng câu và funnel (`ar10_comparison.json`, nhánh evaluation)

## API và regression

Provider thật trả `continue` và tạo plan `awaiting_approval` cho UC03 tiếng Việt, compare_period tiếng Anh và paraphrase tiếng Anh. Ca thiếu kỳ hỏi lại. Ca conflicting filter trả `unsupported`; một paraphrase tiếng Việt trả HTTP 502 sau lỗi classifier. Ba câu business bổ sung kiểm tra thiếu định nghĩa đều trả `unsupported`, nên không có evidence live cho `retrieve_more`. Không suy diễn kết quả từ mock thành kết quả live. API theo nhóm câu hỏi (`ar10_live_api_structured.json`, nhánh evaluation) · API với thuật ngữ nghiệp vụ gián tiếp (`ar10_live_api_knowledge_gap.json`, nhánh evaluation)

**936 passed, 1 skipped** vì thiếu `TICKET_DB_URL`. Test với classifier được inject xác nhận cả Semantic và Hybrid có thể đưa tài liệu mới vào context và đổi output từ unsupported sang ready khi phân tích lại ticket gốc. Test HTTP xác nhận tạo ticket, clarification, plan ở `awaiting_approval`, quyền Analyst và Manager giữ nguyên. Test cũng bao phủ scope rỗng, flag OFF, approval bị thu hồi, role/domain, budget, tài liệu trùng và fallback khi provider hoặc index lỗi.

## Tái chạy

```powershell
$env:PLANNER_AGENTIC_EXTRA_TIMEOUT_SECONDS='8'
.venv/Scripts/python.exe -m eval.run_planner_rag run --split development --rag on --retrieval-mode keyword --agentic on --output eval/results/ar10_dev_structured.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode keyword --agentic off --output eval/results/ar10_held_out_off.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode keyword --agentic on --output eval/results/ar10_held_out_on.json
.venv/Scripts/python.exe -m eval.run_planner_rag compare --off eval/results/ar10_held_out_off.json --on eval/results/ar10_held_out_on.json --output eval/results/ar10_pair_only.json
.venv/Scripts/python.exe -m pytest -q -rs -p no:cacheprovider
```

Benchmark hai lượt dùng cùng 26 câu AR02, model OpenAI `gpt-4o-mini`, temperature 0, scope Manager Marketing + Sales, prompt nền, corpus và guard SELECT-only với estimate 0. Lượt ON thêm instruction/schema quyết định theo thiết kế. SQL golden và EXPLAIN được kiểm tra riêng trong regression. AR02 là benchmark lịch sử đã qua nhiều lần phân tích. AR11 nằm ngoài quá trình triển khai và đánh giá.

## Nhóm file chuẩn bị commit

| Nhóm | File | Commit message |
| --- | --- | --- |
| Controller và test | `src/agents/agentic_rag/agentic_loop.py`, `src/agents/agentic_rag/planner_context.py`, `src/agents/planner.py`, `tests/test_agents/test_agentic_rag/test_agentic_loop.py` | `feat(rag): add bounded opt-in agentic retrieval` |
| Runner | `eval/run_planner_rag.py`, `eval/run_ticket_semantics.py` | `test(rag): evaluate agentic retrieval against keyword baseline` |
| Evidence | Các artifact `eval/results/ar10_*` và báo cáo này | `docs(rag): record AR10 retrieval loop evaluation` |
