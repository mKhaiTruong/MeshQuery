# Known limitations

Những hạn chế đã biết, **cố ý không vá theo từng câu** (vá kiểu đó làm app giòn và overfit bộ eval).
Mỗi mục: triệu chứng → bằng chứng → vì sao không vá → app làm gì thay vào đó.

## 1. Câu tiếng Việt KHÔNG DẤU: model ổn, một số luật của app thì không

**Triệu chứng.** Ở baseline live @de0e49a mọi lượt rớt đều là câu không dấu (có dấu 276/276, không dấu 146/150),
nên ban đầu nghi model đọc câu không dấu kém (~−3%).

**Bằng chứng đúng cách** (bench `eval/codau_vs_khongdau/`, 2026-12-15): cùng 50 câu, 2 bản có dấu / không dấu.
- Chỉ gpt-4o-mini × 3 lượt: có dấu **81.3%**, không dấu **82.7%** → **không đo được** chênh do dấu (4 vs 5 cặp lệch).
  Con số −3% cũ đến từ so 2 nhóm câu KHÁC nhau (câu không dấu trong eval cũng viết tắt / lủng củng hơn).
- Echo ($0, LLM giả trả đúng): không dấu **47/50** — 3 câu ready rớt vì **luật code** (regex) đọc "nhat", "doi soat
  duoi", "sau doi soat" không ra.
- N27 (FLAKY ở baseline): gpt-4o-mini để trống `channels` ở hầu hết lượt, nhưng mini cũng chập chờn y như vậy với câu
  có dấu → là tính rụt rè của mini (app đã có cascade gpt-4.1-mini), không phải do dấu.

**Hướng xử lý.** Khôi phục dấu bằng code cho **từ nghiệp vụ** trong normalizer (một nguồn từ vựng, mọi luật phía sau
hưởng). Không dùng LLM thêm dấu: thêm 1 lượt gọi mỗi câu, đoán dấu sai thì giấu luôn chỗ mơ hồ (`tru` = trừ / trữ),
guard trước LLM mất tính tất định. Từ mơ hồ để nguyên cho guard hỏi lại.

**App làm gì.** Vẫn nhận câu không dấu; ô hỏi Manager hiện gợi ý nhẹ "Mẹo: gõ tiếng Việt có dấu để hệ thống hiểu chắc
hơn." (`web/lib/diacritics.ts`), không nêu con số vì không có số đo ủng hộ.

**Đo lại khi** đổi model / provider hoặc sửa normalizer: chạy bench CDKD (echo $0, live mini ~$0.12).
