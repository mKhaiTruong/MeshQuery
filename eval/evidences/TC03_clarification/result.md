# TC03 — Câu hỏi thiếu thông tin

## Mục tiêu kiểm thử

Xác minh Planner yêu cầu làm rõ khi câu hỏi chưa đủ thông tin.

## Điều kiện ban đầu

FastAPI trả health 200 và OpenAI trả metadata model `gpt-4o-mini`.

## Dữ liệu đầu vào

Campaign nào có ROAS thấp? Chỉ gửi trường `question`.

## Các bước thực hiện

Gửi qua API Manager; đọc ticket và lookup plan bằng Analyst; đối chiếu bộ đếm đọc hai nguồn.

## Kết quả mong đợi

Ticket `needs_clarification`, có `suggestions`, chưa có plan hoặc báo cáo.

## Kết quả thực tế

Ticket `2c2bbdf6-6c07-405f-a1cb-c477ea043034` trả HTTP 200, `needs_clarification`, gợi ý bổ sung kỳ và metric. Lookup plan trả HTTP 409. Không có plan hoặc báo cáo; bộ đếm đọc giữ nguyên.

## Bằng chứng

[Request, response, clarification và bộ đếm](actual_output.json)

## Kết luận

**PASS**.

## Giới hạn kiểm thử

Không thu được Executor trace trực tiếp. Bộ đếm không đổi chỉ phản ánh quan sát tổng hợp.
