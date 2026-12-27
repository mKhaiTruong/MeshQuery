# Câu hợp lệ bị từ chối oan vì không nói chữ "chi phí": ✅ GO (2026-12-27, ~$0.10)

**Vấn đề:** "liệt kê chiến dịch chi hơn 200 triệu", "chiến dịch nào tiêu tốn nhất" bị từ chối bằng câu chung chung.
**Nguyên nhân (đo, không đoán):** 6/6 câu LLM đọc đúng (`ad_spend`), nhưng `_query_metric_issue` không thấy chữ "chi phí" nên từ chối. Lớp LLM soát
lời từ chối không cứu được, vì lần đọc lại vẫn qua đúng luật đó.
**Cách làm:** `planner_metrics._plain_ad_spend` nhận động từ tiêu tiền (chi, tiêu, tốn, ngốn, đốt, xài, "tiền …") khi chữ ngay sau không phải khoản khác
("chi tiền lương", "tốn nhân sự" vẫn từ chối) và câu không nói chuyện kiếm tiền. "Tốn / đốt tiền nhất" = cao nhất. Không đổi prompt.

Hai bộ câu viết và dán nhãn trước khi đo. Bộ B để riêng, chỉ chạy sau khi sửa xong.

| Đo (AI thật, 1 lượt) | Code cũ | Ngưỡng | Code mới |
|---|---|---|---|
| Bộ A: 32 câu hợp lệ bị từ chối | 6 | ≤ 1 | **0** |
| Bộ B: 18 câu hợp lệ bị từ chối | 5 | ≤ 1 | **1** (doanh thu đối soát theo kênh: Sales không có kênh, nhãn đặt sai, vẫn tính là lỗi) |
| 14 câu phải từ chối (A 8, B 6) | 13 | không lọt thêm | **14** |
| AR12 / HO1 / tuần / theo kênh (phát lại) | | 0 🟢 rớt | y hệt, 0 miss |

24 câu có đáp án rõ thành bộ cố định `eval/spending/` (2 lượt: 23 PASS, 0 FAIL, A06 lúc được lúc không: LLM đọc "đốt tiền nhất" thành câu lọc và hỏi ngưỡng).
UI: 2 câu đi trọn vòng, số khớp SQL viết riêng.

**Còn lại:** "chiến dịch nào ROAS báo cáo đẹp hơn thực tế nhiều nhất" ra 1 số ROAS chung, không báo gì (có từ trước, ghi ở `IDEAS.md`).
