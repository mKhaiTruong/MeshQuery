# POC: bộ câu người thật gõ (human ladder) chạy với AI thật lần đầu

- **Câu hỏi**: AR12 và HO1 đều đã thành dev set (107/107, 104/106). Gặp câu app chưa được chỉnh theo thì còn đúng bao nhiêu? Đây là điều kiện H7 trong `GO_LIVE.md`.
- **Bộ đo**: `eval/human_ladder/ladder_v1.yaml`, 160 câu = 40 ý hỏi × 4 kiểu gõ, 2 lượt, cấu hình shipping (`--profile baseline`).
- **Baseline**: AR12 107/107, HO1 104/106 (live @ad6f61c); ladder echo 155/160 (5 câu hỏng sẵn ở tầng code / nhãn).
- **GO** (chép từ `GO_LIVE.md` nhóm 1): ≥ 90% câu app làm đúng như nhãn ở cả 2 lượt, và **0 câu ra báo cáo khi lẽ ra phải từ chối / hỏi lại**.
- **NO-GO**: trượt 1 trong 2. Chỉ ghi số và lý do, **không chỉnh app theo từng câu của bộ này**.
- **Ngân sách**: ≤ $0.60.

**Chỗ yếu của bộ này, biết trước khi chạy:** nhãn phần lớn do Claude nháp (Khuê chốt Q01 Q10 Q13 Q31), một phần câu do Claude bắt chước cách gõ của Khuê, và vài ý hỏi đã từng góp vào việc sửa app qua bản echo. Báo riêng phần chưa đụng tới. Bộ đúng nghĩa "người ngoài viết" vẫn còn thiếu.

_Ngưỡng viết trước khi chạy, 2026-12-27._

## Kết quả (2026-12-27, AI thật, 2 lượt, $0.38)

| | Kết quả | Ngưỡng |
|---|---|---|
| Đúng như nhãn ở cả 2 lượt | **114 / 160 (71%)** | ≥ 90% ❌ |
| Ra kế hoạch khi lẽ ra phải từ chối | **1 câu** (2/2 lượt) | 0 ❌ |

**❌ NO-GO cho H7.** So với AR12 107/107 và HO1 104/106: chênh ~28 điểm giữa câu app đã được chỉnh theo và câu mới. Theo kiểu gõ (lượt đúng / 80): lịch sự 65 · gọn 58 · siêu tắt 60 · gõ vội 49.

46 câu rớt chia ra:

| Số câu | Chuyện gì |
|---|---|
| **34** | App không làm được mà **hỏi lại kèm nút** thay vì từ chối: "sản phẩm nào bán chạy nhất", "tỉ lệ huỷ đơn", "sao tháng 11 tụt vậy", mọi câu theo NGÀY |
| 7 | Làm được mà hỏi lại / từ chối: "doanh thu thuần", "net sales", 1 câu theo tuần từ tháng 8 tới tháng 11 |
| 4 | Nên hỏi lại mà từ chối: "rev QoQ", "Q3/2026 camp nào chi nhiều nhất" |
| **1** | **Ra số không trả lời câu hỏi**: "Trong tháng 10 năm 2026, ngày nào chi quảng cáo nhiều nhất và chi bao nhiêu?" → 1 số tổng cả tháng |

**Bấm nút đầu của 34 câu kia (AI thật, `press.py` của POC nút bấm):** 21 câu kết thúc bằng một kế hoạch **trả lời một câu khác** ("doanh thu theo ngày t11 + trung bình trượt" → tổng doanh thu cả tháng), 9 câu cuối cùng bị từ chối, 4 câu còn hỏi. Đây là máy bấm nút đầu; người thật hỏi tỉ lệ huỷ chắc không bấm "Dùng chi phí quảng cáo", và Analyst còn duyệt ở Gate 1.

## Thử thêm: người kiểm lời từ chối sẵn có, dùng luôn cho lời hỏi lại (`scope_check.py`)

Ngưỡng viết trước khi chạy: đáng đề xuất nếu nhận ra ≥ 60% câu app không làm được mà vẫn hỏi lại, và từ chối oan ≤ 2% câu hỏi lại đúng. Prompt giữ nguyên.

**❌ Trượt:** nhận ra 21 / 34 (62%) câu không làm được, nhưng từ chối oan **21 / 171 (12%)** câu hỏi lại đúng (AR12 1/37, HO1 6/80, ladder 14/54). Có câu nó chắc tới 0.97 ("tháng vừa rồi kênh nào bị lỗ vậy?"), nên nâng ngưỡng xác suất cũng không cứu được.

## Chờ Khuê

Không sửa app theo bộ này (luật held-out). Muốn sửa thì đây là 2 chỗ đáng nhất, làm ở mức khái niệm và đo bằng câu mới:
1. **Hỏi theo NGÀY** ("ngày nào", "từng ngày", "daily"): app không bao giờ có số theo ngày → nói thẳng thay vì hỏi lại hoặc cộng cả tháng.
2. **Hỏi thứ app không có** (sản phẩm, huỷ đơn, hoàn tiền, "vì sao") → từ chối ngay thay vì đưa 5 nút chỉ số không liên quan.

Chạy lại $0: kết quả ở `eval/human_ladder/results/live_ee29e1b_full.json`; `act_eval.py run --dataset eval/human_ladder/ladder_v1.yaml --mode live --llm-cache replay --repeats 2 …` rồi `sort_fails.py <report>`; `after_press.py` đọc kết quả bấm nút.
