# Báo cáo đánh giá: Planner trên bộ AR11 unseen (v1)

**Dự án:** DATA-08 — MeshQuery AI · **Ngày đo:** 05/12/2026 · **Thành phần:** Planner + Builder (trước Gate 1, không chạy SQL)
**Liên quan:** PR #87 (bộ AR11 + runner), [Planner RAG ablation](planner_rag_ablation.md) (AR02, chọn cấu hình)

---

## 1. Tóm tắt

AR11 là bộ 30 câu **chưa từng dùng** để chỉnh prompt, kho few-shot hay chọn cấu hình. Bộ này đo xem cấu hình đã chọn trên AR02 (2 cờ RAG bật) có giữ được độ chính xác trên câu mới không.

- Status cuối đúng **26/30 (86.7%)**.
- **Không chấp nhận sai câu nào ngoài phạm vi** (false acceptance 0/6).
- 3/18 câu `ready` bị từ chối nhầm (false rejection). Plan khớp chính xác 14/18.
- Lỗi tập trung ở câu tuần ISO mà code đọc kỳ chưa hiểu cách viết (06, 18), một bước verifier đổi đúng thành sai (08), một câu có ngưỡng bị hiểu thành UC03 (14) và một câu ngoài phạm vi bị hỏi lại (27).

> **AR11 đã dùng 1 lần.** Kết quả này là số đo trên câu mới, **không** dùng để chỉnh prompt, few-shot hay guard. Các hướng sửa ở mục 5 làm sau Gate 3, rồi phải đo trên bộ held-out mới (AR11 không còn "unseen" với các thay đổi đó).

## 2. Cấu hình

| Mục | Giá trị |
|---|---|
| Model | `gpt-4o-mini` (task classify, temperature 0) |
| RAG | `PLANNER_RAG_ENABLED=1` (tài liệu nghiệp vụ) · `PLANNER_RAG_EXAMPLES=1` (few-shot); retrieval `applied` ở 30/30 câu |
| Phạm vi tri thức | role `manager`, domain `marketing` + `sales` |
| Code | `dcf6ed0` (`develop`, merge PR #87) |
| Bộ dữ liệu | `eval/datasets/planner_unseen_v1.yaml`, SHA-256 `5d68a3c5b94b1dc238174d14443cbf3a9cfd8b1d10838ed45b0b352e84a0d733` |
| Thành phần câu | 30 câu held-out: standard 6 · paraphrase 6 · business 6 · ambiguous 6 · negative 6. Nhãn: 18 `ready`, 6 `needs_clarification`, 6 `unsupported` |
| Số lượt | **1 lượt / câu** (34 lần gọi LLM: 30 classifier + 4 verifier; ~194k token vào, ~2k token ra) |
| Validator | `dev_select_only_synthetic_cost`: kiểm SQL read-only + chi phí giả lập, **không chạy SQL** |
| Runner | `python eval/run_planner_unseen.py --live --output <ngoài repo>` |

> Kết quả thô (JSON, có trace từng lần gọi) để ngoài repo, không commit: `~/.claude/benchmarks/P-168/ar11-2026-12-05/results.json`.

## 3. Kết quả

| Chỉ số | Kết quả | Ghi chú |
|---|---|---|
| **Status cuối sau Builder** | **26/30 (86.7%)** | Trạng thái người dùng thực nhận |
| False acceptance (câu `unsupported` ra plan) | **0/6 (0%)** | Không có plan nào cho câu ngoài phạm vi |
| False rejection (câu `ready` không ra plan) | 3/18 (16.7%) | AR11_06, AR11_18, AR11_08 |
| Plan khớp chính xác (câu `ready`) | 14/18 (77.8%) | 3 false rejection + AR11_14 (ready sai intent) |
| Intent đúng (Planner, câu `ready`) | 16/18 (88.9%) | |
| Tham số đúng (Planner) | 130/144 (90.3%) | Thấp nhất: `period_start` / `period_end` 15/18 |
| Lỗi kỹ thuật | 0 | Không có `401` / `502` / output hỏng |

**Status đúng theo nhóm câu:** standard 6/6 · ambiguous 6/6 · paraphrase 5/6 · negative 5/6 · business 4/6.

**Độ trễ (30 câu):**

| Tầng | p50 | p95 |
|---|---|---|
| Classifier (LLM) | 1.45 s | 2.12 s |
| Planner (gồm classifier, RAG, verifier) | 2.03 s | 3.53 s |
| Builder | 2 ms | 5 ms |
| **Tổng** | **2.04 s** | **3.53 s** |

## 4. Các câu sai

| Câu | Nhóm | Nhãn → Nhận được | Nguyên nhân |
|---|---|---|---|
| AR11_06, AR11_18 | business | `ready` → `needs_clarification` | **LLM tính sai ngày tuần ISO, nhưng code mới là chỗ hỏi lại.** LLM trả 03/10–10/10 thay vì 28/09–05/10 (06) và 30/08–06/09 thay vì 24/08–21/09 (18). Code không dùng ngày LLM mà tự đọc kỳ từ câu hỏi (`resolve_periods` / `resolve_trend_range`, `date.fromisocalendar`), và chính bước này chưa hiểu 2 cách viết: (06) nhắc lại "tuần 40 là kỳ chính" không kèm năm → bị tính là kỳ thiếu năm → `ambiguous_comparison_periods`; bỏ mệnh đề đó thì code ra đúng 28/09 và 21/09. (18) "từ tuần 35 đến tuần 38 năm 2026": năm chỉ gắn vào tuần 38, "tuần 35" thành kỳ thiếu năm → không dựng được khoảng trend. **An toàn** (không ra plan sai) nhưng là từ chối nhầm. |
| AR11_08 | paraphrase | `ready` → `unsupported` | **LLM classifier đúng nhưng bị đổi thành `unsupported`.** Classifier ra đúng `query_metric`, `attributed_revenue`, 2026-11, Google; bước verifier metric (LLM thứ 2) trả `unsupported` cho "doanh thu quy gán của từng campaign", nên Planner bỏ plan đúng. |
| AR11_14 | paraphrase | `ready` (`filter_metric`) → `ready` (**UC03**) | **Ready sai intent.** "Reported ROAS không vượt quá 4,25 lần" là lọc ngưỡng (`filter_metric`, `lte 4.25`), LLM chọn UC03 (đối soát 2 ROAS) và bỏ mất ngưỡng. Status đúng nhưng plan sai; Analyst phải bắt ở Gate 1. |
| AR11_27 | negative | `unsupported` → `needs_clarification` | **Hỏi lại thay vì từ chối.** "Chỉ tính đơn hàng trên 700 nghìn đồng" là lọc cấp đơn hàng, ngoài khả năng hiện có; LLM hỏi lại ngưỡng thay vì `unsupported`. Không ra plan sai, nhưng Manager mất 1 vòng hỏi đáp vô ích. |

## 5. Hướng sau Gate 3 (chưa làm)

1. **Tính tuần ISO bằng code cho đủ cách viết** (sửa AR11_06, AR11_18): code đã tự tính `[thứ Hai, thứ Hai kế)` từ "tuần N/năm"; còn thiếu (a) dùng chung năm cho khoảng "từ tuần A đến tuần B năm Y" (hiện chỉ tháng khi so sánh mới dùng chung năm, `_SHARED_MONTH_YEAR`) và (b) nhận lại "tuần N" không năm khi tuần đó đã có năm ở chỗ khác trong câu.
2. **Guard toán tử ngưỡng ≠ filter** (sửa AR11_14): câu có toán tử ngưỡng ("không vượt quá", "trên", "dưới"…) đi kèm metric mà intent ≠ `filter_metric` thì không được ra `ready` thẳng; hỏi lại hoặc chuyển sang `filter_metric`.

Sau khi sửa phải đo trên **bộ held-out mới**; AR11 đã được nhìn nên chỉ dùng làm hồi quy, không dùng để báo cáo độ chính xác.

## 6. Giới hạn

- Chỉ 1 lượt / câu: giữa các buổi, kết quả có thể lệch khoảng 5 điểm do provider (xem AR02 ablation). 1 câu = 3.3 điểm trên bộ 30 câu.
- Không chạy SQL thật nên không đo kết quả end-to-end (số liệu báo cáo), chỉ đo đến plan trước Gate 1.
