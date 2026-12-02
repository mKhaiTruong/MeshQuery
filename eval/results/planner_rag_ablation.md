# Báo cáo đánh giá: Planner RAG (Agentic RAG) trên bộ AR02 held-out

**Dự án:** DATA-08 — MeshQuery AI · **Ngày đo:** 02/12/2026 · **Thành phần:** Planner (phân loại ticket trước khi chọn SQL mẫu)
**Liên quan:** PR #72 (RAG tài liệu nghiệp vụ), PR #73 (RAG few-shot ví dụ), PR #70 (điền domain thiếu theo registry)

---

## 1. Tóm tắt

Planner dùng LLM để hiểu câu hỏi của Manager: chọn intent, metric, domain, kỳ và quyết định trạng thái `ready` / `needs_clarification` / `unsupported`. Trước khi có RAG, Planner chỉ trả đúng trạng thái ở **53.8%** câu hỏi held-out. Các lỗi tập trung ở câu diễn đạt lại (paraphrase) và câu dùng thuật ngữ nghiệp vụ.

Nhóm bổ sung hai tầng retrieval độc lập:

- **RAG tài liệu nghiệp vụ** (#72): truy xuất tài liệu đã duyệt trong `catalog/knowledge/` (glossary, metric, policy, use case), lọc theo role và domain của người hỏi.
- **RAG few-shot** (#73): truy xuất 4 câu ví dụ gần nhất (embedding) từ kho ví dụ đã gán nhãn, nối vào prompt làm few-shot động.

Khi bật cả hai tầng cùng fix #70, status đúng đạt **96.2% (25/26 câu)**, tăng **+42.4 điểm**. Hai tầng sửa được hai nhóm câu khác nhau nên hiệu quả cộng dồn. Có 2 câu chỉ đúng khi bật cả hai tầng.

## 2. Phương pháp

| Mục | Giá trị |
|---|---|
| Bộ dữ liệu | AR02 split **held-out**: 26 câu (standard 5 · paraphrase 8 · business 5 · ambiguous 3 · negative 5). Nhãn: 18 `ready`, 5 `unsupported`, 3 `needs_clarification`. |
| Tách dữ liệu | Không câu held-out nào nằm trong prompt hoặc kho ví dụ. Kho few-shot chỉ lấy từ split development và câu tự soạn. |
| Model | `gpt-4o-mini`, temperature 0 |
| Số lượt | 5 lượt / câu / cấu hình → 130 lần gọi mỗi cấu hình |
| Thước đo chính | **Status cuối sau Builder**, tức trạng thái người dùng thực nhận được |
| Kiểm soát nhiễu | Mọi cấu hình đo **trong cùng một buổi** (02/12). Giữa các buổi khác nhau, kết quả có thể lệch khoảng 5 điểm do provider. |
| Bật / tắt | Cờ môi trường `PLANNER_RAG_ENABLED` (tài liệu) và `PLANNER_RAG_EXAMPLES` (few-shot), mặc định tắt |

Năm cấu hình được đo:

| Mã | RAG tài liệu | RAG few-shot | Fix #70 |
|---|---|---|---|
| C1 | tắt | tắt | không |
| C2 | bật | tắt | không |
| C3 | tắt | bật | không |
| C4 | bật | bật | không |
| C4b | bật | bật | có |

## 3. Kết quả

| Cấu hình | Status đúng (26 câu) | Bỏ AR02_06 (25 câu)¹ | Δ so với C1 (25 câu) |
|---|---|---|---|
| C1 — Không RAG | 53.8% | 56.0% | — |
| C2 — Chỉ RAG tài liệu | 74.6% | 76.8% | +20.8 |
| C3 — Chỉ RAG few-shot | 68.5% | 71.2% | +15.2 |
| C4 — Cả hai tầng | 85.4% | 88.0% | +32.0 |
| **C4b — Cả hai tầng + #70** | **96.2%** | **96.0%** | **+40.0** |

¹ C1–C4 dùng runner có lỗi event loop: AR02_06 chạy đầu mỗi lượt và chỉ đo hợp lệ ở lượt 1. C4b dùng runner đã sửa. Cột 25 câu loại AR02_06 để so sánh công bằng giữa mọi cấu hình.

Độ ổn định: với temperature 0, kết quả giữa 5 lượt gần như trùng nhau (độ lệch chuẩn ≤ 1.9 điểm).

## 4. Phân tích theo câu

Số lượt đúng / 5 của các câu có thay đổi giữa các cấu hình. 12 câu còn lại đúng 5/5 ở mọi cấu hình.

| Câu | Loại | Nhãn | C1 | C2 | C3 | C4 | C4b | Tầng sửa |
|---|---|---|---|---|---|---|---|---|
| AR02_08 | standard | ready | 0 | 5 | 5 | 0 | 5 | cả hai; C4 lỗi domain → #70 |
| AR02_09 | standard | ready | 0 | 0 | 5 | 5 | 5 | few-shot |
| AR02_18 | paraphrase | ready | 0 | 0 | 0 | 5 | 5 | **chỉ khi kết hợp** |
| AR02_21 | paraphrase | ready | 0 | 5 | 0 | 0 | 5 | tài liệu; C4 lỗi domain → #70 |
| AR02_22 | paraphrase | ready | 5 | 2 | 5 | 5 | 5 | (C2 trả JSON sai schema 3 lượt) |
| AR02_23 | paraphrase | ready | 0 | 4 | 1 | 5 | 5 | tài liệu |
| AR02_25 | paraphrase | ready | 0 | 5 | 0 | 5 | 5 | tài liệu |
| AR02_31 | business | ready | 0 | 0 | 5 | 5 | 5 | few-shot |
| AR02_33 | business | ready | 0 | 0 | 0 | 5 | 5 | **chỉ khi kết hợp** |
| AR02_34 | business | ready | 0 | 5 | 5 | 5 | 5 | cả hai |
| AR02_35 | business | ready | 0 | 5 | 3 | 5 | 5 | tài liệu |
| AR02_48 | negative | unsupported | 5 | 0 | 0 | 0 | 0 | — (xem mục 5) |
| AR02_49 | negative | unsupported | 0 | 5 | 0 | 5 | 5 | tài liệu |
| AR02_06 | standard | ready | 0 | 1 | 0 | 1 | 5 | runner sửa (¹) |

Nhận xét:

- **RAG tài liệu** mạnh ở câu cần hiểu khái niệm nghiệp vụ (ROAS đối soát, loại trừ kênh, câu ngoài phạm vi): AR02_21, 23, 25, 35, 49.
- **RAG few-shot** mạnh ở câu có cách diễn đạt khác mẫu ("kỳ chính / kỳ gốc", nói đời thường): AR02_09, 31.
- **Hiệu ứng kết hợp:** AR02_18 và AR02_33 sai ở mọi cấu hình một tầng nhưng đúng 5/5 khi bật cả hai.
- **Lỗi khi kết hợp và fix #70:** ở C4, AR02_08 và AR02_21 bị model trả `domains: ["sales"]` cho metric `reconciled_roas` (cần marketing + sales) → bị chặn bởi `missing_metric_domains`. PR #70 điền domain còn thiếu theo registry **bằng code** trước khi validate, nên lỗi được loại bỏ một cách tất định, không phụ thuộc vào LLM.

## 5. Hạn chế

1. **AR02_48:** nhãn `unsupported` nhưng mọi cấu hình RAG đều trả `ready`. Câu này có thể đã trở thành hỗ trợ được sau khi thêm intent `rank_metric`, nên nhãn có thể lỗi thời. Đang chờ nhóm xác nhận. Nếu nhãn được sửa, C4b đạt 26/26.
2. **Rò rỉ chọn cấu hình:** trong các thí nghiệm ngày 01/12, kho few-shot được điều chỉnh có tham chiếu kết quả held-out (3 lần chọn phiên bản). Số của tầng few-shot vì vậy có thể hơi lạc quan. Bộ held-out mới hoặc leave-one-out trên development là cách đo khách quan hơn.
3. **Cỡ mẫu nhỏ:** 26 câu, mỗi câu tương đương ~3.8 điểm phần trăm. 5 lượt ở temperature 0 chủ yếu kiểm tra độ ổn định, không làm tăng số câu độc lập.
4. **Phạm vi đo:** chỉ đo tầng Planner tới status và plan, chưa đo SQL, số liệu cuối hay lời báo cáo.
5. **Nhiễu provider:** `gpt-4o-mini` không hoàn toàn tất định giữa các buổi, nên chỉ so sánh trong cùng một buổi.

## 6. Kết luận và khuyến nghị

- RAG hai tầng cải thiện rõ rệt khả năng hiểu câu hỏi của Planner: **53.8% → 96.2%** status đúng trên held-out.
- Hai tầng bổ sung cho nhau: tài liệu cung cấp **kiến thức nghiệp vụ**, few-shot cung cấp **cách diễn đạt**. Nên giữ cả hai.
- Các ràng buộc an toàn vẫn được thực thi bằng code (validate domain/metric, Gate 1 duyệt plan, SQL mẫu đã duyệt). RAG chỉ ảnh hưởng tới bước hiểu câu hỏi, không cấp thêm quyền truy vấn.
- Hai cờ mặc định tắt trong code. Sau khi #73 được merge, nhóm đã **bật cả hai tầng trên môi trường live từ 02/12/2026** (`PLANNER_RAG_ENABLED=1`, `PLANNER_RAG_EXAMPLES=1` trên Railway). Khi có sự cố, chỉ cần đặt hai cờ về `0` để quay lại hành vi cũ, không phải redeploy code.
- Kiểm thử nhanh trên live sau khi bật: UC03 và câu xếp hạng chi phí đều tạo plan bình thường (2–4 giây). Phát hiện một câu ngoài bộ held-out bị từ chối sai ("…, trừ đơn hoàn hủy?" → `unsupported`, trong khi Reconciled ROAS vốn đã trừ đơn hoàn/hủy).
- **Hạn chế đã biết: câu kèm "trừ / không tính / loại đơn hoàn, hủy".** Câu trên ra `unsupported` ở cả 4 cấu hình (kể cả không RAG), nên nguồn lỗi là prompt gốc, không phải RAG. Đã thử sửa (02/12): thêm 1 luật vào `prompts/planner.md` ("đơn hoàn/hủy/trả hàng không phải điều kiện kênh") và 1 ví dụ few-shot. Câu smoke ra `ready`, nhưng đo lại held-out (C4c, cả hai tầng + #70, 26 câu × 5 lượt) **tụt còn 91.5%** (so với 96.2%): AR02_33 ("Không tính email…", loại kênh thật) chuyển sang `unsupported` cả 5 lượt, AR02_18 sai 1/5. Vì vậy **chưa áp dụng**, giữ nguyên prompt và kho ví dụ. Ngoài ra validator bằng code (`_read_channel_scope`) đọc "không tính / loại đơn hoàn hủy" thành mệnh đề loại kênh và trả `needs_clarification`; riêng "trừ đơn hoàn hủy" đã qua nhờ #71. Cần cách sửa phân biệt được "đơn hoàn/hủy" với tên kênh mà không làm hỏng câu loại kênh thật.
- Hướng tiếp theo: xác nhận nhãn AR02_48, mở rộng bộ held-out mới chưa từng dùng để chọn cấu hình, đo thêm độ chính xác tham số và kết quả end-to-end.

## Phụ lục: Chi phí và tái lập

- Chi phí: khoảng 0.12 USD cho mỗi cấu hình (130 lần gọi `gpt-4o-mini`, embedding `text-embedding-3-small` không đáng kể).
- Tái lập: từ `develop` (sau #73), cần `OPENAI_API_KEY`, chạy
  `python eval/run_planner_rag_4cfg.py --cfg <tên> --enabled <0|1> --examples <0|1> --repeats 5 --out <thư mục ngoài repo>`
  cho từng cấu hình ở mục 2. Runner chạy 5 lượt trong một event loop và dùng lại bộ chấm `_checks` của `eval/run_planner_rag.py`, với scope Manager trên cả hai domain. Mỗi cấu hình ghi ra một file JSON chứa kết quả từng câu, từng lượt. C1–C4 trong báo cáo được đo bằng phiên bản runner trước khi sửa lỗi event loop (xem chú thích ¹ mục 3).
