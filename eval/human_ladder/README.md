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
| App nên: `ready` / hỏi lại / từ chối | 6 / 11 / 23 (Q10 `ready` + `warning: period_cap`; Q03 sửa → hỏi lại vì Q3/2026 có tháng 7 ngoài dữ liệu) |
| Vào bộ đo RAG-SQL (có SQL chuẩn) | **24** (+ Q13 có SQL làm số tham chiếu), trong đó 4 cần cả 2 DB (RAG-SQL 1 lượt không làm được → chỗ cho ReAct) |

Kết quả chuẩn: `expected_v1.json` = 25 SQL chuẩn (Postgres) chạy trên seed qua DuckDB + sqlglot, $0:
```bash
python eval/human_ladder/build_expected.py --run-name expected_v1 --note "..."
```
`tests/test_human_ladder.py` đỏ khi sửa SQL mà quên chạy lại lệnh trên, hoặc nhãn lệch bộ câu.
Khuê chốt 2026-12-21: Q01 PASS chỉ khi 1 dòng / kênh (app hôm nay FAIL: template group theo chiến dịch) · Q10 trả 12 tuần đầy đủ gần nhất + warning (app hôm nay hỏi lại) · Q13 `ready` = `reconciled_revenue` tổng (seed T10 mọi đơn đều ghi công nên bằng doanh thu thuần) · Q31 hỏi lại, chuẩn theo sales. Q01 / Q10 là `expect` đi trước app → IDEAS "Mở rộng SQL pool" và "Warning mềm".
## Chạy bằng act_eval (`ladder_v1.yaml`, 160 câu)

```bash
python eval/human_ladder/build_dataset.py      # dựng lại sau khi sửa nhãn / câu (test đỏ nếu quên)
python eval/ar12/act_eval.py run --dataset eval/human_ladder/ladder_v1.yaml --mode echo --repeats 1 --workers 4 \
    --output eval/human_ladder/results/echo_ladder_v1.json
```
Luật dựng: intent `ready` mà câu không có năm → `needs_clarification` (`derived: missing_year`, 10 câu); bậc khác giữ
nhãn của intent. Q01 (`beyond_template`) mang plan giả → luôn FAIL tới khi có template. Q10 có plan thật từ 2026-12-27 (12 tuần gần nhất + `asked_range`): echo 152/160.

**Live @ee29e1b (AI thật, 2 lượt, 2026-12-27): 114/160 (71%)**, 1 câu ra kế hoạch khi lẽ ra phải từ chối → chưa đạt H7. Phân loại câu rớt: `poc/2026-12-27-ladder-live/`.
**Từ 2026-12-27 bộ này là đề luyện**: luật `out_of_scope` viết sau khi đọc các câu rớt (114 → 144/160, `poc/2026-12-27-out-of-scope/`). Muốn đo H7 phải có bộ mới.

**Echo @ladder_v1 ($0): 147/160.** 13 FAIL:
| Câu | App làm | Loại |
|---|---|---|
| Q01 ×4 | từ chối ("từng kênh" = tách số theo kênh, contract không có) / bậc `voi` hỏi kỳ | đi trước app (đúng dự kiến) |
| Q10 `lich_su` | **plan theo THÁNG** dù hỏi theo tuần: `TicketCreate.grain` mặc định `month` đè cách đọc của LLM | 🐛 bug thật |
| Q10 `gon` | từ chối | đi trước app |
| Q13 / Q25 `lich_su` + `gon` | hỏi "quy gán hay đối soát?": từ vựng chưa nhận "doanh thu thuần" = đối soát | 🟡 |
| Q26 `gon` | hỏi "ROAS nào?": chưa nhận "roas thật" = ROAS đối soát | 🟡 |
| Q27 `voi`, Q37 `tat` | từ chối câu siêu ngắn (nhãn: hỏi lại) | cần xem lại nhãn hoặc app |
