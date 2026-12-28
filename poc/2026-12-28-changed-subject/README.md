# POC: đổi chỉ số / đổi kênh giữa lúc trả lời ("thôi cho xem chi phí", "đổi sang tiktok")

- **Vấn đề**: app hỏi "ROAS báo cáo hay đối soát?", Manager đổi ý sang thứ khác. Câu trả lời được nối vào cuối câu cũ, nên câu cũ vẫn còn đó.
- **Giả thuyết**: câu trả lời chỉ gồm lời đổi ý + đúng 1 chỉ số (hoặc 1 kênh) thì **thay** chỗ cũ trong câu hỏi, giống luật đổi kỳ (`poc/2026-12-27-changed-period/`).
- **Bộ đo**: `talks.yaml`, 12 cuộc đổi ý + 8 bẫy (thêm vào, phủ định, câu cảm thán, hỏi vu vơ), AI thật, 2 lượt.
- **GO**: ≥ 10/12 ra đúng ý mới, và nhiều hơn trước ít nhất 3 · bẫy: **0** kế hoạch trái ý mới phát sinh · 3 bộ hội thoại cũ (`messy-answers`, `typed-answers`, `changed-period`) + AR12 / HO1 / tuần phát lại không tệ đi.
- **Ngân sách**: ≤ $0.20.

_Viết trước khi code, 2026-12-28._

## Kết quả tới giờ (2026-12-28): ⏸️ code xong ở nhánh `exp/changed-subject`, CHƯA gộp, chờ đo bằng AI thật

Đang đo thì OpenRouter chặn (`Workspace lifetime budget of $5.00 exceeded`), nên chưa có con số quyết định.

| | Trước | Sau | Cần gì nữa |
|---|---|---|---|
| Đổi ý → ra đúng ý mới (AI thật, 1 lượt) | **0 / 12** | chưa đo | lượt AI thật |
| Câu hỏi được viết lại đúng ý ($0, code thuần) | 0 / 12 | **12 / 12** | |
| Bẫy (AI thật, 1 lượt) | 8 / 8 | 8 / 8 (câu không đổi nên phát lại được) | |
| Cách nói sinh tự động, có dấu + không dấu ($0) | | **1.918 / 1.918** | |
| 116 hội thoại có sẵn trong repo | | luật chỉ đụng 2, cả 2 đúng ý | 1 câu cần AI thật (`messy-answers` change04) |
| AR12 · HO1 · tuần · kênh ×2 · tiêu tiền · campaign (phát lại) | | y hệt | |
| pytest | 4.118 | 4.152 pass (thêm 34) | |

**Rủi ro còn lại:** người kiểm chỉ số (`second_opinion`) đọc câu gốc cả 2 dòng ("roas …" + "thôi cho xem chi phí"). Nếu nó không đồng ý với chỉ số mới thì app vẫn hỏi lại (không ra số sai). Chỉ AI thật mới trả lời được.

**Đo nốt** (từ gốc repo, khoảng $0.10, 5 mảnh song song `--shard 0/5` … `4/5`):
`python poc/2026-12-27-messy-answers/talk.py --talks poc/2026-12-28-changed-subject/talks.yaml --shard 0/5 --repeats 2 --llm-cache readwrite --out <file>`, rồi `--show <các file>`. Đạt ngưỡng → gộp + bấm UI; không đạt → bỏ nhánh.
