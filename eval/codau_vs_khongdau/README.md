# So sánh có dấu vs không dấu tiếng Việt (CDKD)

Paired benchmark: **cùng 50 câu**, mỗi câu 2 bản (có dấu / không dấu), nhãn giữ nguyên → chênh lệch là do dấu,
không phải do câu khó / dễ khác nhau.

- `build_dataset.py` → `cdkd_v1.yaml` (100 case = 50 cặp). Nguồn: câu có ≥ 3 ký tự có dấu trong AR12 + HO1,
  phân tầng 25 ready / 15 hỏi lại / 10 từ chối, seed 20261215, không lọc theo kết quả app. Bản không dấu sinh bằng
  code (bỏ dấu, đ → d). Nhiều ready có chủ đích: model đọc không ra thường hỏi lại, mà với case hỏi lại thì hỏi lại
  vẫn PASS.
- `compare.py <result.json> [--markdown]`: PASS theo nhãn, cặp tệ đi / tốt lên khi bỏ dấu.

```bash
# $0: code path (LLM giả trả đúng nhãn)
python eval/ar12/act_eval.py run --dataset eval/codau_vs_khongdau/cdkd_v1.yaml --mode echo --repeats 1 --output eval/codau_vs_khongdau/results/echo.json
# chỉ gpt-4o-mini (profile mini_only: tắt cascade + junk gate), 3 lượt, có trace
TRACING_ENABLED=1 TRACING_PROJECT=cdkd-mini \
  python eval/ar12/act_eval.py run --dataset eval/codau_vs_khongdau/cdkd_v1.yaml --mode live --profile mini_only --repeats 3 --workers 4 --max-usd 0.25 --output eval/codau_vs_khongdau/results/live_mini_x3.json
python eval/codau_vs_khongdau/compare.py eval/codau_vs_khongdau/results/live_mini_x3.json --markdown
```

## Kết quả 2026-12-15 (@6b9a22e + bộ này)

**Echo ($0)** — LLM giả trả đúng, chỉ đo code: có dấu 50/50, không dấu **47/50**. 3 cặp ready rớt vì CODE đọc câu
không dấu kém (không phải model): AR12_16 ("5 chien dich tieu nhieu ngan sach nhat"), AR12_23 ("ROAS doi soat duoi
0.8"), AR12_28 ("doanh thu sau doi soat voi Sales").

**Live chỉ gpt-4o-mini × 3 lượt** (chạy trước khi có profile: RAG tắt từ `.env` cũ, tức `mini_only` + RAG off; 2 nhánh cùng cấu hình nên so cặp vẫn hợp lệ) ($0.124, 300 câu-lượt, $0.00041/câu-lượt, p50 2.0s):

| Nhãn | Có dấu | Không dấu | Chênh |
|---|---|---|---|
| ready | 57/75 = 76.0% | 53/75 = 70.7% | −5.3 điểm % |
| needs_clarification | 36/45 = 80.0% | 44/45 = 97.8% | +17.8 điểm % |
| unsupported | 29/30 = 96.7% | 27/30 = 90.0% | −6.7 điểm % |
| **Tổng** | **122/150 = 81.3%** | **124/150 = 82.7%** | **+1.3 điểm %** |

Cặp tệ đi khi bỏ dấu: 4 (3 là lỗi code ở trên + AR12_75) · tốt lên: 5 · không đổi: 41.

**Kết luận.**
1. Với gpt-4o-mini, **không đo được** chênh lệch tổng do bỏ dấu (4 vs 5 cặp lệch, n = 50 → nhiễu). Câu "không dấu
   giảm ~3%" (lấy từ so 2 nhóm câu KHÁC nhau ở baseline) **không đứng vững** khi so cùng câu.
2. Phần chênh thật, tất định: **3/25 câu ready rớt vì code** (regex đọc kỳ / chỉ số / ngưỡng cần dấu). Sửa được bằng
   đọc bản bỏ dấu (`folded_regex`), là sửa chung, không vá từng câu.
3. Mini-only ~82% cả 2 bản; phần còn lại là mini rụt rè / chập chờn (hỏi lại thay vì ready), bất kể dấu — đó là lý
   do app có cascade lên gpt-4.1-mini.

Trace từng lượt: Phoenix project `cdkd-mini`.

## Sửa 2026-12-15: thêm dấu cho từ nghiệp vụ trong normalizer ($0)

`catalog/aliases.yaml` → `unaccented_words` thêm: chiến dịch, đối soát, báo cáo, nền tảng, toàn bộ, tất cả, chỉ lấy /
xét / tính / xem ("chi" đứng một mình giữ nguyên vì là chi phí / chi tiêu; "tru" giữ nguyên cho guard hỏi lại).
Bài học: thêm dấu phải đủ cặp — chỉ thêm "đối soát" làm AR12_102 rớt ("ROAS nen tang bao cao" vs "ROAS sau đối
soát" lệch nhau) → thêm luôn "báo cáo" / "nền tảng".

Echo: không dấu **47/50 → 50/50**, AR12 107/107, HO1 106/106, pytest xanh. Chưa đo live.
