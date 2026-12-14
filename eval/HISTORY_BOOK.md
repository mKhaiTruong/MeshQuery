# 📕 HISTORY BOOK: câu nghỉ hưu từng PASS nhờ cái gì

Chỉ Claude tra. App không đọc, **không nạp đầu phiên**. Mở khi `eval/stars.py update` in
`⚠️ TƯỚC NGHỈ HƯU` (câu ★≥5 rớt → ★ về 0, quay lại dev set): tìm id câu ở đây để biết
luật / guard / dòng prompt / commit nào từng giúp nó PASS mà có thể đã bị bỏ.

**Bắt buộc ghi** mỗi khi bỏ hoặc sửa một luật có liên quan câu nghỉ hưu (nhất là khi prompt diet):
1 dòng / luật, nguyên văn luật cũ để chép lại được.

| ngày | id câu (bộ) | luật / guard / dòng prompt (nguyên văn) | file | commit bỏ / sửa | ghi chú |
|---|---|---|---|---|---|
| 2026-12-14 | N19 N35 N36 N85 (AR12) | `filter_metric`: “Ánh xạ toán tử theo đúng từ trong câu hỏi: “từ”, “ít nhất”, “tối thiểu”, “không dưới”, “>=” là gte; “trên”, “lớn hơn”, “cao hơn”, “vượt quá”, “hơn”, “vượt”, “>” là gt; “dưới”, “nhỏ hơn”, “thấp hơn”, “ít hơn”, “<” là lt; “tối đa”, “không quá”, “không vượt quá”, “không hơn”, “<=” là lte; “bằng”, “=” là eq. Không chép toán tử từ ví dụ.” | prompts/planner.md | prompt diet (exp/prompt-diet) | code tự đọc lại: `extract_threshold` (capability_parameters.py) |
| 2026-12-14 | N25 N28 N29 (AR12) | `trend_analysis`: “Từ tháng A đến tháng B” gồm cả tháng B: period_start là ngày đầu tháng A, period_end là ngày đầu tháng B+1; ví dụ “từ tháng 8 đến tháng 11/2026” có period_end là "2026-12-01".” | prompts/planner.md | prompt diet | code: `resolve_trend_range` |
| 2026-12-14 | N51 N65 N90 N94 (AR12) | “Quý: Q1 = tháng 1–3, Q2 = 4–6, Q3 = 7–9, Q4 = 10–12; “Q3/2026” có period_start "2026-07-01", period_end "2026-10-01".” | prompts/planner.md | prompt diet | code: `ticket_periods` (quý) |
| 2026-12-14 | (query_metric, không câu nào khớp từ khoá) | “Chỉ dùng metric_scope cho query_metric: campaign nếu yêu cầu từng chiến dịch, total nếu hỏi một giá trị trên tập chiến dịch trong phạm vi nguồn.” + luật dài về `filters.grain` / `metric_scope` (“`filters.grain` biểu thị độ phân giải thời gian, … Sau phân loại, hệ thống dùng mặc định month. `metric_scope` là trường cấp cao nhất … Không đặt `campaign` hay `total` trong `filters.grain`.”) rút còn 1 câu + ví dụ “Tháng 8/2025, tính tổng doanh thu sau đối soát riêng cho từng chiến dịch” → metric_scope campaign | prompts/planner.md | prompt diet | code: `_CAMPAIGN_SCOPE` (planner_validation.py), grain mặc định month |
| 2026-12-14 | N01 N07 N13 N18 N19 N36 N65 N81 N87 N99 N106 (AR12, “tháng 10/2026”) | “Cụm "Tháng 10/2026" đã xác định đủ kỳ: period_start là "2026-10-01", period_end là "2026-11-01".” | prompts/planner.md | prompt diet | code: `resolve_periods` |
| 2026-12-14 | (khoảng ngày) | “Khi Ticket nêu khoảng ngày cụ thể, giữ nguyên ngày bắt đầu và chuẩn hóa ngày kết thúc sang exclusive end.” · “Không trả danh sách domains hoặc metrics chứa giá trị trùng lặp.” | prompts/planner.md | prompt diet | code: `ticket_periods` (date_range) |
| 2026-12-14 | (UC03 + kênh, filter doanh thu) | 2 ví dụ: “Phân tích ROAS gap tháng 7/2025, chỉ TikTok” → UC03 channels ["TikTok"]; “Chiến dịch nào có doanh thu đối soát trên 30 triệu tháng 10/2026?” → filter_metric gt 30000000 | prompts/planner.md | prompt diet | trùng dạng với ví dụ còn giữ |
