# Agentic RAG Final Integration

Ngày đánh giá 02/12/2026 (Asia/Bangkok). Nhánh tích hợp dựa trên `develop@5c6964a` sau PR #72 và #73. Phạm vi thay đổi là evaluator, test evaluator và evidence.

## Quyết định từ AR07–AR10

- AR07 ghi nhận Keyword cải thiện Plan Exact Match từ 6/18 lên 13/18 và Overall PASS từ 12/26 lên 18/26 so với RAG OFF. [Báo cáo AR07](ar07_report.md)
- Semantic đạt 13/18 Plan Exact Match so với 12/18 của Keyword trong lượt AR08, với p50 tăng khoảng 831 ms. Hybrid và Keyword cùng đạt 13/18 trong AR09, với p50 của Hybrid cao hơn khoảng 602 ms. Hai thử nghiệm chưa chứng minh lợi thế ổn định so với Keyword. [Báo cáo AR08](ar08_report.md) · [Báo cáo AR09](ar09_report.md)
- Agentic Retrieval Loop PASS kỹ thuật qua unit/integration nhưng FAIL live. Overall PASS giảm từ 18/26 xuống 14/26. Trong 26 lượt held-out bật Loop, không có lookup bổ sung, tài liệu mới hoặc re-analysis. [Báo cáo AR10](ar10_report.md)

Các kết quả lịch sử giải thích quyết định giữ Semantic Business Retrieval, Local Vector Store, Hybrid và Agentic Loop trên nhánh evaluation. Các lệnh tái chạy trong báo cáo lịch sử dùng runtime của nhánh đó tại thời điểm đánh giá. PR giữ bốn báo cáo chính. Raw evidence lịch sử và các thử nghiệm development nằm trên `feature/agentic-rag-evaluation@0eade23`. Ví dụ, xem raw AR10 bằng `git show 0eade23:eval/results/ar10_held_out_on.json`.

## Phương pháp EXP01–EXP04

| Cấu hình | `PLANNER_RAG_ENABLED` | `PLANNER_RAG_EXAMPLES` |
| --- | ---: | ---: |
| EXP01 | 0 | 0 |
| EXP02 | 1 | 0 |
| EXP03 | 0 | 1 |
| EXP04 | 1 | 1 |

Mỗi cấu hình gọi Planner và Plan Builder hiện có trên cùng 26 câu AR02 held-out, cùng thứ tự, nhãn và Knowledge Scope Manager có quyền Marketing và Sales. Bank Example RAG không trùng ID hoặc câu hỏi nguyên văn với 26 ca này. Plan Builder dùng guard SELECT-only với estimate giả lập. Kiểm thử ticket, clarification và approval gates thuộc regression.

Overall PASS yêu cầu khớp trạng thái Planner, trạng thái Builder, các trường có nhãn và việc có hay không có expected plan. Plan Exact Match chấm 18 ca có expected plan. Intent, Metric, Domain, Period và Filter chấm từng nhóm nhãn. Clarification Accuracy chấm có yêu cầu làm rõ hay không trên đủ 26 ca. Lỗi kỹ thuật tính sai trong mẫu số áp dụng. Latency gồm Planner và Plan Builder, cộng chi phí khởi tạo bank trong lượt đầu của mỗi tiến trình bật Example RAG. Token do callback ghi nhận là token classifier, gồm retry và context được đưa vào prompt. Client embedding của Example RAG không cung cấp usage cho callback này.

Chạy PowerShell từ thư mục gốc repo. Cần Python trong `.venv`, `OPENAI_API_KEY` trong `.env` hoặc biến môi trường, và kết nối đến OpenAI. Mỗi cấu hình gọi provider trên 26 câu, có thể phát sinh chi phí API. Đầu ra lưu trong thư mục tạm mới để mỗi lần chạy giữ riêng kết quả.

```powershell
$out = Join-Path $env:TEMP ("p168-rag-" + [guid]::NewGuid().ToString("N"))
foreach ($exp in @("EXP01", "EXP02", "EXP03", "EXP04")) {
    .venv/Scripts/python.exe -m eval.run_planner_rag run --split held_out --experiment $exp --output (Join-Path $out "$exp.json")
    if ($LASTEXITCODE -ne 0) { throw "$exp gặp lỗi. Xem log và đầu ra tại $out" }
}
.venv/Scripts/python.exe -m eval.run_planner_rag compare --baseline (Join-Path $out "EXP02.json") --candidate (Join-Path $out "EXP04.json") --output (Join-Path $out "EXP02-vs-EXP04.json")
Write-Output $out
```

## Kết quả live

Bốn lượt dùng `gpt-4o-mini`. Mỗi lượt hoàn tất 26/26 ca, có đủ token usage classifier, 0 lỗi kỹ thuật và 0 tài liệu Business RAG trái scope. Keyword áp dụng context ở 26/26 ca của cả EXP02 và EXP04.

| Chỉ số | EXP01 | EXP02 | EXP03 | EXP04 |
| --- | ---: | ---: | ---: | ---: |
| Overall PASS | 14/26 | 21/26 | 19/26 | 24/26 |
| Plan Exact Match | 8/18 | 15/18 | 14/18 | 18/18 |
| Planner Intent Accuracy | 10/20 | 16/20 | 15/20 | 19/20 |
| Planner Metric Accuracy | 10/20 | 16/20 | 15/20 | 19/20 |
| Planner Domain Accuracy | 10/20 | 16/20 | 15/20 | 19/20 |
| Planner Period Accuracy | 9/20 | 16/20 | 15/20 | 19/20 |
| Planner Filter Accuracy | 10/20 | 16/20 | 15/20 | 19/20 |
| Planner Clarification Accuracy | 20/26 | 23/26 | 22/26 | 26/26 |
| Latency p50 / p95 (ms) | 1.650 / 3.045 | 2.810 / 8.703 | 2.929 / 11.283 | 3.078 / 7.640 |
| Tổng token classifier | 103.664 | 120.633 | 117.388 | 134.097 |

[Raw EXP01](ar_final_exp01.json) · [Raw EXP02](ar_final_exp02.json) · [Raw EXP03](ar_final_exp03.json) · [Raw EXP04](ar_final_exp04.json)

**Khuyến nghị EXP04 làm mặc định trong một quyết định triển khai riêng.** So với EXP02, EXP04 sửa thêm 3 ca, không có ca đang đúng chuyển sai, tăng khoảng 268 ms p50 và 11,2% token classifier. EXP04 còn sai AR02_38 vì thiếu các trường đã biết khi hỏi lại, và AR02_48 vì tạo plan ranking mà nhãn lịch sử đánh dấu ngoài phạm vi. Mỗi cấu hình chỉ chạy một lượt nên p95 có thể dao động. Giá trị mặc định của runtime giữ nguyên trong tích hợp này.

## Regression

`python -m pytest -q -rs -p no:cacheprovider` đạt **1.078 passed, 4 skipped**. Suite bao phủ Knowledge Scope, Business RAG OFF/ON, Example RAG OFF/ON, tạo ticket, clarification và quyền Analyst ở Gate 1/Gate 2. Cả bốn ca skip thuộc PostgreSQL ticket repository vì thiếu `TICKET_DB_URL`. Ruff pass đối với ba file Python thay đổi.

AR02 đã được dùng trong các lượt đánh giá trước. Mỗi cấu hình trong đợt này có một lượt provider. Giữ nguyên ground truth, kể cả AR02_48 có nhãn từ trước khi runtime hỗ trợ ranking. AR11 unseen nằm ngoài đợt chạy.
