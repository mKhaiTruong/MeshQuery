# So sánh viết tắt vs viết đầy đủ (VTDD)

Paired benchmark, cùng khuôn `eval/codau_vs_khongdau/`: **cùng 45 câu**, mỗi câu 2 bản (viết đầy đủ `_DD` / viết tắt
`_VT`), nhãn giữ nguyên → chênh lệch là do viết tắt, không phải do câu khó / dễ khác nhau.

- `build_dataset.py` → `vtdd_v1.yaml` (90 case = 45 cặp). Nguồn: câu AR12 + HO1 có ≥ 2 cụm rút gọn được, phân tầng
  20 ready / 15 hỏi lại / 10 từ chối (hết pool ready), seed 20261215, không lọc theo kết quả app. Bản viết tắt sinh
  bằng code, **chỉ dùng chữ tắt user thật đã gõ** trong AR12 + HO1: dt, cp, qc, ds, bc, bn, ko, cty, vs, fb, gg, tr,
  `tháng 10` → `t10`.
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

**Live**: chưa chạy.
