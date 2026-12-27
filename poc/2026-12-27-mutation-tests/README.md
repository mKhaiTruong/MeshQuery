# POC: làm hỏng code để thử test (mutation testing)

- **Câu hỏi**: hơn 4.000 test đều xanh, nhưng nếu code sai đi một chỗ nhỏ thì test có kêu không?
- **Cách làm**: sửa 1 chỗ (`==` → `!=`, `and` → `or`, `n` → `n + 1`, `return x` → `return None`…), chạy lại test của file đó, đếm số lần
  test không kêu. `mutmut` cần `fork` nên không chạy trên Windows → tool nhỏ `mutate.py` vá `__code__` trong bộ nhớ, không ghi vào `src/`.
- **Phạm vi**: 5 file mới nhất của `src/`: `typed_answers`, `ticket_reuse`, `ask_back_buttons`, `refusals`, `metrics_export`.
- **GO (giữ tool, đưa vào `scripts/`)**: cả 5 file xong trong ≤ 90 giây, **và** trong các chỗ test không kêu có ≥ 3 chỗ Manager / Analyst sẽ thấy sai
  thật (không phải sửa mà kết quả vẫn y như cũ); mỗi chỗ đó có test mới bắt được.
- **NO-GO**: < 3 chỗ → test hiện tại đủ tốt, ghi số rồi thôi.
- **Ngân sách**: $0.

_Viết trước khi chạy, 2026-12-27._

## Kết quả (2026-12-27, $0): ❌ NO-GO cho tool

- **Quá chậm**: lượt đầu (mỗi file chỉ chạy test riêng của nó) 102 giây cho 4 file; bản chạy đúng mọi test có gọi tới hàm: **170 giây chỉ cho 1 file**. Ngưỡng là 90 giây cho cả 5.
- **Số "test có kêu" chưa tin được**: 10 test (`test_metrics`, `test_question_frames`, `test_idempotency`, `test_delete_ticket`) dùng bộ đếm / bộ nhớ chung của app nên chạy lại nhiều lần trong 1 process là đỏ dù code lành. Tool tự phát hiện và từ chối báo số.
- **Danh sách còn giữ** (`survivors_round1.txt`, 74 chỗ của `typed_answers`, `ticket_reuse`, `metrics_export`) là của lượt đầu, chỉ chạy test riêng của từng file nên có thể tính dư: test ở file khác biết đâu bắt được. Chưa phân loại chỗ nào người dùng thấy sai thật.
- Danh sách của `ask_back_buttons` ở lượt sau (chạy đủ test) **bị mất**: lệnh chép log hỏng mà không báo.
- Muốn làm lại: mỗi chỗ hỏng 1 process sạch trên máy có `fork` (Linux / CI, `mutmut` có sẵn), hoặc cho 4 file test kia tự dọn bộ nhớ chung.
