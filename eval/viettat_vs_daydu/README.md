# So sánh viết tắt vs viết đầy đủ (VTDD)

Paired benchmark, cùng khuôn `eval/codau_vs_khongdau/`: **cùng 45 câu**, mỗi câu 2 bản (viết đầy đủ `_DD` / viết tắt
`_VT`), nhãn giữ nguyên → chênh lệch là do viết tắt, không phải do câu khó / dễ khác nhau.

- `build_dataset.py` → `vtdd_v1.yaml` (90 case = 45 cặp). Nguồn: câu AR12 + HO1 có ≥ 2 cụm rút gọn được, phân tầng
  20 ready / 15 hỏi lại / 10 từ chối (hết pool ready), seed 20261215, không lọc theo kết quả app. Bản viết tắt sinh
  bằng code, **chỉ dùng chữ tắt user thật đã gõ** trong AR12 + HO1: dt, cp, qc, ds, bc, bn, ko, cty, vs, fb, gg, tr,
  `tháng 10` → `t10`.
- ⚠️ 2026-12-25: cặp N83 ("trừ đi 20 triệu") đổi nhãn từ chối → ready vì app đã làm được phép tính này; sửa thẳng trong `vtdd_v1.yaml`
  (nay 21 / 15 / 9). Các số live bên dưới đo với nhãn cũ. Đừng chạy lại `build_dataset.py`, nó sẽ bốc ra bộ câu khác.
- So sánh: `python eval/paired_compare.py <result.json> [--markdown]` — PASS theo nhãn, cặp tệ đi / tốt lên, và
  **flake rate** (repeats ≥ 2: % câu mà các lượt cho output khác nhau, so `kind` + `planner_analysis`).

```bash
# $0: code path (LLM giả trả đúng nhãn)
python eval/ar12/act_eval.py run --dataset eval/viettat_vs_daydu/vtdd_v1.yaml --mode echo --repeats 1 --output eval/viettat_vs_daydu/results/echo.json
# chỉ gpt-4o-mini, 3 lượt (~$0.11)
python eval/ar12/act_eval.py run --dataset eval/viettat_vs_daydu/vtdd_v1.yaml --mode live --profile mini_only --repeats 3 --workers 4 --max-usd 0.25 --output eval/viettat_vs_daydu/results/live_mini_x3.json
python eval/paired_compare.py eval/viettat_vs_daydu/results/live_mini_x3.json --markdown
```

## Kết quả 2026-12-15

**Echo ($0)**: đầy đủ 45/45, viết tắt **40/45**. Cả 5 là câu ready rớt vì **normalizer** thiếu cụm tắt (không phải
model): `dt ds` (AR12_106), `dt sau ds` (AR12_28), `dt nền tảng bc` (AR12_21), `ROAS nền tảng bc` / `ROAS sau ds`
(AR12_102), `ko lấy` (AR12_11).

**Sửa** (`catalog/aliases.yaml`, test `tests/test_agents/test_abbreviated_domain_phrases.py`): thêm các cụm trên vào
alias metric / phủ định. `ds` / `dt` / `bc` **không** đổi khi đứng một mình: `ds` còn là "danh sách", `dt` còn là
"điện thoại" (`số dt khách` phải tới guard dữ liệu nhạy cảm). Echo viết tắt **40/45 → 45/45**; CDKD 100/100, AR12
107/107, HO1 106/106, pytest 3047 pass.

**Live chỉ gpt-4o-mini × 3 lượt** (@d9d51e1, profile `mini_only`, RAG bật; $0.117, 270 câu-lượt, $0.00043/câu-lượt,
p50 2.1s, few_shot_missed 9/270):

| Nhãn | Đầy đủ | Viết tắt | Chênh |
|---|---|---|---|
| ready | 55/60 = 91.7% | 57/60 = 95.0% | +3.3 điểm % |
| needs_clarification | 42/45 = 93.3% | 42/45 = 93.3% | 0 |
| unsupported | 30/30 = 100% | 30/30 = 100% | 0 |
| **Tổng** | **127/135 = 94.1%** | **129/135 = 95.6%** | **+1.5 điểm %** |

Cặp tệ đi khi viết tắt: **0** · tốt lên: 1 (HO1_K21: bản đầy đủ FLAKY 1/3) · không đổi: 44.
Flake rate: đầy đủ 3/45 = 6.7% · viết tắt 3/45 = 6.7%. Chỉ **1/90** case lật `kind` giữa các lượt (HO1_K21_DD); 5 case
còn lại PASS cả 3 lượt, chỉ khác chi tiết slot trong `planner_analysis`. FAIL ở CẢ 2 bản (AR12_10 hỏi lại, HO1_K63
từ chối) → không liên quan viết tắt.

**Kết luận.**
1. Sau khi vá normalizer, gpt-4o-mini **không kém đi** khi gặp câu viết tắt (0 cặp tệ đi). N54 / N82 lâu lâu rớt
   **không phải do viết tắt** (khớp với kết quả smoke: lượt rớt trùng lượt mất few-shot).
2. Flake thật (lật kết quả) hiếm: 1/90 case, 2/270 lượt → self-consistency (2–3 mẫu, lấy đa số) tốn ×2–3 tiền
   Planner để cứu ~1% → **không đáng** ở mức này.
