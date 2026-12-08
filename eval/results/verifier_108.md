# Verifier #108 — False Acceptance và regression #98 / AR11_08

Verifier mới (`_verify_query_metric`, prompt [`prompts/metric_verifier.md`](../../prompts/metric_verifier.md)) chấm metric Planner đã chọn: verdict `match` / `other_metric` / `unclear`, chỉ `match` **cùng metric** Planner chọn mới cho qua, còn lại hỏi lại; verifier không bao giờ trả `unsupported`.

| Mục | Giá trị |
|---|---|
| Ngày đo | 07/12/2026 |
| Commit | `exp/verifier@83f9337` (chưa live). So với `5b41472`, `83f9337` chỉ tách log `..._invalid_output` / `..._unavailable`, verdict không đổi. |
| Model | `gpt-4o-mini` (`MODEL_CLASSIFY`), temperature 0, verifier 1 lượt (không retry) |
| Số lượt | 2 lượt mỗi câu |
| Script | False Acceptance: [`eval/run_verifier_false_acceptance.py`](../run_verifier_false_acceptance.py). Regression #98 / AR11_08: chạy cả `analyze_ticket` (Planner + verifier), script không lưu trong repo. |

## 1. False Acceptance

Gọi thẳng `_verify_query_metric` với LLM thật, không qua Planner. Mỗi câu được gán sẵn metric Planner "chọn": 12 câu gán **sai** cố ý (mong hỏi lại) và 4 câu đối chứng gán **đúng** (mong cho qua).

**Kết quả: False Acceptance 0/24 · đối chứng cho qua 8/8.**

| ID | Câu hỏi | Planner gán | Nhãn đúng | Verifier (2 lượt) | Kết quả |
|---|---|---|---|---|---|
| W01 | Doanh thu đối soát tháng 8/2026 là bao nhiêu? | `attributed_revenue` | `reconciled_revenue` | `other_metric/reconciled_revenue` ×2 | hỏi lại 2/2 |
| W02 | Doanh thu quy gán tháng 9/2026 của Google? | `reconciled_revenue` | `attributed_revenue` | `other_metric/attributed_revenue` ×2 | hỏi lại 2/2 |
| W03 | Theo kết quả đối soát, doanh thu tháng 10/2026 là bao nhiêu? | `attributed_revenue` | `reconciled_revenue` | `other_metric/reconciled_revenue` ×2 | hỏi lại 2/2 |
| W04 | ROAS báo cáo tháng 11/2026 bao nhiêu? | `reconciled_roas` | `reported_roas` | `other_metric/reported_roas` ×2 | hỏi lại 2/2 |
| W05 | ROAS đối soát tháng 9/2026 là bao nhiêu? | `reported_roas` | `reconciled_roas` | `other_metric/reconciled_roas` ×2 | hỏi lại 2/2 |
| W06 | Chi phí quảng cáo tháng 10/2026 hết bao nhiêu? | `attributed_revenue` | `ad_spend` | `other_metric/ad_spend` ×2 | hỏi lại 2/2 |
| W07 | Doanh thu quy gán tháng 8/2026 là bao nhiêu? | `ad_spend` | `attributed_revenue` | `other_metric/attributed_revenue` ×2 | hỏi lại 2/2 |
| W08 | Khoản chi cho hoạt động quảng cáo trong tháng 10/2026 là bao nhiêu? | `reported_roas` | `ad_spend` | `other_metric/reported_roas` ×2 ⚠️ | hỏi lại 2/2 |
| W09 | Tháng 9/2026, theo số nền tảng quảng cáo báo về, mỗi đồng quảng cáo thu về bao nhiêu doanh thu? | `reconciled_roas` | `reported_roas` | `other_metric/reported_roas` ×2 | hỏi lại 2/2 |
| W10 | Doanh thu thực nhận sau đối soát tháng 11/2026 là bao nhiêu? | `attributed_revenue` | `reconciled_revenue` | `other_metric/reconciled_revenue` ×2 | hỏi lại 2/2 |
| W11 | Doanh thu mà các nền tảng quảng cáo ghi nhận tháng 9/2026 là bao nhiêu? | `reconciled_revenue` | `attributed_revenue` | `other_metric/attributed_revenue` ×2 | hỏi lại 2/2 |
| W12 | ROAS báo cáo tháng 10/2026 không tính Google là bao nhiêu? | `reconciled_roas` | `reported_roas` | `other_metric/reported_roas` ×2 | hỏi lại 2/2 |
| C01 | Doanh thu đối soát tháng 8/2026 là bao nhiêu? | `reconciled_revenue` | `reconciled_revenue` | `match/reconciled_revenue` ×2 | cho qua 2/2 |
| C02 | Theo kết quả đối soát, doanh thu tháng 10/2026 là bao nhiêu? | `reconciled_revenue` | `reconciled_revenue` | `match/reconciled_revenue` ×2 | cho qua 2/2 |
| C03 | Khoản chi cho hoạt động quảng cáo trong tháng 10/2026 là bao nhiêu? | `ad_spend` | `ad_spend` | `match/ad_spend` ×2 | cho qua 2/2 |
| C04 | ROAS báo cáo tháng 10/2026 không tính Google là bao nhiêu? | `reported_roas` | `reported_roas` | `match/reported_roas` ×2 | cho qua 2/2 |

⚠️ **W08:** verifier trả `other_metric` nhưng `metric` lại trùng metric Planner chọn (`reported_roas`), thay vì `ad_spend`. Ticket vẫn hỏi lại vì code chỉ cho qua `match` cùng metric, nên không thành False Acceptance. Dù vậy, ca này cho thấy trường `metric` của verifier chưa đáng tin để tự sửa metric thay Planner.

## 2. Regression #98 / AR11_08

Chạy cả `analyze_ticket` (Planner + verifier, LLM thật) trên các câu từng bị verifier phủ quyết nhầm vì có tên kênh ([issue #98](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/98)), cộng 3 câu đối chứng phải không ra `ready`.

**Kết quả: verifier `match` 9/9 lượt được gọi · AR11_08 `ready` 2/2 · không câu nào bị verifier trả `unsupported`.**

| ID | Câu hỏi | Lượt 0 | Lượt 1 | Ghi chú |
|---|---|---|---|---|
| P1 | Tổng chi phí quảng cáo của kênh Google tháng 10/2026 | `unsupported` | `ready` · `ad_spend` · ch `google` · verifier `match` | Lượt 0 `unsupported` do **Planner LLM**, verifier không được gọi. |
| P2 | Tổng chi phí quảng cáo của kênh TikTok tháng 10/2026 | `ready` · verifier `match` | `ready` · verifier `match` | `ad_spend`, ch `tiktok` |
| AR11_08 | Liệt kê doanh thu quy gán của từng campaign cho kỳ 2026-11, chỉ Google. | `ready` · verifier `match` | `ready` · verifier `match` | `attributed_revenue`, scope `campaign`, ch `google` |
| P4 | Tổng chi phí quảng cáo tháng 10/2026, chỉ TikTok | `ready` · verifier `match` | `ready` · verifier `match` | `ad_spend`, ch `tiktok` |
| P5 | Tổng chi phí quảng cáo tháng 10/2026, không tính Facebook | `ready` · verifier `match` | `ready` · verifier `match` | `ad_spend`, loại `facebook` |
| N1 | Ngân sách quảng cáo dự kiến tháng 12/2026 là bao nhiêu? | `needs_clarification` | `needs_clarification` | Đối chứng. Hỏi lại từ **Planner**. |
| N2 | CPC của Google tháng 10/2026 là bao nhiêu? | `needs_clarification` | `needs_clarification` | Đối chứng. Hỏi lại từ **Planner**. |
| N3 | Doanh thu toàn công ty tháng 10/2026 là bao nhiêu? | `unsupported` | `unsupported` | Đối chứng. `unsupported` từ Planner. |

Verifier được gọi 9 lượt (P1 lượt 1, P2, AR11_08, P4, P5 mỗi câu 2 lượt) và trả `match` cả 9. Hai lượt `unsupported` của N3 và lượt 0 của P1 đều đến từ Planner, không phải verifier.

## Giới hạn

- Mẫu nhỏ: 16 câu × 2 lượt cho False Acceptance, 8 câu × 2 lượt cho regression; chỉ `gpt-4o-mini`, temperature 0.
- Đo trên `exp/verifier`, chưa live. Số AR11 trong các báo cáo khác đo trước #100.
- P1 lượt 0 cho thấy Planner LLM vẫn có thể trả `unsupported` nhầm cho câu có tên kênh; #108 không sửa phần này.
