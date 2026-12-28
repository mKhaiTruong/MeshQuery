# POC: đổi chỉ số / đổi kênh giữa lúc trả lời ("thôi cho xem chi phí", "đổi sang tiktok")

- **Vấn đề**: app hỏi "ROAS báo cáo hay đối soát?", Manager đổi ý sang thứ khác. Câu trả lời được nối vào cuối câu cũ, nên câu cũ vẫn còn đó.
- **Giả thuyết**: câu trả lời chỉ gồm lời đổi ý + đúng 1 chỉ số (hoặc 1 kênh) thì **thay** chỗ cũ trong câu hỏi, giống luật đổi kỳ (`poc/2026-12-27-changed-period/`).
- **Bộ đo**: `talks.yaml`, 12 cuộc đổi ý + 8 bẫy (thêm vào, phủ định, câu cảm thán, hỏi vu vơ), AI thật, 2 lượt.
- **GO**: ≥ 10/12 ra đúng ý mới, và nhiều hơn trước ít nhất 3 · bẫy: **0** kế hoạch trái ý mới phát sinh · 3 bộ hội thoại cũ (`messy-answers`, `typed-answers`, `changed-period`) + AR12 / HO1 / tuần phát lại không tệ đi.
- **Ngân sách**: ≤ $0.20.

_Viết trước khi code, 2026-12-28._

## Kết quả (2026-12-28): ✅ GO, đã gộp vào `develop`

| | Trước | Sau | Ghi chú |
|---|---|---|---|
| Đổi ý → ra đúng ý mới (AI thật, 1 lượt) | **0 / 12** | **24 / 24** (12 cuộc × 2 lượt) | $0.08 |
| Câu hỏi được viết lại đúng ý ($0, code thuần) | 0 / 12 | **12 / 12** | |
| Bẫy (AI thật, 1 lượt) | 8 / 8 | **16 / 16** (2 lượt), 0 kế hoạch trái ý | |
| Cách nói sinh tự động, có dấu + không dấu ($0) | | **1.918 / 1.918** | |
| 116 hội thoại có sẵn trong repo | | luật chỉ đụng 2, cả 2 đúng ý | chạy lại cả 3 bộ, 2 lượt: 0 cuộc tệ đi |
| AR12 · HO1 · tuần · kênh ×2 · tiêu tiền · campaign (phát lại) | | y hệt (K76, A06 lúc được lúc không, có từ trước) | |
| pytest | 4.128 | 4.162 pass (thêm 34) | |
| UI thật (chuột thật, `typed.mjs` PART=3) | | "roas tháng 10/2026" → "thôi cho xem chi phí quảng cáo" → 1 tỉ (400 / 300 / 200 / 100) · "… facebook …" → "đổi sang tiktok" → 200 triệu, TikTok only | khớp bảng gốc |

**Rủi ro đã kiểm:** người kiểm chỉ số (`second_opinion`) đọc câu gốc cả 2 dòng ("roas …" + "thôi cho xem chi phí"); cả 24 cuộc nó đều đồng ý với chỉ số mới.

**Chạy lại** (đã ghi, $0): `python poc/2026-12-27-messy-answers/talk.py --talks poc/2026-12-28-changed-subject/talks.yaml --shard 0/5 --repeats 2 --llm-cache replay --out <file>`, rồi `--show <các file>`.
