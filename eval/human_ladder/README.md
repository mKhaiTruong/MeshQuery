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

## Nhãn v1 (`labels_v1.yaml`, nháp của Claude 2026-12-21; Q01 Q10 Q13 Q31 Khuê đã chốt, có `reviewed:`)

| | Số ý hỏi |
|---|---|
| Template làm được / gần được / không | 8 / 2 / 30 |
| App nên: `ready` / hỏi lại / từ chối | 7 / 10 / 23 (Q10 `ready` + `warning: period_cap`) |
| Vào bộ đo RAG-SQL (có SQL chuẩn) | **24** (+ Q13 có SQL làm số tham chiếu), trong đó 4 cần cả 2 DB (RAG-SQL 1 lượt không làm được → chỗ cho ReAct) |

Kết quả chuẩn: `expected_v1.json` = 25 SQL chuẩn (Postgres) chạy trên seed qua DuckDB + sqlglot, $0:
```bash
python eval/human_ladder/build_expected.py --run-name expected_v1 --note "..."
```
`tests/test_human_ladder.py` đỏ khi sửa SQL mà quên chạy lại lệnh trên, hoặc nhãn lệch bộ câu.
Khuê chốt 2026-12-21: Q01 PASS chỉ khi 1 dòng / kênh (app hôm nay FAIL: template group theo chiến dịch) · Q10 trả 12 tuần đầy đủ gần nhất + warning (app hôm nay hỏi lại) · Q13 `ready` = `reconciled_revenue` tổng (seed T10 mọi đơn đều ghi công nên bằng doanh thu thuần) · Q31 hỏi lại, chuẩn theo sales. Q01 / Q10 là `expect` đi trước app → IDEAS "Mở rộng SQL pool" và "Warning mềm".
Còn thiếu: tự tính `needs_clarification` cho bản rút gọn bỏ năm / kỳ, và nối vào `act_eval` để chạy.
