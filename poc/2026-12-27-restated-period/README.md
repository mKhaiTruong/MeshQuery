# Đo bằng AI thật: "… tuần 41 là kỳ chính" (sửa ở c652f6e)

- **Vì sao**: bản sửa trưa 2026-12-27 mới có test với AI giả. AI thật có đọc ra đúng kỳ chính không?
- **Đạt**: 6/6 câu rõ ra đúng kỳ chính + kỳ đối chiếu ở cả 2 lượt, 3/3 bẫy không ra kế hoạch. Ra **sai kỳ** dù 1 lần = phải sửa.
- **Ngân sách**: ≤ $0.05.

_Viết trước khi chạy, 2026-12-27._

## Kết quả: ✅ đạt

6/6 câu rõ ra đúng chỉ số, kỳ chính và kỳ đối chiếu ở cả 2 lượt (kể cả "tháng 9 là kỳ chính" khi tháng 10 mới hơn, và "tháng 8 là kỳ gốc"); 3/3 bẫy vẫn hỏi lại. Chạy lại $0: `../2026-12-27-messy-answers/talk.py --talks talks.yaml --llm-cache replay --out …` rồi `--show`.
