# Đọc "tháng 10 - 2026" như người thường đọc

> 2026-12-28 · Khuê gõ `chi phí quảng cáo tháng 10 - 2026`, app chờ 6,8 giây rồi hỏi "Did you mean: … tháng 10/2026?" · Trạng thái: ✅ GO

**Vì sao:** LLM đọc đúng ngay, nhưng phần code đọc kỳ chỉ biết vài dấu ngăn, tưởng câu thiếu năm nên lật câu trả lời của LLM thành câu hỏi lại. Đã hỏi lại thì cascade gọi thêm model lớn, thêm ~3 giây, và ra đúng câu hỏi cũ.

**Sửa:** (1) năm nằm cạnh tháng / quý / tuần thì dấu ngăn nào cũng là "/" (`question_aliases.py`), trừ khi sau nó là tiền hoặc số lượng; (2) câu "Ý bạn là: …" không gọi model lớn nữa (`planner.py`); (3) bỏ nút tháng trùng nghĩa với Yes (`web/lib/ask-back.ts`).

| Đo | Trước | Sau |
|---|---|---|
| 291 cách viết "tháng 10 năm 2026" (`probe.py`, ghép tổ hợp) | 68 | 290 |
| 15 dạng khác: quý, tuần, so sánh, khoảng | 2 | 13 |
| 15 bẫy ("tháng 10 - 20 triệu", "t9 - t10", "tháng 10 - 26/11/2026"…) | | không cái nào đổi nghĩa sai |
| AI thật, 10 câu (`live.py`) | | 10/10 |
| Lời gọi LLM khi phát lại HO1 | 430 | 407 |
| Câu Manager thấy, có / không gọi model lớn (456 lượt) | | giống hệt, trừ 2 lượt khác 1 gợi ý mà UI không hiện |
| AR12, HO1, tuần, kênh, tiêu tiền, campaign | | không câu nào đổi màu |

Còn hụt: `t10 nam 26` (không dấu, năm 2 số), `tháng 9, 10, 2026` (liệt kê, năm sau dấu phẩy) vẫn hỏi lại.
