# AR11 v1 — held-out mới cho Gate 3 (issue #83)

## Bàn giao

- Dataset: [`planner_unseen_v1.yaml`](planner_unseen_v1.yaml), soạn ngày **04/12/2026**,
  đối chiếu API contract và capability của `develop@975bdf7` (đã có PR #79).
  Đã kiểm tra lại trên `develop@2295b51` sau khi #85/#86 merge; câu hỏi và nhãn
  không đổi theo kết quả chạy model.
- **30 câu**: 18 `ready`, 6 `needs_clarification`, 6 `unsupported`.
  Mỗi intent có 3 câu ready: UC03, compare_period, query_metric, rank_metric,
  filter_metric, trend_analysis. Mỗi case có `label_reason` để review nghiệp vụ.
- Trạng thái nhãn: **đề xuất, cần A/B review trước lần chạy thật**. Đã kiểm tra
  schema và expected plan offline; **chưa gọi Planner/provider để đo accuracy**.
- C bàn giao dataset, kiểm tra kỹ thuật và lệnh chạy. A/B chốt nhãn, cấu hình
  đo rồi chạy live. Không thay đổi Planner, prompt, Knowledge Base, seed hoặc
  bộ AR02 trong PR này. Tài liệu kiến trúc là phần việc ở branch khác.

## Cách chạy

Chạy tại thư mục gốc repo. Mặc định **chỉ kiểm tra nhãn/plan**, không gọi LLM,
embedding, DB hoặc hai Gate; không cần API key:

```powershell
.\.venv\Scripts\python.exe -m eval.run_planner_unseen
.\.venv\Scripts\python.exe -m pytest tests/test_planner_unseen_dataset.py -q
```

Kiểm tra xác nhận đủ schema, trạng thái, expected plan và ranh giới với dữ liệu
đã dùng. Expected được soạn theo contract, không lấy output LLM làm đáp án.
Việc builder dựng lại đúng expected plan chỉ kiểm tra tính tương thích kỹ thuật;
không chứng minh câu hỏi được model hiểu đúng hoặc nhãn đã được business owner duyệt.

Kết quả kiểm tra trên `2295b51` ngày 04/12: 9 test mới PASS; toàn bộ suite
**1316 passed, 17 skipped**. Các ca skip thuộc PostgreSQL chưa cấu hình/chưa bật
integration và validator thiếu `pglast`; không phải kết quả đo model.
Ruff hai file Python mới PASS. Không chạy live hoặc ghi điểm accuracy của AR11.

**A/B chạy đo thật** khi đã chốt phiên bản nhãn và cấu hình. Ví dụ dưới đây dùng
EXP04 (hai tầng RAG cùng bật); không thử nhiều cấu hình trên bộ này để chọn bản
có điểm cao nhất. Key được cấu hình local theo quy trình nhóm, không đưa vào dataset:

```powershell
$env:PLANNER_RAG_ENABLED = '1'
$env:PLANNER_RAG_EXAMPLES = '1'
$p168Ar11Output = Join-Path $env:TEMP 'p168-ar11/results.json'
.\.venv\Scripts\python.exe -m eval.run_planner_unseen --live --output $p168Ar11Output
```

`--live` gọi provider trả phí, gồm verifier thứ hai của `query_metric` và
embedding khi bật few-shot. Runner truyền knowledge scope Manager với hai domain,
dùng lại `run_case`, `load_cases`, `plan_snapshot`, `summarize` hiện có; không đổi
evaluator của B. Tất cả case chạy trong cùng một event loop.

Kết quả JSON ghi SHA-256 dataset, commit code, model, scope, hai cờ RAG,
thời điểm, kết quả từng case, lỗi kỹ thuật, latency và token usage do callback
provider báo. Token này không được coi là toàn bộ chi phí embedding. Giữ raw
evidence và ghi lại model/config ở lần đo; không commit key, không đưa output vào RAG.

Mã thoát 0 của live nghĩa là không có lỗi kỹ thuật được runner ghi nhận,
**không** có nghĩa toàn bộ câu hỏi đều trả lời đúng. Đọc `summary`, false acceptance,
false rejection và `cases`; không loại những ca sai khỏi báo cáo.

### Tương thích runner cũ

File dùng đúng format `version`, `expectations`, `cases` của
[`ticket_semantics.yaml`](ticket_semantics.yaml), thêm metadata và lý do nhãn.
Runner gốc vẫn đọc được bằng `--dataset`:

```powershell
.\.venv\Scripts\python.exe -m eval.run_ticket_semantics --dataset eval/datasets/planner_unseen_v1.yaml --split held_out --mode live --output $p168Ar11Output
```

Ưu tiên runner AR11 ở trên: CLI AR02 trực tiếp không truyền knowledge scope,
nên không tương đương phép đo Business RAG bật đầy đủ. `eval.run_planner_rag`
hiện cố định AR02, không tự chuyển sang AR11. Mock AR02 cũ cũng trả một schema
lặp lại nên chưa mô phỏng đúng hai schema classifier/verifier của `query_metric`
sau #79; không dùng điểm mock làm accuracy hoặc sửa nhãn để mock đạt 100%.

## Phạm vi nhãn và các điểm cần review

| ID | Nhóm | Điểm cần giữ đúng |
|---|---|---|
| 01–03 | UC03 | Bỏ kênh, chọn hai kênh, ngưỡng 60%, tuần ISO qua ranh giới tháng |
| 04–06 | So sánh kỳ | Target/base đúng thứ tự, Marketing-only hoặc Sales-only, tuần ISO |
| 07–09 | Query metric | QC thực chi, doanh thu quy gán theo campaign, Sales total trong attribution |
| 10–12 | Rank metric | Desc/asc, N rõ ràng; Sales ranking hiện đã được hỗ trợ |
| 13–15 | Filter metric | `gte 125000000 VND`, `lte 4.25 ratio`, `eq 250000000 VND` |
| 16–18 | Trend | 3–4 kỳ đầy đủ, liên tiếp; tháng cuối được bao gồm, `period_end` loại trừ |
| 19–24 | Cần hỏi lại | Thiếu năm/metric/N/ngưỡng/kỳ gốc, điều kiện hai cận |
| 25–30 | Ngoài phạm vi | Forecast, CPC, lọc từng đơn, ghi DB, doanh thu toàn công ty, giải thích nguyên nhân |

- Case 19 cố ý không có năm và `period_hint`: không suy năm từ ngày chạy.
- Case 23 coi "kỳ trước đó" là chưa xác định rõ kỳ gốc theo quy tắc kỳ explicit.
  A/B cần review quyết định này **trước khi đo**; nếu chính sách nghiệp vụ đã
  cho phép suy tháng trước, tạo phiên bản nhãn được review, không sửa sau khi xem điểm.
- Case 24 là khoảng hai cận: contract một threshold yêu cầu hỏi lại, không chọn tùy ý một cận.
- Case 12 không dùng nhãn negative lỗi thời của ranking trước khi INT-02 được bật.
- `ready` chỉ nói có thể dựng plan để Analyst duyệt, không hứa có dữ liệu DB,
  kết quả số đúng, đã vượt Gate 1/2 hoặc đã chạy production.
- Scorer AR02 đo riêng một số trường filter. Ranking, threshold, scope và
  dãy kỳ được so đầy đủ qua **plan_exact_match**, không gộp nhầm với metric accuracy.

## Giữ bộ đo độc lập

Không đưa câu, nhãn, expected plan hoặc kết quả AR11 vào
`src/agents/planner_examples.yaml`, `catalog/knowledge/` hoặc prompt. Không dùng
kết quả để chỉnh prompt/verifier/regex/RAG rồi tiếp tục gọi AR11 là unseen.
Nếu đã dùng để debug/tune, ghi rõ bộ đã bị sử dụng và tạo bộ mới cho lần nghiệm thu sau.

Test kiểm tra không trùng câu sau chuẩn hóa Unicode/hoa thường/dấu câu với AR02,
INT02.1 và few-shot; không xuất hiện nguyên câu hoặc ID AR11 trong Knowledge Base/prompt.
Đây là kiểm tra rò rỉ **nguyên văn**, không chứng minh độc lập ngữ nghĩa tuyệt đối.
Các intent/metric chung danh mục vẫn có khái niệm giống nhau; cần A/B review ca quá gần nhau.
Không tự thêm câu sang kho RAG sau khi review.

Dataset SHA-256 lúc bàn giao kỹ thuật:
`5d68a3c5b94b1dc238174d14443cbf3a9cfd8b1d10838ed45b0b352e84a0d733`.
Chốt phiên bản và hash trước khi chạy live; mọi sửa nhãn sau review phải ghi nhận
version/hash mới và lý do. Không sửa AR02 hoặc benchmark lịch sử để làm tăng điểm.
