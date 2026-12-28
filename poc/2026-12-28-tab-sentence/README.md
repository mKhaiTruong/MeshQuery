# POC: Tab đưa câu "Ý bạn là…" vào ô hỏi để sửa rồi gửi lại

- **Vấn đề**: app hỏi "Ý bạn là: chi phí quảng cáo tháng 10/2026?", Manager muốn *gần đúng* câu đó (chỉ TikTok, tháng khác, bỏ bớt kênh). Bây giờ chỉ có Yes, hoặc tự gõ lại; câu gõ lại được **nối** vào câu cũ, nên chữ cũ vẫn còn đó.
- **Giả thuyết**: câu đề xuất bỏ "Ý bạn là" và dấu "?" là một câu hỏi hoàn chỉnh. Sửa nó rồi gửi như **câu mới** thì ra đúng kế hoạch ngay lượt đầu, không cần luật mới ở Planner.
- **Baseline**: đúng câu đã sửa đó, gõ vào ô trả lời như hôm nay (nối vào câu cũ) → `joined.yaml`.
- **Bộ đo**: 14 câu sửa (`fresh.yaml`) + 8 câu đề xuất để nguyên không sửa (phải ra đúng như bấm Yes), AI thật, 2 lượt.
- **GO**: câu sửa ≥ 13/14 ra đúng kế hoạch ở cả 2 lượt · 0 kế hoạch sai ý · 8/8 câu để nguyên ra đúng kế hoạch của nút Yes.
- **NO-GO**: có kế hoạch sai ý, hoặc không hơn baseline (khi đó Tab chỉ nên điền vào ô trả lời như cũ).
- **Ngân sách**: ≤ $0.15.

_Viết trước khi code, 2026-12-28._

## Kết quả (2026-12-28): ✅ GO, đã gộp vào `develop` (issue #8)

| AI thật, 2 lượt | Gõ vào ô trả lời (hôm nay) | Tab, gửi như câu mới | Ngưỡng |
|---|---|---|---|
| 14 câu đã sửa → đúng kế hoạch ngay | 8 / 28 | **26 / 28** (13/14 cả 2 lượt) | ≥ 13/14 ✅ |
| Kế hoạch **sai ý** | **6** | **0** | 0 ✅ |
| 8 câu để nguyên → đúng kế hoạch của nút Yes | 12 / 16 | **16 / 16** | 8/8 ✅ |
| Chi phí | | $0.118 cho cả 2 bên | ≤ $0.15 ✅ |

**Vì sao nối vào câu cũ thì sai:** "chi phí quảng cáo **google** tháng 8" sửa thành "chi phí quảng cáo tháng 8/2026" (bỏ Google). Nối lại thì chữ Google vẫn còn, kế hoạch vẫn lọc Google mà không báo gì.

**Lượt đo đầu chỉ được 24/28 và 5/8**, vì app không đọc lại được 3 kiểu câu do chính nó viết. Đã sửa, và có test giữ (`tests/test_agents/test_proposal_reads_back.py`: câu đề xuất gửi lại = kế hoạch của nút Yes, 12 kiểu câu):

| App viết | App đọc lại | Sửa |
|---|---|---|
| "chiến dịch có … cao nhất" | hỏi lại mấy chiến dịch | viết "chiến dịch **nào** có … cao nhất" |
| "top 5 … thấp nhất" | "top" trái với "thấp nhất" | viết "5 chiến dịch có …" |
| "trên 5.000.000đ" | không đọc ra tiền | đọc được, Manager gõ kiểu này cũng được |

Hai câu để nguyên trong `make.py` đã đổi theo lời mới của app; nhóm `later` (5 câu, 10/10 đúng) thêm sau lượt đo đầu nên không tính vào ngưỡng.

**Còn trượt:** `edit12`, Manager tự gõ "top 5 … thấp nhất": app vẫn hỏi lại (test cũ cố ý giữ luật này), không ra kế hoạch sai.

**Đã bấm trên UI thật** (bàn phím + chuột, nền sáng và tối): Tab → thêm ", chỉ kênh TikTok" → Analyst duyệt → 200 triệu, TikTok only. Câu bị từ chối không bị xoá. Câu mới gửi hỏng thì câu cũ trả lời tiếp được, và Tab đưa lại câu vừa hỏng.

**Chạy lại** (đã ghi, $0): `python poc/2026-12-27-messy-answers/talk.py --talks poc/2026-12-28-tab-sentence/fresh.yaml --shard 0/5 --repeats 2 --llm-cache replay --out <file>`, rồi `--show <các file>`.
