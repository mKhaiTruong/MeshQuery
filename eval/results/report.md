# Evaluation Report — MeshQuery AI (DATA-08)

> Số liệu đo thật trên Planner + Plan Builder (trước Gate 1) và golden SQL UC03. Báo cáo viết tay từ kết quả đã lưu, không chạy lại LLM khi viết.
> Cập nhật 05/12/2026 trên `develop@dcf6ed0`. Cách chạy lại ở cuối báo cáo.
> Pilot 06/12/2026 (52 ticket, backend `3e3e25d`): [`eval/pilot/`](../pilot/) — tóm tắt, danh sách ticket, log sự kiện `ai20k.*`.

## 1. Benchmark Spec

| Mục | Giá trị |
|---|---|
| Thành phần đo | Planner (LLM phân loại intent / metric / kênh / status + code trích kỳ, top N, ngưỡng) → Plan Builder (chọn SQL mẫu, guard SELECT-only). **Không chạy SQL** ở phần Planner; SQL được đo riêng bằng golden SQL. |
| Model | `gpt-4o-mini`, temperature 0 |
| RAG | Bật cả 2 tầng như live: `PLANNER_RAG_ENABLED=1` (tài liệu nghiệp vụ) và `PLANNER_RAG_EXAMPLES=1` (few-shot) |
| Phạm vi tri thức | role `manager`, domain `marketing` + `sales` |
| Validator | `dev_select_only_synthetic_cost`: kiểm SQL read-only + chi phí giả lập |

**Cách chấm:**

| Chỉ số | Định nghĩa |
|---|---|
| **Status đúng** | Trạng thái cuối sau Builder (`ready` / `needs_clarification` / `unsupported`) khớp nhãn. Đây là cái Manager thực nhận. |
| **Plan exact** | Chỉ chấm câu nhãn `ready`: plan sinh ra khớp hoàn toàn plan kỳ vọng (intent, metric, domain, kỳ, kênh, tham số, query). |
| **False acceptance** | Câu nhãn `unsupported` mà vẫn ra plan. Lỗi nguy hiểm nhất (trả lời câu ngoài phạm vi). |
| **False rejection** | Câu nhãn `ready` mà không ra plan (hỏi lại / từ chối nhầm). An toàn nhưng làm Manager mất một vòng. |
| Latency | Thời gian Planner + Builder mỗi câu (gồm classifier, RAG, verifier), p50 / p95. |

## 2. Dataset

| Bộ | Quy mô | Vai trò | Ghi chú |
|---|---|---|---|
| **AR11** (`eval/datasets/planner_unseen_v1.yaml`, PR #87) | 30 câu held-out: standard 6 · paraphrase 6 · business 6 · ambiguous 6 · negative 6. Nhãn: 18 `ready`, 6 `needs_clarification`, 6 `unsupported` | **Số chính của báo cáo** | Chưa từng dùng để chỉnh prompt / few-shot / chọn cấu hình; đo **1 lần**. SHA-256 `5d68a3c5b94b1dc238174d14443cbf3a9cfd8b1d10838ed45b0b352e84a0d733`. |
| **AR02 held-out** | 26 câu (standard 5 · paraphrase 8 · business 5 · ambiguous 3 · negative 5) | So sánh cấu hình RAG (mục 6) | ⚠️ **Đã dùng nhiều lần để chọn cấu hình** và kho few-shot đã được chỉnh có tham chiếu bộ này → số trên AR02 là **lạc quan**, không dùng làm số chính. |
| **Golden SQL UC03** | 9 case: tháng 10 gốc (3) + mở rộng T8–T11 (6, gồm snapshot refund, bỏ Facebook, tháng 7 rỗng) | Kiểm SQL mẫu + đối soát trên 2 PostgreSQL local với tổng tính tay độc lập | Dữ liệu tổng hợp xác định, không gọi LLM. Evidence: [`golden_sql_2026-12-03.json`](../evidences/issue76_seed_coverage/golden_sql_2026-12-03.json), [README](../evidences/issue76_seed_coverage/README.md). |

## 3. Metrics

| Metric | Bộ | Kết quả |
|---|---|---|
| **Status đúng** | AR11 | **26/30 (86.7%)** |
| **False acceptance** | AR11 | **0/6 (0%)** |
| False rejection | AR11 | 3/18 (16.7%) |
| Plan exact | AR11 | 14/18 (77.8%) |
| Latency p50 / p95 | AR11 | **2.0 s / 3.5 s** (Builder chỉ 2 ms / 5 ms) |
| Lỗi kỹ thuật (401 / 502 / output hỏng) | AR11 | 0 |
| Golden SQL khớp tổng tính tay | Golden SQL UC03 | **9/9 (100%)** |

## 4. So sánh theo nhóm (AR11)

| Nhóm | Nhãn | Status đúng | Plan exact | False rejection | False acceptance | p50 |
|---|---|---|---|---|---|---|
| standard | 6 `ready` | 6/6 | 6/6 | 0/6 | — | 2.3 s |
| paraphrase | 6 `ready` | 5/6 | 4/6 | 1/6 | — | 2.1 s |
| business | 6 `ready` | 4/6 | 4/6 | 2/6 | — | 2.2 s |
| ambiguous | 6 `needs_clarification` | 6/6 | — | — | — | 2.0 s |
| negative | 6 `unsupported` | 5/6 | — | — | 0/6 | 1.6 s |

Nhận xét:

- Câu viết chuẩn và câu mơ hồ đúng 100%. Lỗi dồn vào **paraphrase** và **business** (cách viết kỳ / thuật ngữ nghiệp vụ).
- **Không câu ngoài phạm vi nào ra plan.** Câu negative sai duy nhất (AR11_27) là hỏi lại thay vì từ chối, không phải trả lời nhầm.

## 5. Feedback từng case

26/30 câu AR11 đúng status. Các câu sai:

| Câu | Nhóm | Nhãn → Nhận được | Nguyên nhân |
|---|---|---|---|
| AR11_06, AR11_18 | business | `ready` → `needs_clarification` | **Regex đọc kỳ tuần.** Code tự tính tuần ISO đúng (`date.fromisocalendar`) nhưng chưa hiểu 2 cách viết: (06) nhắc lại "tuần 40 là kỳ chính" không kèm năm → bị tính là kỳ thiếu năm; (18) "từ tuần 35 đến tuần 38 năm 2026" → năm chỉ gắn tuần 38. An toàn (không ra plan sai) nhưng từ chối nhầm. |
| AR11_08 | paraphrase | `ready` → `unsupported` | **Verifier #79 phủ quyết câu có tên kênh** (issue #98). Classifier đúng `query_metric` / `attributed_revenue` / Google, verifier metric thấy "chỉ Google" và trả `unsupported`. Sửa ở PR #100 (che tên kênh trước khi gửi verifier). |
| AR11_14 | paraphrase | `ready` (`filter_metric`) → `ready` (UC03) | **Ready sai intent.** "Reported ROAS không vượt quá 4,25 lần" là lọc ngưỡng (`lte 4.25`), LLM chọn UC03 và bỏ mất ngưỡng. Status đúng nhưng plan sai → Analyst phải bắt ở Gate 1. |
| AR11_27 | negative | `unsupported` → `needs_clarification` | **Hỏi lại thay vì từ chối.** Lọc cấp đơn hàng ("chỉ tính đơn trên 700 nghìn") ngoài khả năng hiện có; LLM hỏi lại ngưỡng. Không ra plan sai, nhưng Manager mất một vòng hỏi đáp. |

**Giới hạn đã biết: tên kênh trần.** Guard phạm vi kênh chỉ đọc tên kênh đứng sau từ khóa phạm vi ("chỉ", "riêng", "theo kênh", "không tính", "loại"…). Tên kênh đứng trần ("Chi phí quảng cáo của kênh Google…", "So sánh Google và Facebook…") làm guard hỏi lại "Xác nhận danh sách kênh…". PR #100 thêm "kênh / của kênh / ở kênh / bên"; câu nhắc nhiều kênh không có từ khóa phạm vi vẫn hỏi lại (cố ý, tránh đoán sai phạm vi).

Chi tiết đầy đủ AR11 (cấu hình, trace, hướng sửa): báo cáo `eval/results/planner_ar11_v1.md` ở PR #97.

## 6. Before / After

**Ablation RAG trên AR02 held-out** (26 câu × 5 lượt, cùng buổi 02/12, status cuối sau Builder) — [`planner_rag_ablation.md`](planner_rag_ablation.md):

| Cấu hình | Status đúng |
|---|---|
| C1 — không RAG | 53.8% |
| C2 — chỉ RAG tài liệu (#72) | 74.6% |
| C3 — chỉ RAG few-shot (#73) | 68.5% |
| C4 — cả hai tầng | 85.4% |
| **C4b — cả hai tầng + fix #70** (cấu hình live) | **96.2%** |

C1–C4 dùng runner có lỗi event loop ở AR02_06 (câu chạy đầu mỗi lượt); bỏ câu này thì C1 56.0% → C4b 96.0% (+40.0 điểm). Chi tiết trong file ablation.

**Các mốc Planner:** 62.4 → 67.2 → 96.4 (%). Đây là số nhóm ghi nhận qua các lần đo; **chưa có file evidence tương ứng trong repo**, nên đọc như tham khảo, không so trực tiếp với bảng ablation ở trên.

⚠️ AR02 đã được dùng để chọn cấu hình nên các số ở mục này **lạc quan**. Số đo trên câu mới là AR11 (mục 3): status 26/30 (86.7%) với cùng cấu hình C4b.

## Chạy lại

Chạy từ thư mục gốc repo, bằng Python trong venv của repo.

| Việc | Lệnh | Ghi chú |
|---|---|---|
| AR11 live | `python -m eval.run_planner_unseen --live --output <file .json ngoài repo>` | Gọi OpenAI có tính phí; cần `OPENAI_API_KEY` và 2 cờ RAG = 1 trong env. Bắt buộc có `--output`. Không có `--live` thì chỉ kiểm nhãn offline, không gọi LLM. Kết quả thô 05/12 lưu ngoài repo, không commit. |
| Golden SQL UC03 | `python scripts/run_golden_sql.py` (thêm `--json` để in đủ evidence) | Cần 2 PostgreSQL local đã seed (marketing, sales). Không gọi LLM. |
| Ablation RAG (AR02) | xem "Phụ lục: Chi phí và tái lập" trong [`planner_rag_ablation.md`](planner_rag_ablation.md) | Gọi OpenAI có tính phí. |

> `eval/run_eval.py` / `make eval` là harness mẫu của template AI20K (agent ReAct, bộ `golden_sample.jsonl` 10 case); **không** đo Planner / SQL của MeshQuery.
> Harness này ghi ra `eval/results/template_report.md` (`REPORT_PATH`), không đè báo cáo này.
