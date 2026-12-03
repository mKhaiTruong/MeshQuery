# AR08 — Embedding và Semantic Retrieval

> Raw evidence và các lệnh lịch sử thuộc nhánh `feature/agentic-rag-evaluation` tại `0eade23`. Xem cách truy xuất và chạy live hiện tại trong [báo cáo tích hợp](ar_final_integration.md).

**Kỹ thuật PASS.** Semantic retrieval dùng index bền vững, đưa context vào Planner qua API, lọc tài liệu theo quyền hiện tại và fallback về keyword cùng scope khi lỗi. Regression đạt **904 passed, 4 skipped**.

**Thực nghiệm.** Semantic đạt **13/18 Plan Exact Match**, ngang Keyword AR07 và cao hơn một câu so với Keyword chạy lại trong AR08. Semantic có latency p50 cao hơn Keyword khoảng **831 ms**. Một lượt mỗi chế độ trên 26 câu chưa cho thấy lợi thế ổn định so với Keyword. Keyword tiếp tục là mặc định.

## Kiến trúc và phạm vi

| File | Vai trò |
| --- | --- |
| `src/agents/agentic_rag/embeddings.py` | Interface batch/query và adapter OpenAI `text-embedding-3-small`, 1.536 chiều, lấy key từ settings hiện có. Kiểm tra input, dimension, dữ liệu không hữu hạn và vector zero. Phân biệt timeout, rate limit và lỗi provider. |
| `src/agents/agentic_rag/indexer.py` | CLI tạo index offline. Giữ metadata, ID, version và SHA-256 của tiêu đề cộng nội dung. Tái sử dụng vector nếu hash/model/dimension còn khớp. Xóa bản ghi bị thu hồi approval khi rebuild. |
| `src/agents/agentic_rag/vector_store.py` | Interface load, cập nhật/xóa qua atomic snapshot và cosine top-K có bộ lọc ID. Kiểm tra checksum, metadata và dimension khi load. Dùng document ID để phân định khi cosine bằng nhau. |
| `src/agents/agentic_rag/semantic_retriever.py` | Tạo tập ứng viên từ Knowledge Base hiện tại trước query embedding, kiểm tra lại trước khi search. Phát hiện index thiếu, hỏng, cũ hoặc khác model/dimension. |
| `src/agents/agentic_rag/planner_context.py` | Chọn backend, tái sử dụng Context Builder, giới hạn 4 tài liệu và 2.400 byte, ghi mode, lý do fallback, ID, cosine, token và thời gian. |
| `eval/run_planner_rag.py` | Dùng runner AR07 để chạy/chấm semantic và đối chiếu với OFF hoặc Keyword. `eval/run_ticket_semantics.py` cung cấp instrumentation đã có trong working tree khi bắt đầu AR08. |
| `tests/test_agents/test_agentic_rag/test_semantic_retriever.py`, `tests/test_planner_rag_eval.py` | Fake embeddings, tests cho persistence và thu hồi quyền, fallback, HTTP create/clarification, và so sánh hai backend. |

Audit tìm thấy Knowledge Base loader, lexical backend, Context Builder và cấu hình Chroma chưa sử dụng. AR08 dùng lại các đường xử lý của Planner và OpenAI SDK hiện có. Index JSON mặc định nằm trong thư mục `data/` đã được Git ignore. 31 tài liệu approved gồm 23 tài liệu nghiệp vụ và 8 tài liệu câu hỏi ví dụ. Chỉ 23 tài liệu nghiệp vụ được embed, một vector mỗi tài liệu. Nguồn index là Knowledge Base YAML. Các file provenance, câu held-out và dữ liệu giao dịch nằm ngoài input embedding.

Knowledge Scope đến từ luồng ticket hiện có. Catalog hiện tại quyết định toàn bộ domain, role và approval của mỗi ứng viên. Tài liệu bị thu hồi được lọc ngay cả khi bản ghi vật lý còn trong snapshot cũ. Nếu scope không hợp lệ, Planner bỏ qua cả hai backend. Các lỗi semantic chuyển sang keyword cùng scope. Cosine chỉ xếp hạng tài liệu, LLM tiếp tục nhận diện intent. Authentication, Authorization, Gate 1, Executor và các contract liên quan giữ nguyên.

## Tái chạy

| Biến môi trường | Mặc định | Vai trò |
| --- | --- | --- |
| `PLANNER_RAG_ENABLED` | Tắt nếu giá trị khác `1` | Bật context retrieval |
| `PLANNER_RETRIEVAL_MODE` | `keyword` | Chọn `keyword` hoặc `semantic` |
| `PLANNER_VECTOR_INDEX_PATH` | `data/knowledge_vectors.json` | Snapshot để indexer ghi và semantic backend đọc |
| `PLANNER_SEMANTIC_TOP_K` | `4` | Số ứng viên semantic. Context Builder vẫn áp dụng giới hạn riêng |
| `PLANNER_SEMANTIC_MIN_SCORE` | `0` | Cosine tối thiểu trong khoảng −1 đến 1 |

```powershell
.venv/Scripts/python.exe -m src.agents.agentic_rag.indexer
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag off --output eval/results/ar08_off.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode keyword --output eval/results/ar08_keyword.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --retrieval-mode semantic --output eval/results/ar08_semantic.json
.venv/Scripts/python.exe -m eval.run_planner_rag compare --off eval/results/ar08_keyword.json --on eval/results/ar08_semantic.json --output eval/results/ar08_keyword_vs_semantic.json
.venv/Scripts/python.exe -m pytest -q -rs -p no:cacheprovider
```

Lần tạo index đầu ghi 23 vector với **2.737 input tokens** trong một request. Lần chạy kế tiếp tải lại cùng snapshot, tái sử dụng 23 vector, **0 token** và không ghi lại file. Index thực nghiệm khoảng 780 KB. Đặt hai biến RAG thành `1` và `semantic` trong tiến trình chạy API để thử qua `POST /api/v1/tickets` với tài khoản Manager được cấp Knowledge Scope.

## Benchmark live

Ba lượt dùng cùng 26 câu held-out theo thứ tự gốc, cùng prompt template, corpus, model classifier OpenAI `gpt-4o-mini`, temperature 0, Manager Marketing + Sales và cùng bộ chấm AR07. Thứ tự thực thi là Semantic, OFF, Keyword. Hash các đầu vào và cấu hình nằm trong artifact. Validator chạy guard SELECT-only với row estimate bằng 0. Benchmark dừng ở QueryPlan và không kiểm chứng SQL trên PostgreSQL.

| Chỉ số | OFF AR08 | Keyword AR08 | Semantic AR08 |
| --- | ---: | ---: | ---: |
| Planner Intent Accuracy | 8/20 | 13/20 | 14/20 |
| Plan Exact Match | 6/18 | 12/18 | 13/18 |
| Planner Clarification Accuracy | 17/26 | 19/25 | 23/26 |
| Plan qua validator | 6/6 | 12/12 | 14/14 |
| Hard negatives AR02 có plan | 0/5 | 0/5 | 1/5 |
| Retrieval áp dụng | 0/26 | 26/26 | 26/26 |
| Fallback | 0 | 0 | 0 |
| Tài liệu trái quyền | 0 | 0 | 0 |
| Retrieval p50 / p95 | — | 96 / 130 ms | 580 / 1.129 ms |
| Tổng latency p50 / p95 | 1.489 / 2.283 ms | 1.762 / 2.241 ms | 2.594 / 3.785 ms |
| Classifier input / output tokens | 80.702 / 1.274 | 101.032 / 1.578 | 103.654 / 1.588 |
| Query embedding calls / input tokens | 0 / 0 | 0 / 0 | 26 / 1.022 |

AR07 ghi nhận OFF **6/18** và Keyword **13/18**. Semantic AR08 tăng **38,9 điểm phần trăm** so với OFF AR08, **5,6 điểm phần trăm** so với Keyword AR08 và bằng Keyword AR07. Điểm clarification của Keyword AR08 loại một ca lỗi kỹ thuật khỏi mẫu số. AR02_48 trả hai phản hồi sai schema, đặt `limit` và `direction` trong `filters`, dẫn tới `invalid_planner_output`. Runner vẫn ghi đủ 26 hàng và trả exit code khác 0 để phản ánh lỗi đó. Semantic trả plan `rank_metric` cho cùng ca. Ground truth AR02 vẫn chấm sai do nhãn `unsupported` có từ trước khi capability này được hỗ trợ.

Semantic đưa trung bình 1.872 byte context vào classifier, so với 2.042 byte của Keyword. Recall@K chưa đo được do thiếu nhãn tài liệu liên quan. Token usage của embedding là số provider báo cáo. Ước tính theo giá công bố 0,02 USD/triệu token, lượt indexing offline khoảng **0,00005474 USD**, lượt query benchmark khoảng **0,00002044 USD**. Giá trị này chưa đối chiếu hóa đơn và chưa gồm classifier. [Giá text-embedding-3-small của OpenAI](https://developers.openai.com/api/docs/models/text-embedding-3-small)

### Ca chuyển trạng thái và lỗi còn lại

Semantic so với Keyword AR08 có 16 đúng → đúng, 2 sai → đúng, 1 đúng → sai, 6 sai → sai và 1 ca lỗi kỹ thuật ở Keyword. So sánh đủ 26 câu (`ar08_keyword_vs_semantic.json`, nhánh evaluation)

| Ca | Kết quả Semantic và nguyên nhân quan sát được |
| --- | --- |
| AR02_23, AR02_34 | Tạo đúng plan sau khi Keyword không tạo được. AR02_23 khớp dù top-K thiếu tài liệu metric attributed revenue. |
| AR02_35 | Hồi quy. Context có `metric.reconciled_revenue` nhưng classifier trả `unsupported` cho diễn giải nghiệp vụ. |
| AR02_09 | Classifier từ chối một so sánh hợp lệ. Có use case so sánh, thiếu tài liệu attributed revenue trong top-K. |
| AR02_18 | Classifier hỏi kỳ đối chiếu cho UC03, dù đã có use case và cả hai tài liệu ROAS. |
| AR02_31 | Classifier hỏi chọn loại ROAS dù context đã có cả hai metric và use case UC03. |
| AR02_33 | Classifier từ chối diễn giải Reconciled ROAS. Context thiếu cả tài liệu metric và use case so sánh. |
| AR02_38 | Hỏi đúng kỳ đối chiếu còn thiếu. Output bỏ intent, metric và kỳ chính đã biết. |
| AR02_39 | Trả `unsupported` thay cho clarification đối với điều kiện kênh mâu thuẫn. |
| AR02_48 | Semantic tạo plan xếp hạng. Nhãn AR02 vẫn đánh dấu ngoài phạm vi. Keyword gặp lỗi schema như trên. |

Các ca thiếu tài liệu trong top-K là quan sát theo trace, chưa có relevance labels để kết luận về recall. Validation vẫn xử lý xung đột `period_hint` ở AR02_40. Builder vẫn chặn AR02_50 vì khoảng ngày vượt bucket tháng. Validator chấp nhận toàn bộ các plan đã được kiểm tra ở cả ba lượt.

### Evidence qua API

Cả bốn ticket nhận HTTP 200 và trace `requested_mode=semantic`, `effective_mode=semantic`. Ba QueryPlan hợp lệ ở `awaiting_approval`, ticket tương ứng ở `awaiting_plan_approval`. Manager gọi endpoint đọc plan nhận HTTP 403.

| Ca | Kết quả ticket | Context | Document đứng đầu |
| --- | --- | ---: | --- |
| UC03 tiếng Việt | `awaiting_plan_approval` | 2.245 byte | `use_case.uc03`, 0,643 |
| UC03 tiếng Anh | `awaiting_plan_approval` | 2.064 byte | `use_case.uc03`, 0,517 |
| So sánh doanh thu bằng diễn đạt tiếng Việt | `awaiting_plan_approval` | 1.778 byte | `metric.reconciled_revenue`, 0,536 |
| Câu tiếng Anh gián tiếp về dashboard và Sales | `unsupported` | 1.943 byte | `domain.marketing`, 0,395 |

Ở ca cuối, `use_case.uc03` đứng thứ tư với cosine 0,370. Context áp dụng thành công, nhưng luồng live không tạo plan cho cách diễn đạt này. Response, QueryPlan và trace API (`ar08_live_api.json`, nhánh evaluation)

Regression **904 passed, 4 skipped**. Ba ca PostgreSQL Marketing thiếu kết nối reader và một ca repository thiếu `TICKET_DB_URL`.

- Raw OFF (`ar08_off.json`, nhánh evaluation) · Raw Keyword (`ar08_keyword.json`, nhánh evaluation) · Raw Semantic (`ar08_semantic.json`, nhánh evaluation)
- Keyword so với Semantic (`ar08_keyword_vs_semantic.json`, nhánh evaluation) · OFF so với Semantic (`ar08_off_vs_semantic.json`, nhánh evaluation)

## AR09 — Hướng đánh giá Hybrid Retrieval

Gắn nhãn relevance trên tập development để đo độ phủ của từng backend. Đánh giá hợp nhất thứ hạng với cùng bộ lọc quyền và context budget. Theo dõi riêng khả năng lấy cả tài liệu metric lẫn use case, các ca cả hai backend cùng bỏ sót và phần latency tăng thêm. Giữ nguyên held-out và chạy nhiều cặp benchmark với thứ tự chế độ luân phiên trước khi đổi mặc định.
