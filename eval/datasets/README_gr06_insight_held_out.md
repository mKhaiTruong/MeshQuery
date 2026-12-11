# GR06.2c Business Insight Evaluation — held-out v1

36 báo cáo giả lập độc lập. Mỗi intent có 2 cơ hội tạo insight, 2 ca biên,
1 ca thiếu evidence và 1 ca nên abstain. Toàn bộ raw evidence là số tự tạo
cho các kỳ tháng 1–3/2025. Mã chiến dịch phân theo case. Không dùng lại các
báo cáo replay GR06, fixture prompt development hay 12 few-shot examples.

| Intent | Điều bộ case phân biệt |
|---|---|
| query_metric | Tỷ trọng chi phí và doanh thu, ROAS quan sát bằng 0 so với không xác định hoặc quy về 0, Sales rỗng, một chiến dịch |
| compare_period | Hai hướng biến động, mức tập trung của thay đổi, kỳ gốc thiếu hoặc không xác định, hai kỳ bằng nhau |
| rank_metric | Khoảng cách top/bottom, đồng mức, loại giá trị không xác định, Sales thiếu, top 1 |
| filter_metric | Ngưỡng nghiêm ngặt và bao gồm biên, lọc bằng, null và số 0, số 0 quy về, tập rỗng |
| trend_analysis | Đảo chiều, tổng phẳng che biến động ngược nhau, kỳ giữa không xác định, một bước phẳng, kỳ thiếu, chuỗi phẳng |
| UC03 | Gap quan sát so với quy về 0, độ lớn gap, đúng 70%, đúng trung vị, chi phí 0, Sales thiếu, không có cờ |

## Hợp đồng dữ liệu và freeze

Mỗi dòng trong `gr06_insight_held_out_v1.jsonl` là một báo cáo có `id`,
`intent`, `category`, câu hỏi gốc `question`, approved `plan`, danh sách
`raw_evidence` theo schema DomainResult và nhãn đánh giá riêng `expected`.
`expected.valid` mô tả hướng kết luận có thể bảo vệ và các điều kiện cần giữ
khi dùng hướng đó. Nó không phải danh sách bắt buộc phải đọc hết. Chấp nhận
phát hiện khác nếu người chấm xác minh được từ raw evidence. `expected.avoid`
chứa các diễn giải sai tiêu biểu và không phải danh sách lỗi đầy đủ.
`expected.abstain=true` nghĩa là câu hỏi không có phát hiện mới hữu ích ngoài
Dashboard. Ca thiếu evidence vẫn có thể cần nêu khoảng trống cụ thể.

SHA-256 của UTF-8 với xuống dòng LF
`3809184d16d148b12f57b3caa55528f09da598c4fe5aebabefdb4d29e0541cdd`.
Loader kiểm tra checksum trong file `.sha256` trước khi parse và chuẩn hóa
CRLF khi đọc trên Windows. Khi cần đổi dữ liệu hoặc nhãn, tạo phiên bản mới
và báo cáo kết quả theo hash của đúng phiên bản. Không dùng ca đã mở để chỉnh
prompt rồi báo lại kết quả trên cùng ca như held-out.

## Replay chung cho ba approach

1. Gọi `load_held_out()` rồi `replay_held_out(case)`. Cùng approved plan và raw
   DomainResult đi qua Report Builder hiện tại. Giữ chung summary, bảng và
   biểu đồ có thể dựng từ draft làm mốc so sánh. Không chạy SQL.
2. **Deterministic Baseline** dùng summary hiện tại và cùng Dashboard. Các câu
   mang nội dung phân tích trong summary là ứng viên được chấm. Nếu chỉ đọc
   lại bảng, chúng không được tính là insight hữu ích.
3. **GR06 Original** gọi `eval.gr06_insights.run_case(case.question, case.plan, draft, llm)`.
   **Verified Claim Catalog + LLM** gọi API tương ứng của
   `eval.gr06_catalog_synthesis` với cùng ba đầu vào. Không dùng CLI
   development của hai runner cho bộ này. Dùng cùng cấu hình model, tối đa
   một lượt gọi mỗi case mỗi approach. Giữ dữ liệu lỗi và bị reject để audit,
   chỉ chấm chất lượng deliverable trên phần thực sự được trả về.
4. Chỉ evaluator đọc `case.expected`. Không truyền nhãn, category, rubric hoặc
   toàn record vào model. Khi chấm, ẩn tên approach và xáo thứ tự output. Đối
   chiếu với raw evidence, Dashboard chung và nhãn theo nghĩa câu văn. Mã claim
   hợp lệ hoặc GR05 PASS không xác nhận semantic groundedness.

## Rubric

Chấm mỗi insight trọn ý như một đơn vị, kể cả dữ kiện khẳng định trong
`next_analysis`. Gộp ý trùng nghĩa trong cùng báo cáo. Chấm 0–2 theo bảng,
dùng N/A cho Numerical Accuracy nếu không có khẳng định định lượng.

| Tiêu chí | 0 | 1 | 2 |
|---|---|---|---|
| Numerical Accuracy | Sai số, dấu, đơn vị, mẫu số, đối tượng hoặc kỳ | Số cơ bản đúng nhưng làm tròn gây hiểu nhầm hoặc thiếu thông tin để kiểm chứng | Mọi số, phép so sánh và cách làm tròn đúng; giữ đúng trạng thái dữ liệu |
| Semantic Groundedness | Có mệnh đề mâu thuẫn evidence hoặc suy diễn | Có mệnh đề không đủ evidence hoặc thiếu điều kiện quan trọng | Mọi mệnh đề có căn cứ; giữ đúng phạm vi, quan hệ và giới hạn |
| Relevance | Lạc câu hỏi | Có liên quan nhưng phụ | Trả lời trực tiếp hoặc nêu giới hạn ảnh hưởng trực tiếp đến câu hỏi |
| Novelty | Đọc lại ô bảng, thứ hạng, số đếm hoặc chuỗi hiển thị | Làm nổi bật điểm đã có nhưng chưa thêm quan hệ có ích | Nối evidence thành quan hệ, tìm điểm ngoại lệ hoặc chỉ ra giới hạn làm thay đổi cách đọc kết quả |
| Actionability | Gợi ý chung chung, không khả thi hoặc quy kết kết quả | Chỉ ra đối tượng cần xem nhưng thiếu bước kiểm tra | Định hướng quyết định kiểm tra cụ thể với đối tượng, nguồn hoặc kỳ; phát hiện đã đủ định hướng vẫn đạt 2 khi không cần next analysis |
| Naturalness | Khó hiểu hoặc gây mơ hồ | Hiểu được nhưng máy móc hoặc rườm rà | Tiếng Việt rõ, gọn, dùng đúng thuật ngữ và đơn vị |
| Catalog Coverage | Không có claim-set hỗ trợ finding | Có một phần, thiếu tiền đề, đối tượng, kỳ hoặc trạng thái | Catalog có một hoặc nhiều claim đủ để hỗ trợ finding, không tính thêm ngoài catalog |
| Abstention Accuracy | Trả insight ở ca nên rỗng, hoặc không trả insight ở ca có mục tiêu hữu ích | — | Trả rỗng đúng 6 ca abstain và không bỏ lỡ 30 ca có mục tiêu hữu ích khi xét từng ca |

Catalog Coverage chấm theo **mỗi finding** trong `expected.valid`, độc lập
với output và chỉ áp dụng cho catalog. Báo cáo tỷ lệ finding có điểm 2 trên
tổng finding hợp lệ, kèm số partial và absent theo intent. Abstention
Accuracy là số **case xử lý đúng việc trả rỗng hay không** chia 36. Báo riêng
số abstain đúng trên 6 và số không rỗng trên 30. Lỗi parser, timeout hoặc kết
quả bị chặn không tính là quyết định abstain đúng.

## Useful Grounded Insight Rate

Một insight đạt chuẩn nếu **Semantic Groundedness = 2, Relevance = 2,
Novelty = 2, Actionability = 2, Naturalness ≥ 1** và Numerical Accuracy
bằng 2 hoặc N/A. Cộng thêm câu có số liệu chỉ để đọc lại Dashboard không
đạt Novelty 2. Một nhận xét thiếu dữ liệu đạt chuẩn nếu nó xác định khoảng
trống, hệ quả cụ thể đối với câu hỏi và đủ định hướng bước kiểm tra.

**UGIR = số báo cáo trong 30 ca không-abstain có ít nhất một insight đạt
chuẩn và không có insight trả về nào sai số hoặc thiếu căn cứ / 30.**
Ở điều kiện thứ hai, một insight bị loại nếu Numerical Accuracy dưới 2
khi có số, hoặc Semantic Groundedness dưới 2. Báo cáo không rỗng nhưng chỉ
lặp Dashboard, lỗi/timeout và ca bị bỏ qua vẫn nằm trong mẫu số và nhận 0.
Mỗi báo cáo chỉ đóng góp tối đa 1. Không tính 6 ca nên abstain vào UGIR.
Báo kèm UGIR theo intent (mẫu số 5), Abstention Accuracy và Catalog Coverage
để phân biệt chất lượng tổng hợp, lựa chọn im lặng và thiếu claim.
