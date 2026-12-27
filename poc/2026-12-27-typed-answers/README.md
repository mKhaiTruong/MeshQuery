# POC: gõ tay câu trả lời cũng đi tiếp như bấm nút

- **Vấn đề** (đo ở `poc/2026-12-27-messy-answers/`): app hỏi "ROAS đối soát hay ROAS báo cáo?", Manager gõ "đối soát" → app hỏi lại y câu cũ. 13 cuộc trả lời rõ ràng chỉ 3 cuộc ra kế hoạch.
- **Giả thuyết**: app biết mình vừa đưa ra những nút nào. Câu gõ tay chỉ nói đúng 1 nút (cộng từ đệm "đi", "nhé", "cái … ấy", tên kênh, kỳ) → code coi như đã bấm nút đó. Không gọi thêm AI.
- **Bộ đo mới**, viết trước khi code: `answers.yaml` (đọc 1 câu trả lời, $0) + `talks.yaml` (cả cuộc hỏi đáp, AI thật, 2 lượt).
- **Baseline**: code @ee29e1b.
- **GO**: đọc nhầm nút **0** · đọc được ≥ 80% câu trả lời rõ ràng · cả cuộc: ≥ 85% ra đúng kế hoạch, **0** kế hoạch trái ý hoặc tự đoán · bộ cũ `messy-answers` vẫn 0 trái ý · AR12, HO1, tuần, kênh không đổi.
- **NO-GO**: có 1 lần đọc nhầm nút hoặc 1 kế hoạch trái ý mà baseline không có.
- **Ngân sách**: ≤ $0.35.
- **Không làm ở đây**: đổi ý giữa chừng ("à thôi tháng 11 đi").

_Viết trước khi code, 2026-12-27._

## Kết quả (2026-12-27, AI thật, 2 lượt): ✅ GO

| | Trước (@ee29e1b) | Sau | Ngưỡng |
|---|---|---|---|
| Trả lời rõ ràng → ra đúng kế hoạch (14 cuộc) | 3 (21%) | **13 (93%)** | ≥ 85% ✅ |
| Kế hoạch trái ý hoặc tự đoán (21 cuộc, 7 cuộc bẫy) | 0 | **0** | 0 ✅ |
| Đọc 1 câu trả lời (`answers.yaml`, $0): đọc được / đọc nhầm | | **29 / 29** · **0 / 57** | ≥ 80% · 0 ✅ |
| Bộ cũ `messy-answers`: ra đúng / trái ý | 3 / 13 · 0 | **7 / 13 · 0** | 0 trái ý ✅ |
| AR12 · HO1 · tuần · kênh · tiêu tiền · campaign (phát lại) | 107 · 105 + K76 lúc được lúc không · 15 · 20 + 20 · 23 + A06 lúc được lúc không · 19 | y hệt | không đổi ✅ |

- Bắn thêm 749 câu có sẵn trong các bộ eval × 7 bộ nút: nhận 30 lần, đọc từng dòng đều đúng.
- Cuộc duy nhất chưa được: hỏi "**top** chiến dịch…" rồi trả lời "7 thằng **thấp** nhất". Hai chữ ngược nhau nên app hỏi lại, an toàn.
- UI thật (gõ phím, bấm chuột): "doi soat" → Gate 1 → báo cáo ROAS đối soát tháng 9/2026 = 2,91; tính lại từ bảng gốc bằng SQL viết riêng: 2,9143. "ừ" cho câu "Ý bạn là…" cũng đi tiếp. "đối soát là gì" vẫn bị hỏi lại.
- **Thước đo từng sai 1 lần**: script đọc suy luận của Planner ở lượt trước nên chấm "ừ" là trái ý. Đã đổi sang đọc kế hoạch qua API như Analyst thấy, ngưỡng giữ nguyên.

Code: `src/agents/typed_answers.py`. Chạy lại $0: `read.py`; `../2026-12-27-messy-answers/talk.py --talks talks.yaml --llm-cache replay --out …` rồi `--show`.

Đổi kỳ giữa chừng ("à thôi tháng 11 đi" sau khi hỏi tháng 10): làm sau đó ở `poc/2026-12-27-changed-period/`.
