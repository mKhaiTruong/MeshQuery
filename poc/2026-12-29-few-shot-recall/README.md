# POC: few-shot có hay lấy nhầm ví dụ không

> Ngày: 2026-12-29 · Commit gốc: `24524c0` · Trạng thái: ❌ NO-GO cho viết lại câu hỏi

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Vấn đề | Ý "Query Transformation" (viết lại câu hỏi trước khi tìm ví dụ: multi-query, HyDE…) tốn thêm 1 lời gọi AI mỗi câu. Chưa ai đo việc tìm ví dụ hiện tại có sai không |
| Giả thuyết | Nếu tìm sai là nguyên nhân thì câu không có ví dụ cùng loại phải hay rớt hơn hẳn |
| "Đúng loại" | Trong các ví dụ được đưa vào prompt có ít nhất 1 ví dụ cùng loại câu hỏi (intent) với đáp án. Chỉ tính câu có đáp án là một kế hoạch |
| Dữ liệu | Mọi bộ eval để xem tỉ lệ; bộ ladder lần chấm **đầu tiên** (2026-12-27, app chưa từng sửa theo bộ này) để so đạt / rớt. Embedding đã ghi, $0 |

**GO (đáng thử viết lại câu hỏi), đủ cả 2:**
1. ≥ 10% câu không có ví dụ đúng loại.
2. Trên ladder lần đầu, nhóm đó đạt thấp hơn nhóm còn lại ≥ 10 điểm %.

**NO-GO:** thiếu 1 trong 2 → viết lại câu hỏi không chữa được bệnh nào đang có.

**Đổi trước khi thấy số:** thẻ đầu định so đạt / rớt trên HO1, nhưng HO1 chỉ có 6 câu ra kế hoạch và lần đầu rớt cả 6 nên không so được. Ladder chỉ dùng để đếm, không sửa app theo nó.

## 2. Kết quả

122 câu ra kế hoạch, 8 bộ (thêm 7 câu không có embedding đã ghi nên bỏ ra):

| | Số câu |
|---|---|
| Có ví dụ đúng loại trong prompt | 64 |
| Không có, vì **kho không có loại đó** | 57 |
| Không có, vì **tìm nhầm** | **1 (0,8%)** |

| Ngưỡng | Kết quả |
|---|---|
| 1. ≥ 10% câu thiếu ví dụ đúng loại | 48%, nhưng gần như toàn bộ do kho thiếu, không phải do tìm |
| 2. Nhóm thiếu rớt nhiều hơn ≥ 10 điểm % (ladder lần đầu) | ❌ 1 / 2 so với 6 / 12, bằng nhau. Mẫu quá nhỏ để nói gì thêm |

→ **Viết lại câu hỏi không chữa được gì**: tìm giỏi hơn cũng không ra thứ kho không có.

## 3. Phát hiện kèm theo

Kho ví dụ chỉ có 3 loại câu: so 2 kỳ (27), 1 con số (20), so 2 loại ROAS (14). **Không có** ví dụ xếp hạng, lọc, xu hướng.
Hiện chưa thấy hại: 56 câu loại này ở 5 bộ AR12, tuần, theo kênh, tiêu tiền, campaign phát lại đạt 55, vì `prompts/planner.md` đã có sẵn ví dụ cố định cho cả ba. Các bộ đó đều là bộ đã luyện, nên thêm ví dụ vào kho có ích hay không phải chấm bằng bộ HO2.

## 4. Chạy lại

`.venv/Scripts/python.exe poc/2026-12-29-few-shot-recall/recall.py` (~5 giây, $0).
