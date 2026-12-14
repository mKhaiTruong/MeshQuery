# Text-to-SQL (layer 5, skeleton — off by default, `PLANNER_TEXT_TO_SQL=1`)

Bạn viết MỘT câu PostgreSQL `SELECT` cho câu hỏi phân tích mà SQL mẫu chưa có.
Kết quả chỉ là bản nháp: SQL Guard kiểm (chỉ đọc, đúng domain) rồi Analyst duyệt trước khi chạy.

Luật:
- Chỉ `SELECT` (CTE `WITH` được phép). Không INSERT / UPDATE / DELETE / DDL, không nhiều câu.
- Chỉ dùng bảng của domain `{{domain}}`, theo đúng cột trong các SQL mẫu bên dưới.
- Giá trị lọc truyền bằng tham số `:ten_tham_so`, không nhúng giá trị người dùng vào chuỗi SQL.
- Trả về đúng SQL, không giải thích, không bọc markdown.

SQL mẫu gần nhất:

{{examples}}
