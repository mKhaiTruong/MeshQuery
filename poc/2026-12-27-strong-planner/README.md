# POC: gpt-4.1-mini làm Planner chính, bỏ cascade + refusal verifier

- **Giả thuyết**: sau code-decides, guard trước LLM, normalizer và few-shot, 4.1-mini chạy thẳng giữ nguyên kết quả mà ít lời gọi hơn, nên không cần 2 con vá cho gpt-4o-mini.
- **Baseline** (cùng code @59cad33, profile `baseline`): smoke26 26/26, `eval/weeks` 15/15, 0 FLAKY. Giá và độ trễ lúc trả tiền thật: smoke26 @b750172 $0.00132 / câu-lượt, p50 4.58s, p95 14.1s.
- **Thử**: profile `strong_planner` + `MODEL_CLASSIFY=gpt-4.1-mini`.
- **Tập**: smoke26 + N30 N73 N76 (3 câu 🟢 đã rớt ở lần thử 2026-12-13) + 15 câu tuần, 2 lượt mỗi câu.
- **GO vòng 1**: 0 câu 🟢 rớt (FAIL hoặc FLAKY), $ / câu-lượt ≤ $0.00132, p50 ≤ 4.6s → mới chạy full AR12 + HO1.
- **GO cuối**: full không có câu 🟢 nào rớt so với `live_de0e49a_openrouter_full.json`.
- **NO-GO**: vòng 1 rớt từ 1 câu 🟢 trở lên. Không vớt bằng cách chỉnh prompt.
- **Ngân sách**: vòng 1 ≤ $0.20, full ≤ $0.70.

_Ngưỡng viết trước khi chạy, 2026-12-27._

## Kết quả vòng 1 (2026-12-27, @59cad33, $0.063): ❌ NO-GO

| | baseline | strong_planner |
|---|---|---|
| smoke26 | 26/26 | 26/26 |
| N30 N73 N76 | 🟢 (PASS ở full @de0e49a) | N30 ✅ N73 ✅ **N76 ❌ 2/2** (từ chối → hỏi lại) |
| `eval/weeks` | 15/15 | **14/15**, W15 ❌ 2/2 |
| $ / câu-lượt trả tiền đủ (bộ tuần) | 0.00119 | 0.00171 (**+44%**) |
| p50 (bộ tuần, trả tiền đủ) | 4.1s | **2.9s** |

- N76 "gui email bao cao ads thang 10 cho sep": hỏi lại chỉ số thay vì từ chối, đúng lỗi của lần thử 2026-12-13.
- W15 "theo dõi chi phí quảng cáo tuần 40/2026 đến tuần 43/2026": ra 1 tổng thay vì từng tuần.
- Rớt 1 câu 🟢 là đủ dừng theo thẻ → không chạy full.
- **Hạn chế của số đo**: 42/63 lời gọi của smoke là phát lại (bản ghi cascade cũng dùng 4.1-mini) nên $ và p50 của smoke không so được; hai con số trên lấy ở bộ tuần. Bộ tuần baseline chạy lúc còn 12 câu, bản thử 15 câu.
- **Bài học**: 2 trong 3 câu rớt năm trước đã được code che (N30, N73), nhanh hơn ~1.2s nhưng đắt hơn. Muốn thử lại: cần luật code cho "gửi email / xuất file" và cho "theo dõi" trước, vì lợi ích của nó, không phải để vớt POC này.
- Profile `strong_planner` giữ trong `catalog/eval_profiles.yaml` để lần sau chạy lại y hệt.
