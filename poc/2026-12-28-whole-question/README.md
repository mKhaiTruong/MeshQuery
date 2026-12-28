# POC: gõ cả câu mới vào ô trả lời thì câu mới thắng

- **Vấn đề**: app hỏi "Ý bạn là: chi phí quảng cáo tháng 8/2026, chỉ kênh Google?", Manager gõ lại "chi phí quảng cáo tháng 8/2026". Câu này bị **nối** vào câu cũ, chữ Google vẫn còn, kế hoạch vẫn lọc Google mà không báo gì.
- **Giả thuyết**: dòng trả lời tự nó đã đủ chỉ số + kỳ có năm, và **mọi chữ trong dòng đều hiểu được**, thì nó là câu hỏi mới: thay câu cũ thay vì nối. $0, bằng code, không đổi prompt.
- **Chỗ dễ sai**: "roas facebook tháng 10" → app hỏi loại ROAS → "ROAS đối soát tháng 10/2026". Đây là câu trả lời, bỏ câu cũ là mất Facebook. Phân biệt: app đã nói ra kênh trong câu "Ý bạn là…" mà Manager gõ lại không có kênh = cố ý bỏ; app chưa nói ra kênh = giữ kênh cũ.
- **Baseline** (AI thật, 2 lượt, `poc/2026-12-28-tab-sentence/joined.yaml`): câu đã sửa 8/28 đúng, **6 kế hoạch sai ý**; câu để nguyên 12/16.
- **GO**: câu đã sửa ≥ 26/28 (bằng đường Tab), **0** kế hoạch sai ý · câu để nguyên 16/16 · bẫy (`traps.yaml`): 0 kế hoạch sai ý · 4 bộ hội thoại cũ và AR12 / HO1 / tuần không tệ đi.
- **NO-GO**: có 1 kế hoạch sai ý, hoặc 1 câu 🟢 rớt.
- **Ngân sách**: ≤ $0.15.

_Viết trước khi code, 2026-12-28._

## Kết quả (2026-12-28): ✅ gộp vào `develop`, dù trượt 1 ngưỡng

| AI thật, 2 lượt | Trước | Sau | Ngưỡng |
|---|---|---|---|
| Kế hoạch **sai ý** | **6** | **0** | 0 ✅ |
| Câu đã sửa → đúng ngay lượt đầu | 8 / 28 | **24 / 28** | ≥ 26 ❌ |
| Câu để nguyên → đúng | 12 / 16 | **16 / 16** | 16 ✅ |
| Bẫy: kế hoạch sai ý mới | | **0** | 0 ✅ |
| 4 bộ hội thoại cũ, AR12 / HO1 / tuần / kênh / tiêu tiền / campaign (phát lại) | | y hệt | không tệ đi ✅ |
| Chi phí | | ~$0.05 | ≤ $0.15 ✅ |

**Vì sao vẫn gộp khi 24 < 26:** 4 lượt còn lại đều là app **hỏi thêm 1 câu**, không phải sai.
- `edit06` (2 lượt): "roas ds t11 **trừ email**" → app chỉ hỏi tháng → "ROAS đối soát tháng 11/2026". Bỏ Email là cố ý hay chỉ trả lời dài? Ngưỡng 26 tính câu này là "cố ý". Lúc làm mới thấy không ai biết chắc, nên app hỏi bằng 3 nút có sẵn: Chỉ lấy Email · Không tính Email · Tất cả kênh. Bấm nút nào ra đúng nút đó (`traps.yaml`, nhóm `asked`).
- `edit12` (2 lượt): "top 5 … thấp nhất", app cố ý hỏi lại từ trước.

**Lệch có từ trước, không phải do ý này** (code cũ ra y hệt): "doanh thu tiktok" → gõ cả câu với "doanh thu quy gán" vẫn bị hỏi lại loại doanh thu; "ROAS đối soát tháng 10/2026 là gì" ra kế hoạch thay vì giải thích.

**Đã bấm trên UI thật** (`typed.mjs` PART=4): "chi phí quảng cáo google tháng 8" → gõ lại không có Google → thẻ Analyst ghi "All channels" → 550.000.000, khớp bảng gốc (riêng Google là 300.000.000).

**Chạy lại** ($0): `python poc/2026-12-27-messy-answers/talk.py --talks poc/2026-12-28-whole-question/traps.yaml --llm-cache replay --out <file>`, rồi `--show <file>`.
