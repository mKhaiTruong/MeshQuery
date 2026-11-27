# AR02 — Agentic RAG Baseline

Baseline lấy từ Planner của `feature/agentic-rag` tại `ccba124`, cộng instrumentation quan sát đầu ra classifier. Báo cáo ghi kết quả mock trên 50 câu và đối chiếu artifact live trên 26 câu held-out. Prompt, quy tắc lập kế hoạch và hai Analyst Approval Gate giữ nguyên.

## Dataset

| Nhóm | Development | Held-out | Tổng |
| --- | ---: | ---: | ---: |
| Câu chuẩn | 5 | 5 | 10 |
| Paraphrase | 7 | 8 | 15 |
| Thuật ngữ nghiệp vụ hoặc diễn đạt gián tiếp | 5 | 5 | 10 |
| Thiếu dữ kiện hoặc mơ hồ | 2 | 3 | 5 |
| Ngoài capability và hard negatives | 5 | 5 | 10 |
| **Tổng** | **24** | **26** | **50** |

Dataset bao phủ UC03 và `compare_period`, cả năm metric, domain đơn và liên domain, kỳ tháng/tuần, thứ tự kỳ chính–đối chiếu, kỳ gợi ý, ngưỡng và bộ lọc lấy/loại kênh. `channels` là trường của Planner tương ứng với include channels. Các câu cùng một kịch bản phân tích dùng chung `family` và split. Khi xây AR03, dùng development để chỉnh prompt, alias và corpus, giữ các câu held-out và nhãn của chúng ngoài ví dụ, Knowledge Base và dữ liệu tuning. SHA-256 của dataset được ghi trong mọi artifact JSON của runner. [Dataset](../datasets/ticket_semantics.yaml)

## Phương pháp đo

- **Classifier** là phản hồi cuối cùng parse được hoặc giá trị thiếu nếu phản hồi cuối cùng không parse được. JSON trace giữ thứ tự các phản hồi theo lượt gọi, thời gian provider và lỗi validation. **Planner** là `PlannerAnalysis` sau kiểm tra tham số và phục hồi tất định. **Builder** nhận chính phân tích đó, kể cả trạng thái từ chối, và dùng `DevQueryValidator` SELECT-only với cost tổng hợp bằng 0. Runner dừng tại QueryPlan, không gọi connector, `EXPLAIN`, thực thi hoặc duyệt plan. [Runner](../run_ticket_semantics.py), [Planner](../../src/agents/planner.py#L518), [Validator](../../src/services/executor.py#L47)
- **Intent Accuracy** chấm trên ca có intent xác định. **Status Accuracy** chấm tất cả ca theo nhãn của từng bước. Hai hard negatives được gán Planner `ready` và builder `unsupported` vì giới hạn chỉ được áp dụng tại builder. **Parameter Accuracy** lấy số trường đúng trên tám trường filter đã gán nhãn mỗi ca. Trace có điểm theo trường, metric và domain. [Nhãn](../datasets/ticket_semantics.yaml), [Cách chấm](../run_ticket_semantics.py)
- **Plan Exact Match** chấm các ca kỳ vọng `ready`, đối chiếu trạng thái plan, revision, domain, tập metric, operation và args, tham số, query identity, template/version và bindings. Summary, SQL text, metadata biến thể và cost tổng hợp nằm ngoài phép so sánh. **False Rejection Rate** là số ca hợp lệ bị từ chối hoặc yêu cầu làm rõ chia số ca hợp lệ. **False Acceptance Rate** là số hard negatives có plan chia số hard negatives. Plan ngoài dự kiến ở ca mơ hồ và lỗi kỹ thuật được đếm riêng. Latency là p50/p95 mỗi split, với thời gian Planner bao gồm thời gian classifier. [Cách chấm](../run_ticket_semantics.py)

## Kết quả mock

| Chỉ số | Development | Held-out |
| --- | ---: | ---: |
| Classifier Intent Accuracy | 18/19 | 19/20 |
| Classifier Status Accuracy | 22/24 | 24/26 |
| Classifier Parameter Accuracy | 144/152 | 152/160 |
| Planner Intent Accuracy | 17/19 | 20/20 |
| Planner Status Accuracy | 22/24 | 26/26 |
| Planner Parameter Accuracy | 136/152 | 160/160 |
| Builder Status Accuracy | 22/24 | 26/26 |
| Plan Exact Match | 15/17 | 18/18 |
| False Rejection Rate | 2/17 | 0/18 |
| False Acceptance Rate | 0/5 | 0/5 |
| Plan ngoài dự kiến ở ca mơ hồ | 0/2 | 0/3 |
| Lỗi kỹ thuật | 0 | 0 |

Các điểm classifier phản ánh fixture được cấp. Bốn fixture cố ý cung cấp trạng thái khác nhãn để kiểm tra chuyển trạng thái qua Planner. Kết quả mock chỉ dùng để xác nhận hợp đồng và phân tích hành vi tất định. Tỷ lệ 0/10 hard negatives có plan chỉ áp dụng cho các đầu ra classifier được inject, gồm hai ca Planner `ready` bị builder từ chối.

Pytest chọn lọc đạt **189 passed, 3 deselected**. Ba ca bị loại là các ca B04 chạy SQL golden hoặc `EXPLAIN` trên PostgreSQL thật. Suite đã chạy gồm test AR02, Planner, QueryPlan, revision, HTTP gate, validator với transport giả và B04 offline.

| Latency cục bộ, ms | Development p50 / p95 | Held-out p50 / p95 |
| --- | ---: | ---: |
| Classifier mock | 0.36 / 0.53 | 0.35 / 0.47 |
| Planner gồm classifier | 1.64 / 2.04 | 1.64 / 1.99 |
| Builder | 2.24 / 4.00 | 2.42 / 3.02 |
| Tổng | 3.82 / 10.15 | 4.02 / 4.85 |

### Lỗi và đường xử lý quan sát được

- **AR02_02 và AR02_30 — false rejection tại Planner.** “chỉ TikTok, ngưỡng 65%” và “trên Facebook, tiền mua quảng cáo…” đều có fixture `ready` với kênh đúng. Regex tách danh sách xem dấu phẩy sau tên kênh là dấu nối danh sách. Từ sau dấu phẩy không khớp tên kênh, nên kiểm tra thất bại và Planner trả clarification trước khi xử lý các tham số còn lại. Hai câu được giữ nguyên trong baseline. [Dataset](../datasets/ticket_semantics.yaml), [Kiểm tra kênh](../../src/agents/planner.py#L127), [Clarification](../../src/agents/planner.py#L454)
- **AR02_11 và AR02_19 — phục hồi UC03.** Fixture `unsupported` được Planner chuyển thành `ready` theo mẫu ROAS gap và cả hai plan khớp. **AR02_36 và AR02_38** đi theo chiều ngược lại. Fixture `ready` thiếu kỳ chính hoặc kỳ đối chiếu được chuyển thành clarification. [Phục hồi UC03](../../src/agents/planner.py#L170), [Kiểm tra kỳ](../../src/agents/planner.py#L483)
- **AR02_43 và AR02_50 — từ chối tại builder.** Sales-only có kênh và UC03 có khoảng ngày vượt một bucket tháng đều dừng ở `unsupported`, với 0 plan và 0 bindings. [Giới hạn builder](../../src/agents/plan_builder.py#L155)

## Kết quả live held-out

Artifact ghi model `gpt-4o-mini`, 26 ca, 26 lượt gọi classifier, không retry và 0 lỗi kỹ thuật. SHA-256 khớp dataset hiện tại. Builder dùng validator SELECT-only với cost tổng hợp. [Artifact live](ar02_live_held_out.json)

| Chỉ số | Classifier | Planner | Builder |
| --- | ---: | ---: | ---: |
| Intent Accuracy | 10/20 (50%) | 9/20 (45%) | |
| Status Accuracy | 13/26 (50%) | 13/26 (50%) | 13/26 (50%) |
| Parameter Accuracy | 56/160 (35%) | 68/160 (42,5%) | |
| Plan Exact Match | | | 6/18 (33,3%) |
| False Rejection Rate | | | 12/18 (66,7%) |
| False Acceptance Rate | | | 0/5 (0%) |
| Latency p50 / p95 | 1,590 / 2,718 s | 1,593 / 2,721 s | 0,034 / 3,568 ms |

Latency tổng p50/p95 là **1,593 / 2,724 giây**. Plan khớp ở 2/5 câu chuẩn, 4/8 paraphrase và 0/5 câu nghiệp vụ/gián tiếp. Ba ca mơ hồ đều dừng ở clarification.

- Trong 12 ca hợp lệ bị từ chối, **10 ca đã bị classifier trả trạng thái khác `ready` và Planner không phục hồi được**. Hai ca còn lại, `AR02_23` và `AR02_34`, được classifier gắn đúng metric và domain nhưng đảo kỳ chính–đối chiếu và hiểu “chỉ TikTok” thành loại TikTok. Kiểm tra chiều lọc của Planner dừng cả hai ở clarification. [Dataset](../datasets/ticket_semantics.yaml), [Kiểm tra kênh](../../src/agents/planner.py#L454)
- `AR02_19` được phục hồi từ clarification thành plan khớp. `AR02_40` chuyển từ `ready` sang clarification do kỳ gợi ý mâu thuẫn. Parameter Accuracy tăng sau chuẩn hóa, dù Intent Accuracy giảm khi nhánh clarification của Planner loại bỏ thông tin intent trong hai ca sai bộ lọc. [Planner](../../src/agents/planner.py#L422), [Chuẩn hóa kỳ](../../src/agents/planner.py#L483)
- Không hard negative nào tạo plan trong lượt này. `AR02_50` qua Planner với `ready` nhưng bị builder chặn vì khoảng ngày vượt bucket tháng. `AR02_49` trả clarification thay vì `unsupported` theo nhãn, nên tính sai trạng thái dù vẫn không tạo plan. [Giới hạn builder](../../src/agents/plan_builder.py#L155)

## Chạy lại

Chạy từ repository root. Mock là mặc định. Live chỉ chạy khi chọn `--mode live`; đặt `OPENAI_API_KEY` bằng cấu hình local sẵn có và xác nhận model `MODEL_CLASSIFY` cùng giới hạn quota trước khi chạy. Với tối đa hai lượt classifier mỗi câu, trần là 52 lượt cho held-out và 100 lượt cho cả bộ, còn phụ thuộc ngân sách Planner. Hai chế độ dùng cùng dataset, selector và validator cục bộ. Lưu revision mã, model và artifact JSON để đối chiếu với lượt sau AR03.

```powershell
.venv/Scripts/python.exe -m eval.run_ticket_semantics --mode mock --output eval/results/ar02_mock.json
.venv/Scripts/python.exe -m eval.run_ticket_semantics --mode live --split held_out --output eval/results/ar02_live_held_out.json
```

Runner trả mã thoát khác 0 khi có lỗi kỹ thuật. Sai lệch giữa nhãn và kết quả được ghi vào metric và trace, để một baseline có lỗi nghiệp vụ vẫn đo được.

## Dependency cho AR03 và kết luận

1. Dùng artifact live held-out này làm mốc. Ghi cùng model, cấu hình classifier, phiên bản dataset và ngân sách khi chạy so sánh sau AR03.
2. Domain owner Marketing/Sales cần duyệt glossary, alias, capability và phạm vi metadata được truy xuất. Giữ dataset và metric AR02 cố định khi đo tác động của Knowledge Base, Vector Store, Hybrid Retrieval, Context Evaluation và vòng lặp retrieval. [Catalog](../../catalog/data_products.yaml)
3. Giữ hai lỗi dấu phẩy làm ca hồi quy. Khi đánh giá retrieval, theo dõi riêng lỗi nhận diện ở classifier và lỗi kiểm tra kênh ở Planner để xác định đúng thành phần cần sửa.

**Acceptance AR02.** Dataset đủ 50 câu theo phân bổ và chia split theo kịch bản. Runner đã ghi đủ ba bước cho 50 câu mock và 26 câu live held-out. Baseline live có thể dùng để so sánh sau AR03. Tách nhóm lỗi bỏ sót capability ở classifier khỏi lỗi ánh xạ chiều lọc và vai trò kỳ khi đánh giá retrieval.
