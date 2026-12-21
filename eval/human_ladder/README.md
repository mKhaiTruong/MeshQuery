# Thang người thật (human ladder)

40 ý hỏi × 4 bậc gõ = 160 câu (`questions_v1.yaml`). Bậc theo cách Khuê tự quan sát mình gõ:
**lịch sự → bỏ chữ thừa, chen tiếng Anh → siêu tắt → gõ vội** (sai chính tả, lỗi Unikey như `keng6` / `nhaats`, `t10.2026`).

Khác `eval/variants/`: bench đó sinh biến thể **bằng code** từ câu AR12 / HO1, và cố ý không có typo hay
chèn tiếng Anh. Ở đây là **ý hỏi mới** (phần lớn app chưa hỗ trợ) + đúng mấy kiểu nhiễu đó.

`source`: `khue` = viết tay, `claude_mimic` = Claude bắt chước theo mẫu của Khuê. So kết quả 2 nhóm để biết
bản bắt chước có giống người thật không (nếu app làm tốt hẳn trên `claude_mimic` → bản bắt chước quá "sạch").

Dùng cho 2 việc:
1. Câu template làm được → **held-out mới** (H7 trong `GO_LIVE.md`).
2. Câu template không làm được → bộ đo **RAG-SQL** (baseline một lượt, rồi ReAct): SQL chuẩn + kết quả chuẩn,
   metric = execution accuracy.

Chưa gắn nhãn kỳ vọng: bước sau, Khuê duyệt.

## Nhãn v1 (`labels_v1.yaml`, NHÁP của Claude 2026-12-21, chờ Khuê duyệt)

| | Số ý hỏi |
|---|---|
| Template làm được / gần được / không | 7 / 2 / 31 |
| App nên: `ready` / hỏi lại / từ chối | 5 / 11 / 24 |
| Vào bộ đo RAG-SQL (có SQL chuẩn) | **25**, trong đó 4 cần cả 2 DB (RAG-SQL 1 lượt không làm được → chỗ cho ReAct) |

Kết quả chuẩn: `expected_v1.json` = 25 SQL chuẩn (Postgres) chạy trên seed qua DuckDB + sqlglot, $0:
```bash
python eval/human_ladder/build_expected.py --run-name expected_v1 --note "..."
```
`tests/test_human_ladder.py` đỏ khi sửa SQL mà quên chạy lại lệnh trên, hoặc nhãn lệch bộ câu.
Cần Khuê chốt riêng: Q01 / Q10 (`partial`), Q13 (doanh thu thuần toàn bộ đơn = ngoài phạm vi?), Q31 (ghi công theo marketing hay sales).
Còn thiếu: tự tính `needs_clarification` cho bản rút gọn bỏ năm / kỳ, và nối vào `act_eval` để chạy.
