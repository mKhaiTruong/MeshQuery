# POC: máy nhại giọng Manager

- **Vấn đề**: đề do AI gõ quá dễ. Lần đầu app gặp HO1: câu ChatGPT gõ đúng 95% (19 / 20), câu Khuê gõ chỉ 77% (66 / 86).
- **Giả thuyết**: cho model mạnh xem vài chục câu Khuê gõ thật (few-shot, không train) thì nó gõ được câu mới mà chính Khuê khó phân biệt.
- **Sinh ngược**: chọn ý trước (chỉ số, kênh, kỳ, thiếu gì), máy chỉ gõ câu cho ý đó → câu nào cũng có sẵn nhãn.
- **Dữ liệu**: 86 câu của Khuê trong `eval/ho1/khue_raw.txt`. Chia theo **tình huống**: 20 câu thi thuộc tình huống mà máy không được xem câu nào. Câu của máy không vào prompt hay RAG của app.
- **Thi mù**: 20 cặp cùng ý, 1 câu Khuê gõ 2 tuần trước, 1 câu máy gõ. Khuê chọn câu của mình. Đoán bừa = 10 / 20.
- **GO**: Khuê đúng ≤ 13 / 20 · ≥ 18 / 20 câu máy giữ đúng ý ngay lần gõ đầu · 0 câu chép nguyên câu mẫu.
- **NO-GO**: Khuê đúng ≥ 16 / 20. Đúng 14–15 thì chưa kết luận, thêm cặp.
- **Thiên lệch đã biết**: Khuê có thể nhớ câu cũ của mình → làm máy khó đạt hơn, không dễ hơn.
- **Ngân sách**: ≤ $0.15. Sửa lời dặn máy tối đa 2 vòng, chỉ nhìn nhóm `dev`; câu thi sinh đúng 1 lần.

_Viết trước khi chạy, 2026-12-28._

**Đổi cách làm trước khi sinh câu thi (2026-12-28):** sau 2 vòng sửa lời dặn, câu tập vẫn lạc ý (5 / 8 ở vòng cuối: tự thêm "bỏ Email", quên năm). Thêm bước soát: một lượt AI đọc câu và ý, lệch thì gõ lại, tối đa 5 lần. Ngưỡng "giữ đúng ý ≥ 18 / 20" giờ tính **sau** bước soát, do người đọc chấm. Các ngưỡng khác giữ nguyên.

**Thêm nữa, vẫn trước khi sinh câu thi:** lượt AI soát để lọt câu lạc ý, nên có thêm `meaning.py` (code, $0) so kênh / tháng / năm trước khi hỏi AI. Trên câu tập nó bắt 9 câu lạc, chặn oan 1 / 28 câu thật ("tiktoke", chỉ tốn thêm 1 lần gõ).
**Lố ngân sách:** phần tập đã tốn ~$0.18 (83.695 token vào, 1.280 ra, gpt-4.1), quá mức $0.15 ở trên vì mỗi lần gõ phải gửi lại 40 câu mẫu. Mức mới cho cả POC: $0.30, dừng ở đó.

## Kết quả (thi mù chưa làm)

| | Số | Ngưỡng |
|---|---|---|
| Khuê nhận ra câu của mình | chờ | ≤ 13 / 20 |
| Câu máy giữ đúng ý (Claude đọc) | **17 / 20** ❌ | ≥ 18 |
| Chép nguyên câu mẫu | 0 ✅ | 0 |

- Trượt ngưỡng giữ ý 1 câu, nên thi mù đẹp mấy cũng chưa phải GO.
- Lượt AI soát chấm cả 20 câu là đúng ý, kể cả 3 câu sai → không dùng nó làm người chấm được. Code soát kênh / tháng / năm cũng không thấy 3 câu này.
- Claude đã đọc câu gốc của Khuê từ trước nên người chấm ý không mù.
- Tiền: ~$0.18 tập + ~$0.06 câu thi = **~$0.24** (tính từ số token). Câu thi: gpt-4.1, 40 câu mẫu, seed 28, sinh 1 lần.

## Vòng sau (ghi trước khi có kết quả thi mù)

Khuê tự để ý khi gõ bộ câu mới (2026-12-28):
1. Với mỗi ý, câu 1 và 2 mới là giọng thật; các câu sau là cố tìm cách viết tắt hay gặp. → Câu mẫu cho máy chỉ lấy 2 câu đầu của mỗi tình huống. Vòng này trộn cả hai loại.
2. Câu = chủ từ + động từ + nội dung chính, chủ từ và động từ hay bị bỏ. → Bốc thăm bằng code phần nào bị bỏ, thay vì để AI tự quyết.

Làm vòng sau = POC mới, đề mới, ngưỡng cũ.
