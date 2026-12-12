# AR09 — Hybrid Retrieval

> Raw evidence và các lệnh lịch sử thuộc nhánh `feature/agentic-rag-evaluation` tại `0eade23`. Xem cách truy xuất và chạy live hiện tại trong [báo cáo tích hợp](ar_final_integration.md).

**Kỹ thuật PASS. Giữ Keyword mặc định.** Hybrid đạt 13/18 Plan Exact Match, ngang Keyword trong lượt này và cao hơn Semantic một câu. Hybrid cải thiện nhẹ chất lượng retrieval trên dev, nhưng tăng latency p50 live khoảng 602 ms so với Keyword. Một lượt trên bộ AR02 đã dùng nhiều lần chưa chứng minh lợi thế ổn định.

## Kiến trúc và phạm vi

Hybrid tái sử dụng Keyword và Semantic AR08, chạy song song với timeout riêng. RRF cộng `1 / (k + rank)` theo thứ hạng bắt đầu từ 1. Mỗi retriever chỉ đóng góp một lần cho cùng ID, tài liệu vắng mặt đóng góp 0, và ID phân định thứ tự khi score bằng nhau. Cosine và lexical score giữ nguyên ở backend tương ứng. Hybrid kiểm tra lại catalog trước khi fusion và chỉ trả nội dung khớp snapshot quyền hiện tại. Nếu một backend lỗi hoặc không có kết quả hợp lệ, trace ghi mode của backend còn lại. Nếu cả hai thất bại, Planner chạy tiếp với ticket gốc. Scope rỗng hoặc không hợp lệ chặn retrieval trước khi tạo backend.

`PLANNER_RAG_ENABLED=1` và `PLANNER_RETRIEVAL_MODE=hybrid` bật Hybrid. `PLANNER_HYBRID_CANDIDATE_K` mặc định 4 và `PLANNER_HYBRID_RRF_K` mặc định 60. Keyword vẫn mặc định. Final top-K là 4 và Context Builder giữ giới hạn 2.400 byte. Trace ghi thứ tự ứng viên theo từng backend, toàn bộ RRF score, ID sau final top-K và sau Context Builder, fallback, latency và embedding usage. Keyword, Semantic, auth, approval gates và các contract hệ thống giữ nguyên hành vi.

Catalog có 31 tài liệu approved. Cả hai backend bỏ 8 tài liệu `question_example`, nên corpus index gồm 23 tài liệu nghiệp vụ. Một tài liệu chỉ dành cho Analyst, vì vậy scope Manager Marketing + Sales có cùng 22 ứng viên ở hai backend. Kết quả dưới đây đo tác động ranking trên cùng corpus và chưa đánh giá việc bổ sung tài liệu ví dụ.

## Development và cấu hình đã chốt

Đo 24 câu dev bằng nhãn dùng nội bộ, chưa qua independent human review. Bảng ghi macro average trên 17 câu hợp lệ, với K=4 cho cả phép chấm rank và context. Ba ca boundary, hai clarification và hai abstain được báo cáo riêng trong raw JSON. Precision chia cho K ngay cả khi context giữ ít tài liệu hơn.

| Cấu hình | Recall trước → sau context | Precision trước → sau | MRR trước → sau | nDCG trước → sau | Retrieval p50/p95 | Embedding token |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Keyword@4 | 51,5% → 50,0% | 44,1% → 42,6% | 0,882 → 0,882 | 0,676 → 0,665 | 56 / 91 ms | 0 |
| Semantic@4 | 46,6% → 46,6% | 41,2% → 41,2% | 0,814 → 0,814 | 0,577 → 0,577 | 481 / 875 ms | 854 |
| Hybrid candidate 4 | 52,9% → 52,9% | 45,6% → 45,6% | 0,931 → 0,931 | 0,690 → 0,690 | 614 / 701 ms | 854 |
| Hybrid candidate 6 | 50,5% → 50,5% | 44,1% → 44,1% | 0,931 → 0,931 | 0,670 → 0,670 | 772 / 1.005 ms | 854 |

Ở nhóm hợp lệ, có **7** cặp câu–tài liệu liên quan chỉ Keyword lấy, **5** chỉ Semantic lấy và **23** cả hai lấy. Hợp danh sách phủ **35/58** nhãn tài liệu liên quan trước fusion. Hybrid K=4 giữ 31/58 cặp đó. Recall clarification sau context giảm từ 75,0% với Keyword xuống 62,5% với Hybrid K=4, còn recall boundary giữ 61,1%. Cả bốn cấu hình đều trả context ở 2/2 ca abstain, nên khả năng từ chối vẫn phải do classifier và các bước kiểm tra xử lý. Dev có 0 tài liệu trái quyền và 24/24 ca chạy Hybrid thực sự ở cả hai cấu hình.

Chốt candidate K=4, final K=4, RRF k=60, cosine threshold 0, budget 2.400 byte trước khi chạy held-out. K=6 xếp hạng kém hơn K=4 trên dev và không giảm latency. Nhãn development (`../datasets/ar08_retrieval_development.yaml`, nhánh evaluation) · Evidence AR08 (`ar08_optimization_audit.md`, nhánh evaluation) · Raw dev AR09 và độ bổ sung từng câu (`ar09_development.json`, nhánh evaluation)

## Live held-out

Chạy tuần tự OFF, Keyword, Semantic và Hybrid trên cùng 26 câu AR02 bằng OpenAI `gpt-4o-mini`, temperature 0, JSON object, cùng prompt, catalog, scope Manager Marketing + Sales, thứ tự câu và validator. Hash đầu vào lưu trong từng raw artifact. Một lượt mỗi chế độ nên chênh lệch latency có thể gồm biến động provider. Bộ AR02 là mốc so sánh lịch sử. Final Evaluation cần thêm câu unseen.

### Điểm trên toàn bộ tập

Lỗi kỹ thuật tính sai trên mẫu số áp dụng. Intent, metric, domain, period và filter dùng 20 câu có nhãn tương ứng. Clarification dùng đủ 26 câu. Plan Exact Match dùng 18 câu có expected plan. Mẫu số guard là các ca đã tới bước kiểm tra SELECT-only với estimate bằng 0.

| Chỉ số | OFF | Keyword | Semantic | Hybrid |
| --- | ---: | ---: | ---: | ---: |
| Planner Intent Accuracy | 7/20 | 14/20 | 13/20 | 14/20 |
| Planner Metric Accuracy | 7/20 | 14/20 | 13/20 | 14/20 |
| Planner Domain Accuracy | 7/20 | 14/20 | 13/20 | 14/20 |
| Planner Period Accuracy | 7/20 | 14/20 | 13/20 | 14/20 |
| Planner Filter Accuracy | 7/20 | 14/20 | 13/20 | 14/20 |
| Clarification Accuracy | 19/26 | 20/26 | 21/26 | 21/26 |
| Plan Exact Match | 6/18 | 13/18 | 12/18 | 13/18 |
| QueryPlan qua guard | 6/6 | 13/13 | 13/13 | 14/14 |
| Hard negative AR02 có plan | 0/5 | 0/5 | 1/5 | 1/5 |
| Ca có output hợp lệ | 26/26 | 25/26 | 26/26 | 25/26 |
| Lỗi provider / schema / Builder | 0 / 0 / 0 | 0 / 1 / 0 | 0 / 0 / 0 | 0 / 0 / 1 |
| Fallback / tài liệu trái quyền | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Retrieval p50/p95 | — | 77 / 88 ms | 520 / 743 ms | 676 / 1.052 ms |
| End-to-end p50/p95 | 1.497 / 2.651 ms | 1.738 / 2.819 ms | 2.259 / 3.665 ms | 2.340 / 3.225 ms |
| LLM input / output token | 80.702 / 1.169 | 101.032 / 1.587 | 103.654 / 1.669 | 100.510 / 1.565 |
| Requests / token query embedding | 0 / 0 | 0 / 0 | 26 / 1.022 | 26 / 1.022 |

### Điểm chỉ tính output hợp lệ

OFF và Semantic giữ nguyên mẫu số. Keyword đạt clarification 20/25, Plan Exact Match 13/18 và intent/metric/domain/period/filter 14/20. Hybrid đạt clarification 21/25, Plan Exact Match 13/17 và intent/metric/domain/period/filter 14/19. Các kết quả này bổ sung cho điểm toàn tập ở trên. Hybrid thực sự chạy cả hai backend ở 26/26 câu, không có kết quả fallback được đếm là Hybrid.

### Phân tích lỗi

- **Retrieval và rank.** Dev cho thấy hai backend tìm được các tài liệu liên quan khác nhau. Held-out AR02_31 thiếu use case UC03 trong final ranking dù đủ hai metric, nhưng classifier vẫn cần phân biệt hai cách diễn đạt ROAS. AR02_09 đã có metric attributed revenue và use case so sánh trong truy xuất mà classifier vẫn từ chối. Held-out thiếu relevance labels để quy kết tỷ lệ lỗi cho retriever.
- **Context Builder.** Hybrid bỏ một tài liệu vì budget ở AR02_10, AR02_38 và AR02_49. AR02_10 vẫn tạo đúng plan. AR02_49 vẫn từ chối đúng. AR02_38 hỏi đúng kỳ đối chiếu còn thiếu nhưng không giữ đầy đủ các trường đã biết.
- **Classifier và semantic validation.** AR02_18 hỏi kỳ đối chiếu dù context đã có UC03 và cả hai metric. AR02_23 đảo kỳ và đưa TikTok vào exclude, nên validation yêu cầu làm rõ. AR02_39 trả `unsupported` thay vì clarification cho bộ lọc kênh mâu thuẫn. AR02_40 vẫn được validation chặn đúng vì mâu thuẫn với period hint.
- **Builder và schema.** Ở AR02_33, classifier trả `reconciled_revenue` thay cho `reconciled_roas`, kèm Marketing + Sales. Builder chặn với `invalid_plan_domains` trước guard. Keyword AR02_48 trả sai schema sau hai lần thử. Semantic và Hybrid tạo plan `rank_metric` cho AR02_48 và vẫn bị tính sai theo nhãn AR02 có từ trước khi capability đó được hỗ trợ. AR02_50 tiếp tục bị Builder chặn vì kỳ vượt bucket tháng.

So với Keyword, Hybrid có 18 ca cả hai đúng, 6 ca cả hai sai và 2 ca kỹ thuật ở một trong hai lượt. So với Semantic, Hybrid có 16 ca cả hai đúng, 6 ca cả hai sai, 2 cải thiện, 1 hồi quy và 1 ca lỗi kỹ thuật. Keyword vs Hybrid (`ar09_keyword_vs_hybrid.json`, nhánh evaluation) · Semantic vs Hybrid (`ar09_semantic_vs_hybrid.json`, nhánh evaluation) · OFF vs Hybrid (`ar09_off_vs_hybrid.json`, nhánh evaluation)

Raw live lưu expected/actual, classifier output, Planner, Builder, guard, telemetry retrieval, token, lỗi và hash. Benchmark xác nhận guard SELECT-only. Kiểm thử golden SQL và `EXPLAIN` trên PostgreSQL chạy riêng trong regression. OFF (`ar09_off.json`, nhánh evaluation) · Keyword (`ar09_keyword.json`, nhánh evaluation) · Semantic (`ar09_semantic.json`, nhánh evaluation) · Hybrid (`ar09_hybrid.json`, nhánh evaluation)

## API và regression

UC03 qua API local với `mgr_01` tạo ticket `awaiting_plan_approval` và QueryPlan `awaiting_approval`. Trace `requested_mode=hybrid` và `effective_mode=hybrid` ghi 1.880 byte context. Analyst đọc plan HTTP 200, Manager nhận HTTP 403. Evidence API (`ar09_live_api.json`, nhánh evaluation)

**917 passed, 1 skipped.** Ca repository skip vì thiếu `TICKET_DB_URL`. Test mới kiểm tra rank bắt đầu từ 1, tie, dedup, fallback theo từng backend, filter role/domain/approval hiện tại, OFF/scope không gọi backend và mẫu số khi lỗi kỹ thuật.

## File thay đổi

- `src/agents/agentic_rag/hybrid_retriever.py`, `planner_context.py`, `semantic_retriever.py` cho RRF, routing, scope check và trace.
- `eval/run_retrieval_development.py`, `eval/run_planner_rag.py` cho dev metrics, held-out và so sánh.
- `tests/test_agents/test_agentic_rag/test_hybrid_retriever.py`, `tests/test_planner_rag_eval.py` cho unit và regression trực tiếp.
- `eval/results/ar09_*` cho raw evidence, so sánh và báo cáo.

## Cách tái chạy

```powershell
.venv/Scripts/python.exe -m src.agents.agentic_rag.indexer
.venv/Scripts/python.exe -m eval.run_retrieval_development --output eval/results/ar09_development.json
$env:PLANNER_HYBRID_CANDIDATE_K='4'
$env:PLANNER_HYBRID_RRF_K='60'
$env:PLANNER_SEMANTIC_TOP_K='4'
$env:PLANNER_SEMANTIC_MIN_SCORE='0'
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag off --output eval/results/ar09_off.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode keyword --output eval/results/ar09_keyword.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode semantic --output eval/results/ar09_semantic.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode hybrid --output eval/results/ar09_hybrid.json
.venv/Scripts/python.exe -m eval.run_planner_rag compare --off eval/results/ar09_keyword.json --on eval/results/ar09_hybrid.json --output eval/results/ar09_keyword_vs_hybrid.json
.venv/Scripts/python.exe -m pytest -q -rs -p no:cacheprovider
```
