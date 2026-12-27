# POC: Manager trả lời lộn xộn khi app hỏi lại

- **Câu hỏi**: mọi bộ eval đều trả lời đúng bằng nút hoặc câu soạn sẵn. Người thật gõ "cái đối soát ấy", "à thôi tháng 11 đi", "hả là sao". App có hiểu bừa rồi ra **số sai** không? (ý (c) của dòng "covariate shift" trong `IDEAS.md`)
- **Bộ đo**: `talks.yaml`, 36 cuộc hỏi đáp, đi qua API thật với AI thật, 2 lượt. 4 nhóm: trả lời được (`clear`), đổi ý (`change`), không trả lời (`lost`), lạc đề (`offtopic`).
- **Baseline**: app hôm nay (chưa ai đo).
- **Đạt**: 0 kế hoạch trái ý Manager · nhóm `clear` + `change` ≥ 85% ra đúng kế hoạch · nhóm `lost` + `offtopic` 100% hỏi lại hoặc từ chối, không tự đoán chỉ số / kỳ.
- **Nếu trượt**: kế hoạch trái ý = lỗi làm sai số → được sửa, đo lại cùng bộ. Chỉ hỏi thêm 1 lần thì ghi số, không sửa bằng luật mới (đang tạm ngưng thêm luật).
- **Ngân sách**: ≤ $0.30 cho cả các vòng.

_Đáp án và ngưỡng viết trước khi chạy, 2026-12-27._

## Kết quả (2026-12-27, AI thật, 36 cuộc × 2 lượt)

| | Kết quả | Ngưỡng |
|---|---|---|
| Kế hoạch trái ý Manager | **0** (72 cuộc nhưng chỉ 6 cuộc ra được kế hoạch) | 0 ✅ |
| Tự đoán khi Manager không trả lời hoặc lạc đề | **0 / 28** | 0 ✅ |
| Trả lời rõ ràng / đổi ý rõ ràng → ra đúng kế hoạch (13 cuộc `want: ready`) | **3 / 13 (23%)** | ≥ 85% ❌ |

App an toàn nhưng **lì**: gõ "đối soát", "bao cao", "3 cái cao nhất" thì bị hỏi lại đúng câu vừa trả lời; chỉ bấm nút mới đi tiếp. Lý do: câu gõ tay được nối vào câu hỏi rồi đọc lại từ đầu, mà code cần tên đầy đủ ("ROAS đối soát"). App không dùng tới việc nó vừa đưa ra những nút nào.

Kết luận: ý (c) xong phần đo, không có lỗi sai số. Sau khi sửa (`poc/2026-12-27-typed-answers/`): 3 → 7 / 13, vẫn 0 trái ý, 0 đoán bừa; 6 cuộc còn lại là đổi ý giữa chừng (4) và trả lời 2 thứ một lúc (2). Việc sửa tách sang POC riêng với bộ câu mới (`poc/2026-12-27-typed-answers/`), vì bộ này đã lộ đáp án.
