# Bench biến thể tự động (metamorphic testing)

Tổng quát hoá 2 bench viết tay CDKD (`eval/codau_vs_khongdau/`) + VTDD (`eval/viettat_vs_daydu/`): **mỗi câu AR12 + HO1**
sinh các biến thể **giữ nghĩa bằng code** (không LLM, $0, chạy lại ra y hệt). Luật: biến thể giữ nghĩa → app phải trả
**cùng verdict** với câu gốc. Metric = **tỉ lệ bất biến** theo từng phép.

| Phép | Loại | Ví dụ |
|---|---|---|
| `khongdau` | strict | Doanh thu tháng 10 → Doanh thu thang 10 |
| `viettat` | strict | doanh thu Facebook → dt fb (bảng chữ tắt của VTDD, chỉ chữ user thật đã gõ) |
| `thuong` / `hoa` | strict | ROAS → roas / tháng 10 → THÁNG 10 |
| `tudem` | strict | … thấp? → Cho mình hỏi … thấp ạ? |
| `daucau` | strict | bỏ dấu câu cuối + khoảng trắng đôi |
| `tien` | strict | 20 triệu → 20 củ, 500 nghìn → 500k (KHÔNG có `5m`: app cố ý hỏi lại) |
| `ky` | plausible | tháng 10/2026, tháng 10 năm 2026 → 10/2026; câu không còn chữ "tháng" → thêm dòng trả lời = nút Manager bấm |

`strict` lật = bug code (normalizer / guard / đối chiếu slot) gần như chắc chắn. `plausible` lật = ứng viên 🟡, duyệt
trước khi sửa. Không có typo / đổi thứ tự cụm (có thể đổi nghĩa thật → là stress test, không phải bất biến).
⚠️ Không thay held-out thật: biến thể vẫn nằm trong trí tưởng tượng của mình.

```bash
python eval/variants/build_dataset.py      # → variants_v1.yaml (tests/test_variant_bench.py báo đỏ khi file cũ)
# $0: echo (LLM giả trả đúng nhãn) → lật = code tất định làm hỏng
python eval/ar12/act_eval.py run --mode echo --dataset eval/variants/variants_v1.yaml --repeats 1 --output eval/variants/results/echo_v1.json
python eval/variants/invariance.py eval/variants/results/echo_v1.json [--markdown]
```

Live chỉ nên chạy cho **nhóm phép có lật** (lọc dataset), không chạy cả 1246 case.

## Luật kỳ mới 2026-12-25 (echo, $0): vẫn 1033/1033

"10/2026" đứng một mình giờ được hỏi "tháng, tuần hay quý?" (`src/agents/bare_periods.py`, [issue #3](https://github.com/mKhaiTruong/MeshQuery/issues/3)),
nên phép `ky` gồm cả lần bấm nút: gõ `10/2026` + bấm `Tháng 10/2026` phải ra đúng kết quả của câu gõ đủ chữ. `ky` 43/43.
Chạy nhanh: chia `--only` thành 5 mảnh chạy song song (~55 giây, máy 10 nhân), rồi gộp `load_rows` các file vào `summarize`.

## Kết quả 2026-12-25, luật cũ (echo, $0): bất biến 1033/1033

Sau khi sửa [issue #1](https://github.com/mKhaiTruong/MeshQuery/issues/1) (`bare_months.py`, nay là `bare_periods.py`): `ky` 25/43 → **43/43**, mọi phép
100%, gốc rớt 0. 41/43 câu `ky` gửi LLM giống hệt từng chữ câu gốc, 2 câu còn lại chỉ khác "tháng 4 năm 2026" / "tháng 4/2026".

## Kết quả 2026-12-21 (echo, $0, 2.5 phút)

1246 case = 213 câu gốc (AR12 107 + HO1 106) + 1033 biến thể. Gốc rớt: 0.

| Phép | Loại | Bất biến | Tỉ lệ |
|---|---|---|---|
| khongdau | strict | 138/138 | 100.0% |
| viettat | strict | 112/112 | 100.0% |
| thuong | strict | 98/98 | 100.0% |
| hoa | strict | 213/213 | 100.0% |
| tudem | strict | 213/213 | 100.0% |
| daucau | strict | 213/213 | 100.0% |
| tien | strict | 3/3 | 100.0% |
| ky | plausible | 25/43 | 58.1% |
| **Tổng** | | **1015/1033** | **98.3%** |

- **7/7 phép strict bất biến 100%**: code tất định đã vững với bỏ dấu, viết tắt, hoa / thường, từ đệm, dấu câu, tiền
  kiểu nói (công vá CDKD / VTDD giữ được). `tien` mới có 3 câu đủ điều kiện (số + triệu / nghìn) → mẫu nhỏ.
- **`ky`: 18 lật, cùng 1 kiểu**: kỳ viết `10/2026` (không có chữ "tháng") → app **hỏi lại kỳ** thay vì ready. Ứng
  viên 🟡, Khuê duyệt = bug → [issue #1](https://github.com/mKhaiTruong/MeshQuery/issues/1) (vá gom vào lượt live cuối đợt
  vì normalizer đổi chữ gửi tới LLM). `MM/YYYY` không mơ hồ (2026 không phải tháng); bẫy khi vá: `quý 3/2026`, `tuần 36/2026`.
