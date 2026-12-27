# Đặc tả luật chọn biểu đồ cho dashboard

> **Người đọc:** nhóm backend (agent chọn biểu đồ) và frontend (dashboard dự phòng).
> **Trạng thái:** `chart_choice` được ghi trong [api_contract.md](api_contract.md#chartchoice--144148) và dùng ở Gate 2 và màn Manager. `DASHBOARD_LLM` mặc định tắt đến khi đánh giá theo #144.
> **Bản cài đặt dự phòng ở frontend:** [web/lib/dashboard-rules.ts](../web/lib/dashboard-rules.ts), đã dùng đúng các ngưỡng trong tài liệu này.

## 1. Mục tiêu

Dashboard của report phải chọn biểu đồ **theo ý câu hỏi**, đồng thời tránh biểu đồ sai nghĩa như donut cho ROAS hoặc line cho báo cáo chỉ có 2 kỳ.

```
allowed_charts(report)          → danh sách biểu đồ hợp lệ      (luật cứng, code, mục 3–6)
LLM(câu hỏi, danh sách)         → { id, intent }                 (chỉ được chọn trong danh sách)
check_choice(id, danh sách)     → hợp lệ? nếu không: default_chart(danh sách, intent)   (luật mềm, mục 7)
```

Hai tầng luật (theo cách của Draco, University of Washington, 2018):

| Tầng | Là gì | Vi phạm thì |
|---|---|---|
| **Luật cứng** | Toán học và kiểu dữ liệu | Biểu đồ sai nghĩa → **loại khỏi danh sách** |
| **Luật mềm** | Thứ tự ưu tiên theo ý định câu hỏi | Biểu đồ đúng nhưng chưa hợp nhất → chỉ dùng để chọn dự phòng |

LLM **không bao giờ** được vẽ biểu đồ ngoài danh sách luật cứng trả về.

## 2. Phân công

| Việc | Ai |
|---|---|
| Dashboard dự phòng theo luật này (`buildDashboard()`) | Frontend — **đã xong** |
| `allowed_charts`, `check_choice`, `default_chart` | Backend |
| Đưa danh sách vào prompt, LLM trả `{ id, intent }` | Backend (agent) |
| Lưu biểu đồ đã chọn vào report (mục 9) | Backend + cập nhật api_contract.md |
| Mọi `id` ở mục 8 đều dựng được (`allowedCharts()`), `buildDashboard(report, chartId)` đưa biểu đồ được chọn lên đầu | Frontend — **đã xong** |
| Truyền `chart_choice.id` từ report vào `buildDashboard()` | Frontend — Gate 2 và Manager |

## 3. Ngưỡng

Hai bên **phải dùng cùng giá trị**. Đổi ngưỡng thì đổi cả tài liệu này và `web/lib/dashboard-rules.ts`.

| Hằng số | Giá trị | Ý nghĩa |
|---|---|---|
| `MIN_CATEGORIES` | 2 | Dưới 2 nhóm có giá trị → thẻ số, không vẽ biểu đồ |
| `MAX_CATEGORIES` | 10 | Cột / thanh vẽ tối đa 10 nhóm, ghi chú "10/N"; bảng luôn đủ |
| `LINE_MIN_POINTS` | 3 | Line cần ≥ 3 kỳ; 2 kỳ → cột |
| `LINE_MAX_SERIES` | 6 | Bỏ campaign toàn `null`, ưu tiên kỳ gần nhất có số rồi giá trị cao nhất. Nếu vượt giới hạn, ghi "6/N campaign" với N là số campaign có dữ liệu. |
| `DONUT_MAX_SLICES` | 5 | Donut 2–5 phần; nhiều hơn → thanh ngang |
| `HISTOGRAM_MIN_VALUES` | 6 | Histogram cần ≥ 6 giá trị |
| `HISTOGRAM_MAX_BINS` | 6 | Tối đa 6 khoảng chia đều; bước thử lần lượt 0,5 / 1 / 2 / 5 / 10 / 20 / 50 / 100 |
| `SCATTER_MIN_POINTS` | 5 | Scatter cần ≥ 5 điểm có đủ cả 2 giá trị |

## 4. Luật cộng được

Đây là luật bị vi phạm nhiều nhất trong dashboard ROAS.

| Chỉ số | Cộng được? | Lý do |
|---|---|---|
| `ad_spend` | ✅ | Tiền |
| `attributed_revenue` | ✅ | Tiền |
| `reconciled_revenue` | ✅ | Tiền |
| `reported_roas` | ❌ | Tỷ số |
| `reconciled_roas` | ❌ | Tỷ số |
| Chỉ số mới chưa khai báo | ❌ | Mặc định an toàn: coi là không cộng được |

Chỉ số **không cộng được** thì **không** có: donut, cột chồng, thẻ "Tổng", tổng theo kênh.
ROAS chung của một nhóm phải tính lại bằng **Σ doanh thu / Σ chi phí**, không cộng hay lấy trung bình các ROAS (backend đã làm đúng ở `TrendTable.totals`).

Không suy "cộng được" từ đơn vị (`unit == "VND"`): sau này có thể có chỉ số VND mà không cộng được, ví dụ CPA trung bình.

## 5. Luật cứng chung

1. Mỗi trục một đơn vị: không để VND và ratio chung trục, không dùng biểu đồ 2 trục.
2. Giá trị `null` không vẽ và **không coi là 0**.
3. Cột / thanh / đường: trục giá trị bắt đầu từ 0.
4. Bảng (`table`) luôn hợp lệ và luôn đứng cuối danh sách.

## 6. Luật cứng từng loại biểu đồ

| `kind` | Hợp lệ khi | Frontend vẽ được? |
|---|---|---|
| `kpi` | Có ít nhất 1 giá trị | ✅ (thẻ số) |
| `hbar` | ≥ 2 nhóm có giá trị | ✅ |
| `hbar_grouped` | ≥ 2 nhóm; 2 chuỗi **cùng đơn vị** | ✅ |
| `column` | ≥ 2 nhóm có giá trị | ✅ |
| `column_grouped` | ≥ 1 nhóm; 2 chuỗi **cùng đơn vị** (2 kỳ, hoặc 2 chỉ số tiền) | ✅ |
| `diverging_bar` | ≥ 2 giá trị chênh lệch khác null (mốc 0 có nghĩa) | ✅ (thanh ngang `diverging`) |
| `line` | Trục thời gian ≥ 3 kỳ, ≥ 1 chuỗi; tối đa 6 đường | ✅ |
| `donut` | Chỉ số cộng được; 2–5 phần; **mọi phần > 0**; một kỳ | ✅ |
| `histogram` | ≥ 6 giá trị và chia được ≥ 2 khoảng | ✅ (cột) |
| `scatter` | 2 chỉ số định lượng, ≥ 5 điểm | ❌ chưa vẽ → **không đưa cho LLM** |
| `table` | Luôn hợp lệ | ✅ |

**Tỷ trọng theo kênh** (donut / thanh ngang theo kênh) có thêm 3 điều kiện:
- Chỉ số cộng được.
- Bỏ các giá trị bằng 0 trước khi cộng; kênh null gộp vào "Không rõ kênh".
- Số kênh ≥ 2 **và** khác số campaign. Nếu mỗi kênh chỉ có 1 campaign thì biểu đồ trùng ý với biểu đồ theo campaign, nên bỏ.

Donut hợp lệ thì vẫn giữ cả thanh ngang theo kênh trong danh sách, xếp sau donut.

## 7. Ý định câu hỏi → biểu đồ (luật mềm)

| `intent` | Câu hỏi mẫu | Ưu tiên (trái sang phải) |
|---|---|---|
| `single_value` | "ROAS tháng 10 là bao nhiêu?" | `kpi`, `table` |
| `ranking` | "Top campaign theo ROAS" | `hbar`, `hbar_grouped`, `diverging_bar`, `column`, `table` |
| `comparison` | "Chi phí và doanh thu từng campaign", "tháng 10 so với tháng 9" | `column_grouped`, `hbar_grouped`, `hbar`, `column`, `table` |
| `change_over_time` | "ROAS 6 tháng qua" | `line`, `column`, `column_grouped`, `table` |
| `part_to_whole` | "Chi phí chia theo kênh" | `donut`, `hbar`, `table` |
| `distribution` | "ROAS các campaign phân bố thế nào?" | `histogram`, `hbar`, `table` |
| `correlation` | "Chi càng nhiều thì doanh thu càng cao?" | `scatter`, `column_grouped`, `table` |
| `deviation` | "Reported lệch Reconciled bao nhiêu?", "tăng / giảm bao nhiêu so với kỳ trước" | `diverging_bar`, `hbar_grouped`, `column_grouped`, `table` |
| `lookup` | "Liệt kê campaign bị gắn cờ" | `table` |

**Biểu đồ nên tránh** theo từng ý định (phần lớn đã bị luật cứng loại):

| Ý định | Tránh |
|---|---|
| Xếp hạng | Donut, line |
| Thay đổi theo thời gian | Donut, thanh ngang, line 2 điểm |
| Tỷ trọng | Donut cho ROAS |
| Tương quan | Cột nhóm, nếu đã có scatter |

`default_chart(danh sách, intent)`:
1. Duyệt các loại theo thứ tự ưu tiên của `intent`. Chọn biểu đồ đầu tiên trong danh sách có đúng loại đó **và** có `intent` trong `intents` của nó.
2. Không có `intent`, hoặc không biểu đồ nào khớp → biểu đồ đầu tiên không phải `kpi` / `table`.
3. Vẫn không có → phần tử đầu tiên của danh sách.

## 8. Danh sách biểu đồ theo dạng report

`allowed_charts` đi theo **cùng thứ tự nhánh** với `buildDashboard()`: `trend_table` → `metric_table` → `comparisons` → `rows`. Trong mỗi nhánh, danh sách xếp theo thứ tự dự phòng: biểu đồ chính trước, bảng cuối.

Mỗi phần tử: `{ id, kind, intents, title, truncated }`. `id` là khóa ổn định để LLM trả về; `truncated` là số nhóm bị cắt vì vượt giới hạn.

### 8.1. `trend_table` (trend_analysis)

| `id` | `kind` | `intents` | Điều kiện |
|---|---|---|---|
| `trend_latest:kpi` | kpi | single_value | Luôn có |
| `trend_by_campaign:line` | line | change_over_time | ≥ 3 kỳ và ≥ 1 campaign có giá trị; `truncated` = số campaign có dữ liệu vượt giới hạn 6 |
| `trend_by_campaign:column_grouped` | column_grouped | comparison, change_over_time | Đúng 2 kỳ và ≥ 2 campaign có giá trị (kỳ cũ cạnh kỳ mới) |
| `trend_total:line` | line | change_over_time | ≥ 3 kỳ, ≥ 2 campaign, ≥ 3 tổng khác null (1 campaign thì trùng ý với line theo campaign) |
| `trend_total:column` | column | change_over_time, comparison | ≥ 2 kỳ, ≥ 2 campaign, ≥ 2 tổng khác null |
| `trend_latest_by_campaign:hbar` | hbar | ranking, comparison | ≥ 2 campaign có giá trị kỳ mới nhất |
| `{metric}_by_channel:donut` / `:hbar` | donut / hbar | part_to_whole | Luật tỷ trọng theo kênh (mục 6), trên kỳ mới nhất |

Bảng 2 kỳ đến từ câu so sánh 1 nguồn (`compare_period`, 1 chỉ số): không có line, thay bằng cột nhóm từng campaign ở 2 kỳ.

### 8.2. `metric_table` (query / rank / filter metric)

| `id` | `kind` | `intents` | Điều kiện |
|---|---|---|---|
| `metric:kpi` | kpi | single_value | ≥ 1 giá trị |
| `metric_by_campaign:hbar` | hbar | ranking, comparison | ≥ 2 giá trị |
| `{metric}_by_channel:donut` / `:hbar` | donut / hbar | part_to_whole | Luật tỷ trọng theo kênh |
| Bảng 1 dòng = 1 kênh (`group = "channel"`, hỏi "từng kênh") | | | Chỉ có `{metric}_by_channel:hbar` (mặc định, kể cả ROAS và kênh 0 đồng) và `:donut` (chỉ số cộng được, 2–5 kênh cùng dương); không có biểu đồ theo campaign, không histogram |
| `metric_distribution:histogram` | histogram | distribution | ≥ 6 giá trị, ≥ 2 khoảng |

Bảng xếp hạng / lọc **giữ thứ tự của bảng**; bảng chưa xếp thì vẽ từ cao xuống thấp.

### 8.3. `comparisons` (so 2 kỳ)

Chỉ số dùng để vẽ: `reconciled_roas` nếu có, nếu không thì chỉ số đầu tiên.

| `id` | `kind` | `intents` | Điều kiện |
|---|---|---|---|
| `comparison:kpi` | kpi | single_value, comparison | Có dòng ở kỳ đích để dựng thẻ KPI |
| `comparison_by_campaign:column_grouped` | column_grouped | comparison, change_over_time | ≥ 1 campaign có giá trị ở ít nhất 1 kỳ |
| `comparison_drivers:diverging_bar` | diverging_bar | comparison | Chỉ số so sánh là ROAS **và** ≥ 2 campaign có dòng ở **cả 2 kỳ**. Thay đổi chi phí và thay đổi doanh thu của từng campaign (VND): ROAS = doanh thu / chi phí, nên đây là lý do ROAS đổi. Doanh thu theo đúng ROAS đang so: `reconciled_roas` → `reconciled_revenue`, `reported_roas` → `attributed_revenue`. Campaign chỉ có 1 kỳ không vẽ (kỳ thiếu không phải 0), ghi ở chú thích |
| `comparison_diff:diverging_bar` | diverging_bar | deviation, ranking | ≥ 2 `diff` khác null; quá 10 → giữ 10 campaign đổi nhiều nhất (theo trị tuyệt đối) |
| `ad_spend_by_channel:donut` / `:hbar` | donut / hbar | part_to_whole | Luật tỷ trọng theo kênh, trên `rows` của kỳ đích |

### 8.4. `rows` (ROAS 1 kỳ)

Kỳ dùng để vẽ: kỳ mới nhất trong `rows`.

| `id` | `kind` | `intents` | Điều kiện |
|---|---|---|---|
| `roas:kpi` | kpi | single_value | Luôn có |
| `roas_by_campaign:hbar_grouped` | hbar_grouped | deviation, comparison, ranking | ≥ 2 campaign có reported hoặc reconciled ROAS |
| `spend_revenue_by_campaign:column_grouped` | column_grouped | comparison | ≥ 2 campaign (chi phí và doanh thu cùng VND) |
| `spend_vs_revenue:scatter` | scatter | correlation | ≥ 5 campaign — **chưa đưa cho LLM** (frontend chưa vẽ) |
| `roas_distribution:histogram` | histogram | distribution | ≥ 6 reconciled ROAS khác null |
| `ad_spend_by_channel:donut` / `:hbar` | donut / hbar | part_to_whole | Luật tỷ trọng theo kênh |

Mọi nhánh: thêm `detail:table` (`table`, `lookup`) ở cuối. Report không có số liệu → danh sách rỗng.

## 9. Hợp đồng

**Prompt cho LLM** nhận: câu hỏi gốc + danh sách `{ id, kind, intents, title }`. LLM trả:

```json
{ "chart_id": "metric_by_campaign:hbar", "intent": "ranking" }
```

**Field tùy chọn trên `DraftReport` và `PublishedReport`** (ticket cũ có thể không có):

```json
"chart_choice": {
  "id": "metric_by_campaign:hbar",
  "kind": "hbar",
  "intent": "ranking",
  "source": "llm"
}
```

| Field | Ý nghĩa |
|---|---|
| `id`, `kind` | Biểu đồ được chọn, **luôn** nằm trong `allowed_charts` |
| `intent` | Ý định LLM đọc được (một trong mục 7) |
| `source` | `"llm"`: LLM chọn hợp lệ · `"fallback"`: LLM lỗi / chọn ngoài danh sách → `default_chart` |

**Frontend xử lý** (`buildDashboard(report, chart_choice?.id)` trong [web/lib/dashboard-rules.ts](../web/lib/dashboard-rules.ts)):

- `id` là một biểu đồ ở mục 8 → biểu đồ đó lên đầu, làm biểu đồ chính. Biểu đồ mặc định **cùng dữ liệu** (cùng phần trước dấu `:`, vd `ad_spend_by_channel:donut` khi chọn `ad_spend_by_channel:hbar`) bị thay; dashboard tối đa **2 biểu đồ**.
- `…:kpi`, `detail:table`, `id` lạ, hoặc không có `chart_choice` → dashboard mặc định. Thẻ số và bảng chi tiết luôn có sẵn trên màn hình.

Dashboard mặc định (khi không có `chart_choice`) chỉ hiện một phần danh sách mục 8. Nguyên tắc: **biểu đồ 1 trả lời câu hỏi, biểu đồ 2 cho biết vì sao / bao nhiêu tiền**; không vẽ lại cùng số liệu bằng hình khác.

| Dạng report | Mặc định | Chỉ hiện khi được chọn |
|---|---|---|
| `trend_table` | line theo campaign, cột tổng mỗi kỳ. 2 kỳ: `trend_by_campaign:column_grouped`, rồi theo kênh nếu cộng được; 2 cột tổng chỉ lặp lại số ở Overview nên chỉ hiện khi được chọn | `trend_total:line`, kỳ mới nhất theo kênh / theo campaign khi đã có line |
| `metric_table` | thanh theo campaign, rồi theo kênh nếu chỉ số cộng được **và** bảng có đủ campaign (`query_metric`, xếp theo `campaign_id`) | histogram; theo kênh của bảng xếp hạng / đã lọc (chỉ có một phần campaign → tỷ trọng dễ hiểu nhầm là của toàn bộ) |
| `comparisons` | cột nhóm 2 kỳ, rồi `comparison_drivers` (so ROAS) hoặc thanh chênh lệch (chỉ số khác, hoặc < 2 campaign chạy cả 2 kỳ) | thanh chênh lệch khi đã có `comparison_drivers` (= hiệu 2 cột ở biểu đồ 1), theo kênh |
| `rows` | thanh nhóm Reported / Reconciled ROAS, cột chi phí và doanh thu | theo kênh (= cộng lại chi phí ở biểu đồ 2), `roas_distribution:histogram` |

Mỗi dashboard kèm `scope` (chỉ số, kỳ, số campaign) để màn hình ghi rõ thẻ số nói về cái gì, vd "Tháng 9/2026 · 3 campaign". Báo cáo so sánh có `rows` của cả 2 kỳ: thẻ số và câu kết luận lấy **kỳ đích** (`mainPeriod()`).

## 10. Ví dụ đầu vào → đầu ra

| Report | `allowed_charts` (bỏ `kpi`, `table`) | `default_chart` |
|---|---|---|
| `metric_table` chi phí, 7 campaign, 4 kênh | `metric_by_campaign:hbar`, `ad_spend_by_channel:donut`, `ad_spend_by_channel:hbar`, `metric_distribution:histogram` | ranking → hbar campaign; part_to_whole → donut |
| `metric_table` reconciled ROAS, 7 campaign | `metric_by_campaign:hbar`, `metric_distribution:histogram` — **không có donut** | part_to_whole (không khớp) → hbar campaign |
| `trend_table` 4 kỳ, 7 campaign | `trend_by_campaign:line` (`truncated` = 1), `trend_total:line`, `trend_total:column`, `trend_latest_by_campaign:hbar` | change_over_time → line campaign |
| `trend_table` 2 kỳ (so sánh 1 nguồn) | `trend_by_campaign:column_grouped`, `trend_total:column`, `trend_latest_by_campaign:hbar` — **không có line** | change_over_time / comparison → `trend_by_campaign:column_grouped` |
| `rows` ROAS 1 kỳ, 7 campaign | `roas_by_campaign:hbar_grouped`, `spend_revenue_by_campaign:column_grouped`, `roas_distribution:histogram`, `ad_spend_by_channel:donut` / `:hbar` | ranking / deviation → hbar_grouped |
| `comparisons` reconciled ROAS, 3 campaign chạy cả 2 kỳ | `comparison_by_campaign:column_grouped`, `comparison_drivers:diverging_bar`, `comparison_diff:diverging_bar`, `ad_spend_by_channel:…` | comparison → column_grouped; deviation / ranking → `comparison_diff` |
| `comparisons` chi phí, 3 campaign | như trên, **không có** `comparison_drivers` | deviation / ranking → `comparison_diff` |

## 11. Tiêu chí chấp nhận cho backend

- [ ] Chỉ số ROAS không bao giờ có `donut` hay biểu đồ tổng theo kênh.
- [ ] `trend_table` có < 3 kỳ không có `line`.
- [ ] `trend_by_campaign:line` bỏ chuỗi toàn `null`; nếu > 6 campaign còn lại thì `truncated` = số campaign còn lại − 6.
- [ ] Donut chỉ xuất hiện khi có 2–5 kênh, mọi kênh > 0.
- [ ] `comparison_drivers` chỉ có khi so ROAS và ≥ 2 campaign có dòng ở cả 2 kỳ.
- [ ] `check_choice` trả về rỗng / lỗi với id không có trong danh sách (ví dụ LLM chọn `reconciled_roas_by_channel:donut`).
- [ ] LLM lỗi hoặc chọn sai → `chart_choice.source = "fallback"`, biểu đồ lấy từ `default_chart`.
- [ ] Danh sách luôn kết thúc bằng `detail:table`; report rỗng → danh sách rỗng.
- [ ] `scatter` không có trong danh sách gửi LLM cho tới khi frontend vẽ được.

## 12. Đánh giá trước khi bật cờ (#144)

Chạy câu hỏi trên môi trường thử nghiệm với dữ liệu đủ để các biểu đồ dự kiến xuất hiện. Dùng cùng một báo cáo đã tính để so lựa chọn của `model_classify` và biểu đồ chính khi gọi `buildDashboard(report)` không truyền ID. Người chấm kiểm tra biểu đồ có trả lời đúng ý câu hỏi hay không. Với câu hỏi tra cứu, chấm cả bảng chi tiết có sẵn trong dashboard.

| Loại báo cáo | Câu hỏi mẫu | Kết quả để đối chiếu |
|---|---|---|
| `query_metric` | “Chi phí quảng cáo tháng 10/2026 chia theo kênh thế nào?” / “Campaign nào chi nhiều nhất tháng 10/2026?” | Tỷ trọng theo kênh / thanh theo campaign |
| `rank_metric` | “Top 5 campaign chi nhiều nhất tháng 10/2026?” / “5 campaign có Reconciled ROAS thấp nhất tháng 10/2026?” | Thanh theo campaign giữ thứ tự xếp hạng của bảng |
| `filter_metric` | “Những campaign nào có Reconciled ROAS dưới 2 trong tháng 10/2026?” / “Chi phí của từng campaign có chi từ 250 triệu trở lên tháng 10/2026?” | Bảng tra cứu / thanh theo campaign thuộc tập đã lọc |
| `trend_analysis` | “Tổng chi phí quảng cáo từng tháng từ tháng 8 đến tháng 10/2026 biến động thế nào?” / “Chi phí từng campaign thay đổi thế nào trong ba tháng đó?” | Line tổng / line theo campaign |
| `compare_period` | “Chi phí từng campaign tháng 10/2026 so với tháng 9/2026 thế nào?” / “Campaign nào có chi phí tăng hoặc giảm nhiều nhất giữa hai tháng đó?” | Cột nhóm hai kỳ / thanh chênh lệch |
| `compare_period` ROAS | “ROAS tháng 10 so với tháng 9 theo campaign?” / “Vì sao Reconciled ROAS tháng 10 giảm so với tháng 9?” | Cột nhóm hai kỳ / thay đổi chi phí và doanh thu |
| UC03 | “Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?” / “Phân phối Reconciled ROAS giữa các campaign tháng 10/2026 như thế nào?” | Thanh nhóm hai ROAS / histogram khi đủ dữ liệu |

Ghi lại tỷ lệ lựa chọn qua validator (mục tiêu ≥ 90%), tỷ lệ dùng fallback, độ phù hợp với câu hỏi của cả hai cách, số biểu đồ sai dữ liệu tới Gate 2 (mục tiêu 0) và thời gian tăng thêm mỗi báo cáo. Kiểm tra Analyst và Manager thấy cùng biểu đồ chính sau publish. Fixture chung ở `tests/fixtures/chart-rules.json` kiểm luật cứng và ca biên, còn bảng câu hỏi trên dùng cho lượt đánh giá LLM thật.

## 13. Nguồn tham khảo

- Gene Zelazny, *Say It With Charts* (McKinsey): xác định ý cần nói trước khi chọn biểu đồ; 5 kiểu so sánh.
- Financial Times, *Visual Vocabulary*: 9 nhóm ý định (chênh lệch, tương quan, xếp hạng, phân phối, thời gian, độ lớn, phần–tổng…).
- Cleveland & McGill (1984): mắt đọc vị trí và độ dài chính xác hơn góc và diện tích → ưu tiên cột / thanh hơn donut.
- Mackinlay, APT (1986) và Tableau *Show Me* (2007): chọn biểu đồ theo kiểu dữ liệu.
- Moritz và cộng sự, *Draco* (IEEE VIS 2018): luật cứng + luật mềm có trọng số.
- Microsoft *LIDA* (2023), *nvBench / NL2VIS* (2021): LLM chọn biểu đồ từ câu hỏi, code kiểm tra lại.
