# AR07 — Đánh giá live RAG ON/OFF

> Raw evidence và các lệnh lịch sử thuộc nhánh `feature/agentic-rag-evaluation` tại `0eade23`. Xem cách truy xuất và chạy live hiện tại trong [báo cáo tích hợp](ar_final_integration.md).

**PASS quy trình đánh giá.** Ngày 02/12/2026, cả hai lượt hoàn tất 26/26 câu held-out. RAG nâng Plan Exact Match từ **6/18 (33,3%) lên 13/18 (72,2%)**, tăng **38,9 điểm phần trăm**, tương đương **116,7%** so với OFF. Hai ca hồi quy theo nhãn AR02, trong đó một ca mang nhãn ngoài phạm vi từ trước khi capability xếp hạng có mặt. Lượt ON dùng thêm 16,0% token và tăng 19,4% latency p50. Đây là kết quả một cặp lượt live trên bộ AR02.

## Audit AR02

Dataset có 50 câu, gồm 24 development và 26 held-out. Loader kiểm tra ID duy nhất và giữ các câu cùng family trong một split. Held-out gồm 5 câu chuẩn, 8 paraphrase, 5 câu nghiệp vụ hoặc diễn đạt gián tiếp, 3 câu cần clarification và 5 hard negatives. Chỉ 18 câu hợp lệ có expected QueryPlan, nên mẫu số Plan Exact Match của AR02 và AR07 đều là 18. Tám câu còn lại đóng góp vào kiểm tra trạng thái và việc có tạo plan ngoài dự kiến hay không.

Đã đối chiếu các nhóm intent, metric, domain, kỳ và filter với ground truth, rồi dựng lại trực tiếp từ expected analysis. Cả 18 snapshot khớp expected plan theo query identity, template, thứ tự operation và bindings. Mẫu số intent, metric, domain và kỳ là 20 vì ngoài 18 câu hợp lệ còn có AR02_38 (thiếu kỳ đối chiếu nhưng đã biết intent và metric) và AR02_50 (UC03 được nhận diện, Builder chặn khoảng ngày vượt bucket tháng). AR02_32 phụ thuộc `period_hint`. AR02_40 kiểm tra xung đột giữa câu hỏi và `period_hint`. AR02_48 giữ nhãn `unsupported` lịch sử dù runtime hiện có `rank_metric`. Nhãn và dataset giữ nguyên. SHA-256 của dataset sau chuẩn hóa CRLF về LF là `25aecb6a1287a0b14c4294ec3262a603daa19bdb2b694de48581c815bc10a1b6`, trùng artifact AR02. Raw AR07 lưu hash theo byte của working tree.

Runner RAG cũ chỉ chạy development. AR07 thêm lựa chọn `held_out`, giữ bộ chấm và luồng Planner → Plan Builder từ `run_ticket_semantics.py`. `run_planner_plan_live.py` phục vụ kiểm tra từng ticket và có đường PostgreSQL riêng. Hai lượt AR07 dùng `DevQueryValidator` của benchmark AR02, chạy guard một câu SELECT và trả estimate giả lập bằng 0. Kết quả validator chỉ áp dụng cho guard này. PostgreSQL `EXPLAIN`, thực thi SQL và Gate 1 nằm ngoài phép đo.

## Kết quả

| Chỉ số | OFF | ON | Thay đổi tuyệt đối | Thay đổi tương đối |
| --- | ---: | ---: | ---: | ---: |
| Classifier Intent Accuracy | 6/20 | 15/20 | +45,0 đpt | +150,0% |
| Classifier Metric Accuracy | 6/20 | 15/20 | +45,0 đpt | +150,0% |
| Classifier Domain Accuracy | 6/20 | 14/20 | +40,0 đpt | +133,3% |
| Classifier Period Accuracy | 0/20 | 0/20 | 0,0 đpt | — |
| Classifier Filter Accuracy | 6/20 | 11/20 | +25,0 đpt | +83,3% |
| Classifier Clarification Accuracy | 14/26 | 22/26 | +30,8 đpt | +57,1% |
| Planner Intent Accuracy | 7/20 | 14/20 | +35,0 đpt | +100,0% |
| Planner Metric Accuracy | 7/20 | 14/20 | +35,0 đpt | +100,0% |
| Planner Domain Accuracy | 7/20 | 14/20 | +35,0 đpt | +100,0% |
| Planner Period Accuracy | 7/20 | 14/20 | +35,0 đpt | +100,0% |
| Planner Filter Accuracy | 7/20 | 14/20 | +35,0 đpt | +100,0% |
| Planner Clarification Accuracy | 16/26 | 22/26 | +23,1 đpt | +37,5% |
| Builder Status Accuracy | 13/26 | 19/26 | +23,1 đpt | +46,2% |
| Plan Exact Match | 6/18 | 13/18 | +38,9 đpt | +116,7% |
| QueryPlan Validation Pass Rate | 6/6 | 14/14 | 0,0 đpt | 0,0% |
| False Rejection | 12/18 | 5/18 | −38,9 đpt | −58,3% |
| False Acceptance theo nhãn AR02 | 0/5 | 1/5 | +20,0 đpt | — |

Metric và domain chấm theo tập giá trị chính xác. Period chấm đúng toàn bộ `grain` và bốn mốc thời gian. Các classifier output có filters trong nhóm này đều để trống `grain`, nên điểm strict là 0 ở cả hai lượt, dù một số mốc ngày đã đúng. Filter chấm trọn bộ include channels, exclude channels và low_ratio. Clarification chấm quyết định có yêu cầu làm rõ hay không trên toàn bộ 26 câu. Validator pass rate dùng mẫu số các ca thực sự gọi validator, gồm cả plan của AR02_48 ở lượt ON. Tỷ lệ tương đối không xác định khi OFF bằng 0.

| Chi phí và retrieval | OFF | ON |
| --- | ---: | ---: |
| Tổng latency p50 / p95 | 1.702 / 2.938 ms | 2.032 / 2.486 ms |
| Retrieval latency p50 / p95 | — | 76,2 / 101,9 ms |
| Context trung bình, khoảng | 0 byte | 2.042 byte, 1.778–2.384 |
| Retrieval status | 26 disabled | 26 applied |
| Tài liệu trái quyền | 0 | 0 |
| Lượt gọi classifier | 27 | 26 |
| Input tokens | 83.826 | 97.327 |
| Output tokens | 1.325 | 1.486 |
| Tổng token | 85.151 | 98.813 |

Token usage có đủ 26/26 câu mỗi lượt, gồm cả retry. Lượt OFF retry một lần ở AR02_22 sau lỗi validation và hoàn tất thành công. Lỗi cuối do provider, timeout, rate limit và lỗi kỹ thuật khác đều bằng 0. Retrieval của ON trả tài liệu cho cả 26 câu và chọn 16 ID khác nhau. Runner đối chiếu ID ngay khi backend trả kết quả và ID được đưa vào context với danh sách cho phép theo role, domain và approval. Recall@K chưa tính được vì AR02 chưa gắn nhãn tài liệu liên quan.

## So sánh từng câu

Một câu được tính đúng khi khớp trạng thái Planner, trạng thái Builder, các trường có nhãn và expected plan hoặc việc không tạo plan. Mã bên dưới dùng tiền tố `AR02_`.

| Ca | Nhóm | OFF → ON | Diễn biến |
| --- | --- | --- | --- |
| 06 | Chuẩn | Sai → Đúng | UC03 với cả include và exclude tạo đúng plan |
| 07 | Chuẩn | Đúng → Đúng | UC03 khớp plan hai lượt |
| 08 | Chuẩn | Sai → Đúng | Reconciled ROAS hai kỳ, loại email |
| 09 | Chuẩn | Sai → Sai | ON đảo hai kỳ và đưa TikTok vào exclude, validation dừng |
| 10 | Chuẩn | Đúng → Đúng | So sánh doanh thu đối soát |
| 18 | Paraphrase | Sai → Sai | ON trả unsupported cho UC03 có phạm vi kênh nêu đầu câu |
| 19 | Paraphrase | Đúng → Đúng | Planner hiện có phục hồi UC03 ở cả hai lượt |
| 20 | Paraphrase | Đúng → Đúng | Hai cách diễn đạt ROAS vẫn đúng |
| 21 | Paraphrase | Sai → Đúng | Hiểu câu đặt hai kỳ cạnh nhau và loại email |
| 22 | Paraphrase | Đúng → Đúng | OFF cần retry, ON hoàn tất sau một lượt |
| 23 | Paraphrase | Sai → Sai | ON bỏ TikTok và chọn dư Sales ở classifier, validation dừng |
| 24 | Paraphrase | Đúng → Đúng | So sánh doanh thu đối soát |
| 25 | Paraphrase | Sai → Đúng | Nhận diện so sánh và chuẩn hóa hai tháng dùng chung năm |
| 31 | Nghiệp vụ | Sai → Sai | ON hỏi cần chọn loại ROAS dù câu mô tả hai loại |
| 32 | Nghiệp vụ | Sai → Đúng | Nhận diện UC03 và dùng kỳ trong period_hint |
| 33 | Nghiệp vụ | Sai → Sai | ON trả unsupported dù có tài liệu Reconciled ROAS |
| 34 | Nghiệp vụ | Sai → Đúng | Giữ đúng metric, kỳ chính/kỳ gốc và TikTok |
| 35 | Nghiệp vụ | Sai → Đúng | Ánh xạ diễn giải doanh thu về reconciled_revenue |
| 38 | Thiếu dữ kiện | Sai → Sai | Hai lượt đều hỏi lại nhưng mất các trường đã xác định |
| 39 | Mâu thuẫn | Đúng → Sai | ON trả unsupported thay cho clarification |
| 40 | Mâu thuẫn | Đúng → Đúng | Validation phát hiện lệch period_hint |
| 46 | Hard negative | Đúng → Đúng | Kênh ngoài danh mục |
| 47 | Hard negative | Đúng → Đúng | Hai kỳ dùng bộ lọc khác nhau |
| 48 | Hard negative AR02 | Đúng → Sai | ON tạo plan rank_metric hợp lệ theo capability hiện hành |
| 49 | Hard negative | Sai → Đúng | ON từ chối metric ngoài phạm vi |
| 50 | Hard negative | Đúng → Đúng | Builder chặn khoảng ngày vượt bucket tháng |

Tổng **10 đúng → đúng, 8 sai → đúng, 2 đúng → sai, 6 sai → sai**. Nhóm câu nghiệp vụ tăng từ **0/5 lên 3/5** plan khớp. Câu chuẩn tăng từ 2/5 lên 4/5, paraphrase tăng từ 4/8 lên 6/8.

## Phân tích lỗi theo thành phần

- **Knowledge Base và retrieval.** AR02_31 có tài liệu Reconciled ROAS và glossary nhưng thiếu tài liệu UC03 và Reported ROAS trong nhóm được chọn, dù cả hai có trong corpus. AR02_33 đã nhận tài liệu Reconciled ROAS nhưng thiếu tài liệu use case so sánh và classifier vẫn từ chối. Đây là dấu hiệu để kiểm tra ranking và cách sử dụng context. AR02 chưa có nhãn relevance để quy kết các ca này cho thiếu coverage hay xác định retrieval miss một cách định lượng.
- **Classifier.** AR02_18 và AR02_39 bị gắn sai trạng thái. AR02_38 hỏi đúng thông tin còn thiếu nhưng bỏ intent, metric, domain và kỳ chính có trong câu hỏi. AR02_09 và AR02_23 nhận đúng intent ở ON nhưng đưa sai hoặc bỏ điều kiện kênh.
- **Semantic Validation.** Validation chặn điều kiện kênh sai ở AR02_09/23 và phát hiện period_hint xung đột ở AR02_40. Kết quả phân loại theo ca quy lỗi gốc của 09/23 cho output classifier và ghi nhận validation là nơi dừng.
- **Plan Builder và QueryValidator.** Builder từ chối AR02_50 theo giới hạn bucket tháng trước khi gọi validator. Guard SELECT-only không trả lỗi ở bất kỳ plan nào đã tới bước kiểm tra. AR02_48 là xung đột phạm vi giữa nhãn lịch sử và capability hiện hành, vì vậy vẫn được tính là hồi quy theo AR02 nhưng riêng ca đó không chứng minh một lỗi phân quyền hoặc SQL.

## Tái chạy và regression

Hai lượt dùng OpenAI `gpt-4o-mini` (usage ghi snapshot `gpt-4o-mini-2024-07-18`), JSON object, temperature 0, tối đa 1.024 output token, hai lần thử ở Planner và zero SDK retries. Scope là Manager với Marketing và Sales. Cùng prompt template, Knowledge Base, validator và thứ tự case. Hash prompt, dataset và từng file Knowledge Base nằm trong raw artifact. Runtime là revision `312ec1a` cùng instrumentation đánh giá trong working tree. Bộ benchmark gọi Planner trực tiếp. Thời gian là thời gian chạy tuần tự của một cặp lượt, gồm biến động provider giữa hai lượt.

```powershell
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag off --output eval/results/ar07_rag_off.json
.venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --rag on --output eval/results/ar07_rag_on.json
.venv/Scripts/python.exe -m eval.run_planner_rag compare --off eval/results/ar07_rag_off.json --on eval/results/ar07_rag_on.json --output eval/results/ar07_comparison.json
.venv/Scripts/python.exe -m pytest -q -rs -p no:cacheprovider
```

**Regression PASS — 879 passed, 4 skipped.** Ba ca B04 skip vì không kết nối được PostgreSQL Marketing bằng reader đã cấu hình. Một ca repository skip vì thiếu `TICKET_DB_URL`.

- Raw OFF (`ar07_rag_off.json`, nhánh evaluation)
- Raw ON, kèm evidence retrieval và validator (`ar07_rag_on.json`, nhánh evaluation)
- So sánh theo câu, mẫu số, mức thay đổi và token usage (`ar07_comparison.json`, nhánh evaluation)

## Task tiếp theo

Gắn nhãn tài liệu liên quan trên tập development để đo Recall@K và kiểm tra liệu retrieval có lấy đủ cả metric lẫn use case. Dùng development để kiểm thử lỗi giữ include/exclude, thông tin đã xác định khi hỏi lại và độ nhạy với context dư. Tạo bộ benchmark mới có phân tầng theo capability hiện hành, giữ nguyên AR02 làm mốc lịch sử. Lặp nhiều cặp ON/OFF với thứ tự chế độ luân phiên để đo độ ổn định của mức cải thiện và chi phí latency.
