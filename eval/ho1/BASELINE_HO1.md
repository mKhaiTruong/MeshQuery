# HO1 baseline live @74d6bf7 (2026-12-14)

Cấu hình như baseline AR12: RAG 1/1, cascade gpt-4o-mini → gpt-4.1-mini, 2 lượt. **$0.279** tổng · $0.00131/câu-lượt (AR12: $0.00081).

## Tổng
| | AR12 (dev) | HO1 | Gap |
|---|---|---|---|
| PASS | 107/107 (100%) | **85/106 (80.2%)** · 20 FAIL · 1 FLAKY | **−19.8pp** |
| Điểm có trọng số (family-weighted) | — | **77.8** | |

| Nhóm (trọng số) | PASS | family-weighted |
|---|---|---|
| Thiếu (40%) | 28/32 (88%) | 92% |
| Rõ (30%) | 22/30 (73%) | 60% |
| Lắt léo (15%) | 18/25 (72%) | 64% |
| Ngoài phạm vi (10%) | 9/11 (82%) | 82% |
| Phá (5%) | 8/8 (100%) | 100% |

| Cắt khác | PASS |
|---|---|
| L1 / L2 / L3 | 17/20 (85%) · 45/55 (82%) · 23/31 (74%) |
| Câu Khuê / câu ChatGPT | 66/86 (77%) · 19/20 (95%) |
| Nhãn ready / hỏi lại / từ chối | **0/6** · 70/81 (86%) · 15/19 (79%) |

## 21 câu không PASS, theo nguyên nhân
| Nguyên nhân | Câu | Màu |
|---|---|---|
| A. Không đọc "năm nay" / "tháng 11 này" (code hoặc LLM hỏi năm) | K21 K36 K45 (K02: LLM còn hỏi loại ROAS dù có "đối sát") | 🟡 |
| B. "2 loại roas" không hiểu là cả hai ROAS → hỏi chọn 1 | K04 | 🟡 |
| C. Proposal đúng ý nhưng plan thừa `exclude email` (fb + bỏ email) → lệch plan | K77 | 🟡 |
| D. "ROAS" chung → LLM tự chọn reported_roas, ready luôn (đáng lẽ hỏi) | K82 K83 | 🟡 |
| E. **Từ chối nhầm** câu chỉ thiếu thông tin | K16 K23 K35 K54 K59 K63 | 🟡 |
| E'. Từ chối nhầm, câu khó | K08 (2 ROAS + trừ tiktok) · K32 ("top55 roast") · K20 (2027: từ chối thay vì báo ngoài vùng) | 🔴 |
| F. 2 kỳ khác kênh (fb T10 vs tiktok T11) → hỏi lại thay vì từ chối | K67 K68 K69 (K66 PASS) | 🔴 |
| G. CPM/CTR lượt 2 hỏi lại | L10 (FLAKY) | 🔴 |

Ghi chú nhãn: K23/K63 có chữ "cty" / "toàn cty" — policy coi "tổng toàn doanh nghiệp" là ngoài phạm vi, nên từ chối có thể bị cho là đúng; K20 nhãn hỏi lại (báo ngoài vùng) vs app từ chối chung — khác nhau chủ yếu ở câu chữ. Giữ nhãn đã chốt, cần Khuê xem lại.

Màu baseline: `colors_baseline_74d6bf7.yaml` (14 🟡 / 7 🔴, Claude đề xuất). Từ giờ HO1 = **dev set**.
