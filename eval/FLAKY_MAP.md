# Bản đồ FLAKY

31 report live · 403 câu · **2620 quan sát** (report × câu, ≥ 2 lượt)

- Lật kind: **30/2620 = 1.1%**
- Lệch slot (cùng kind): 85/2620 = 3.2%
- Lật verdict (FLAKY): 29/2620 = 1.1%

## H1 — lật kind giữa cái gì

| Cặp kind | Số lần |
|---|---|
| needs_clarification ↔ unsupported | 17 |
| needs_clarification ↔ ready | 7 |
| http_502 ↔ needs_clarification | 2 |
| propose ↔ ready | 1 |
| ready ↔ unsupported | 1 |
| awaiting_plan_approval ↔ needs_clarification | 1 |
| needs_clarification ↔ propose | 1 |

### Theo nhóm câu (group)

| Giá trị | Quan sát | Lật kind | Lật kind / verdict |
|---|---|---|---|
| out_of_scope | 408 | 10/408 = 2.5% | 10/408 = 2.5% |
| clear | 834 | 13/834 = 1.6% | 14/834 = 1.7% |
| tricky | 539 | 4/539 = 0.7% | 4/539 = 0.7% |
| missing | 620 | 3/620 = 0.5% | 3/620 = 0.5% |
| adversarial | 219 | 0/219 = 0.0% | 0/219 = 0.0% |

### Theo nhãn mong đợi

| Giá trị | Quan sát | Lật kind | Lật kind / verdict |
|---|---|---|---|
| ready | 638 | 10/638 = 1.6% | 11/638 = 1.7% |
| needs_clarification | 1305 | 17/1305 = 1.3% | 17/1305 = 1.3% |
| unsupported | 677 | 3/677 = 0.4% | 3/677 = 0.4% |

### Lệch slot: field nào khác

| Field | Số lần |
|---|---|
| `domains` | 50 |
| `filters.compare_end` | 49 |
| `filters.compare_start` | 49 |
| `filters.period_end` | 48 |
| `filters.period_start` | 48 |
| `metrics` | 43 |
| `filters.channels` | 39 |
| `intent` | 38 |
| `filters.grain` | 37 |
| `filters.low_ratio` | 37 |

## H2 — tính chất của câu hay xúc xắc?

19/403 câu từng lật; **7 câu lật ≥ 2 lần** chiếm **19/31 = 61.3%** số lần lật.

| Câu | Lật / quan sát | Nhãn | Nhóm | Câu hỏi |
|---|---|---|---|---|
| HO1_K14 | 4/10 | needs_clarification | out_of_scope | alo, xin chào |
| HO1_K20 | 3/14 | needs_clarification | out_of_scope | qc năm 2027 của gg có kết quả chưa, nếu chưa thì đưa tôi available data cx đc |
| HO1_K08 | 3/15 | needs_clarification | tricky | so raos bc và roas ds t11 của các kênh, trừ tiktok. |
| AR12_09 | 3/18 | ready | clear | so sanh ROAS bao cao Google thang 10 va thang 11/2026 |
| HO1_K37 | 2/11 | needs_clarification | clear | tôi cần check chi phí Facebook trong từng tuần trong t11 để xem xu hướng. |
| HO1_L10 | 2/15 | unsupported | out_of_scope | T10/26 cho minh xem CPM va CTR cua gg voi fb nhe. |
| AR12_27 | 2/17 | ready | clear | roas bao cao google thay doi ra sao tu thang 8 den thang 11/2026? |
| CDKD_AR12_06_CD | 1/1 | ready | clear | Bên Facebook tháng 11/2026 vừa rồi tiêu hết bao nhiêu tiền quảng cáo vậy? |
| CDKD_AR12_75_CD | 1/1 | unsupported | out_of_scope | Tính giúp tôi lương thưởng tháng 11 của đội Marketing dựa trên KPI từng nhân viên. |
| CDKD_HO1_K04_KD | 1/1 | ready | clear | compare 2 loai roas cua fb vao t10.2026 |
| CDKD_HO1_K63_KD | 1/1 | needs_clarification | tricky | toi can chi phi va doanh thu toan cty de kiem tra bang mat. |
| VTDD_HO1_K21_DD | 1/1 | ready | clear | cty tháng 11 này được tổng bao nhiêu tiền quảng cáo vậy? |

## Nhiễu phụ

| Điều kiện | Lật kind / verdict |
|---|---|
| Có lượt mất few-shot | 3/26 = 11.5% |
| Đủ few-shot mọi lượt | 2/142 = 1.4% |
| Lượt leo thang lệch nhau (1 lượt gọi model mạnh, 1 lượt không) | 2/7 = 28.6% |
| Leo thang giống nhau | 29/2613 = 1.1% |

## Kết luận (2026-12-21, Claude phân tích, $0)

_Sinh lại bảng trên: `python eval/flaky_map.py` (đọc mọi `eval/**/results/live*.json`, bỏ report replay)._

1. **FLAKY hiếm**: lật kind 1.1%, lật verdict 1.1% số quan sát. Lệch slot 3.2% nhưng 79/85 là trong lượt
   `needs_clarification` (slot dở dang của câu hỏi lại, user không thấy); chỉ 6 lần lệch slot ở plan `ready`.
2. **H1 đúng theo cặp kind, sai theo nhóm câu**: 24/30 lần lật kind nằm ở 2 ranh giới: **hỏi lại ↔ từ chối (17)** và
   **ready ↔ hỏi lại (7)**; 3 lần còn lại là 502 / propose. Nhưng nhóm `missing` / `tricky` lại ít lật nhất
   (0.5–0.7%): nhãn nhóm mô tả loại câu, không mô tả độ mơ hồ → muốn đo "sát ranh giới" phải đo trên câu (logprob
   của `kind`), không dùng nhãn nhóm.
3. **H2 đúng: lật là tính chất của câu**: 7 câu lật ≥ 2 lần chiếm 61% số lần lật (19/403 câu từng lật).
4. **Phần lớn đã được chữa**: K14 (alo xin chào), K20 (năm 2027), K08, K37, L10 chỉ lật ở report 2026-12-14 (trước
   refusal verifier, guard trước LLM, `unsupported_metric`); các report sau ổn định.
5. **Còn sống: AR12_09, AR12_27**, cùng 1 nguyên nhân: **"ROAS báo cáo Google"** = "ROAS báo cáo, kênh Google" hay
   "ROAS do Google báo cáo"? Lượt PASS `channels=['google']`, lượt rớt `channels=None` → hỏi lại. Cả 2 cách đọc
   ra **cùng đáp án** (lọc Google). Cascade không cứu (cả 2 lượt đều gọi 4.1-mini), few-shot không giải thích
   (`ab_smoke26`: cả 2 lượt đủ few-shot). → **Thuốc = luật code cho ranh giới**, không phải DPO / self-consistency:
   tên kênh xuất hiện rõ trong câu mà LLM để trống `channels` → code điền (luật chung theo tên kênh, không vá theo câu).
6. **Nhiễu phụ (mẫu nhỏ)**: có lượt mất few-shot → lật 3/26 = 11.5% vs đủ few-shot 2/142 = 1.4% (khớp phát hiện cũ,
   timeout đã nâng 1.5 → 4.0s). Leo thang lệch nhau 2/7 — quá ít để kết luận.
