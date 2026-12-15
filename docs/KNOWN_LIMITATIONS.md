# Known limitations

Những hạn chế đã biết, **cố ý không vá theo từng câu** (vá kiểu đó làm app giòn và overfit bộ eval).
Mỗi mục: triệu chứng → bằng chứng → vì sao không vá → app làm gì thay vào đó.

## 1. Câu tiếng Việt KHÔNG DẤU kém chính xác hơn

**Triệu chứng.** Câu như `roas bao cao google thay doi ra sao tu thang 8 den thang 11/2026?` thỉnh thoảng bị hỏi lại
dù đủ thông tin (kênh, chỉ số, kỳ).

**Bằng chứng** (baseline live @de0e49a, 2026-12-15, OpenRouter → OpenAI):

| Bộ | Có dấu | Không dấu |
|---|---|---|
| AR12 | 122/122 lượt = **100%** (61 câu) | 89/92 lượt = **96.7%** (46 câu) |
| HO1 | 154/154 lượt = **100%** (77 câu) | 57/58 lượt = **98.3%** (29 câu) |

Mọi lượt rớt của baseline đều là câu không dấu. AR12 / HO1 là dev set (đã sửa nhiều theo chúng), nên câu
không dấu ngoài đời có thể kém hơn con số này.

Trace N27 (Phoenix, 5 lượt live): `gpt-4o-mini` để trống `channels` ở hầu hết các lời gọi (có lượt còn hỏi
ngược "Google có nằm trong danh sách kênh không"), app phải cascade lên `gpt-4.1-mini` mới trích được `google`.
`temperature=0` vẫn không tất định (batch / phần cứng phía provider): khi model "phân vân" giữa 2 đáp án, nhiễu
nhỏ cũng lật kết quả → FLAKY.

**Vì sao không vá.** Tiếng Việt bỏ dấu nhiều nghĩa (`tru` = trừ / trữ / trụ, `bao cao` = báo cáo / bao cao…).
Luật riêng cho từng câu (ví dụ "LLM để trống kênh thì code tự điền kênh được nhắc") chỉ cứu đúng mẫu câu đó và
thêm một đường code dễ sai. Normalizer (`PLANNER_NORMALIZE`) vẫn chuẩn hoá phần chắc chắn (viết tắt, `thang` →
`tháng`), phần còn lại để model đọc.

**App làm gì.** Vẫn cho gửi câu không dấu, nhưng ô hỏi của Manager hiện cảnh báo ngay khi gõ
(`web/lib/diacritics.ts`, ≥ 4 từ mà không có ký tự có dấu): *"Câu KHÔNG DẤU làm độ chính xác giảm ~3% với
model hiện tại (gpt-4o-mini). Hãy gõ tiếng Việt có dấu để kết quả chính xác."* Con số = gộp 2 bộ: có dấu 276/276
(100%), không dấu 146/150 (97.3%); hằng số ở `UNACCENTED_ACCURACY_DROP_PCT`.

**Đo lại khi** đổi model / provider: so cột "Không dấu" ở bảng trên với baseline mới.
