# POC: Structured Outputs strict + enum cho output Planner

- **Giả thuyết**: Planner hay trả giá trị lạ (kênh / chỉ số / grain không có trong catalog) hoặc JSON sai schema, nên phải gọi lại; ép `json_schema` strict thì hết.
- **Bước 0 ($0)**: đếm trong bản ghi có sẵn (2 lần full @de0e49a = 426 câu-lượt, + kho `eval/.llm_cache`) bao nhiêu câu trả lời bị schema từ chối, vì sao.
- **Chạy tiếp khi**: từ 2% câu-lượt trở lên có lỗi loại này, hoặc có câu FAIL / FLAKY do nó.
- **NO-GO sớm**: dưới 2% và không câu nào rớt vì nó → không có bệnh để chữa, không tốn tiền đo tiếp.

_Ngưỡng viết trước khi đếm, 2026-12-27._

## Kết quả (2026-12-27, $0)

`count.py` trên các câu trả lời Planner đã ghi:

| model | câu trả lời | sai schema |
|---|---|---|
| gpt-4o-mini | 150 | 0 |
| gpt-4.1-mini | 116 | **6 (5%)** |
| tổng | 266 | 6 (2.3%) |

- Báo cáo full @de0e49a ghi 0 lỗi, nhưng số đó **không đếm** lần gọi lại thành công, nên phải đếm từ bản ghi.
- 2/6 câu là do lượt thử `strong_planner` hôm nay. 0 câu có kênh / chỉ số / grain lạ, tức lớp lỗi mà idea nhắm tới chưa xuất hiện.
- Cả 6 câu cùng 1 kiểu: `"status": "trend_analysis"` (ghi tên intent vào ô status), các ô khác đúng. Mỗi câu tốn thêm 1 lời gọi trả tiền.

**Quyết định**: vượt ngưỡng 2% nên đáng chữa, nhưng ❌ **không đổi sang Structured Outputs**: chỉ có 1 kiểu lỗi, chữa được bằng 1 luật trong `_relocate_misplaced_fields` ($0, không đổi đầu vào của LLM nên baseline và bản ghi còn dùng được). ✅ Luật đó đã vào code: phát lại smoke26 26/26, bộ tuần 15/15.
Mở lại idea khi `planner_invalid_output` trong log có kiểu lỗi khác, hoặc khi đằng nào cũng phải đo lại baseline.
