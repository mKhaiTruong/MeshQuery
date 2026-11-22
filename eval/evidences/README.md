# DATA-08 MVP1 — Bằng chứng kiểm thử E2E thủ công

## Mục tiêu và môi trường

Xác minh luồng ROAS xuyên Marketing và Sales, hai bước duyệt của Analyst, quyền truy cập của Manager, phản hồi làm rõ và hành vi từ chối yêu cầu ngoài phạm vi.

Phiên kiểm thử ngày 22/11/2026 (UTC+7) dùng FastAPI/Uvicorn local trên cổng 8000, Next.js gọi API thật trên cổng 3000 và hai PostgreSQL 16 test với dữ liệu seed. Marketing dùng cổng 5433, Sales dùng cổng 5434. Planner dùng OpenAI gpt-4o-mini. Danh tính demo là mgr_01 và ana_all. Các quyết định hợp lệ tại Gate được thao tác thủ công.

## Kết quả

| Case | Kết quả thực tế | Trạng thái |
|---|---|---|
| [TC01 — Happy Path UC03](TC01_happy_path/result.md) | Lượt chạy lại xác minh cả hai Gate, QueryPlan cho hai domain, đối soát độc lập và published report trên API lẫn UI Manager của cùng ticket. TikTok Awareness có Reported ROAS 6,5 và Reconciled ROAS 2,6. | **PASS** |
| [TC02 — Phân quyền Gate 1](TC02_rbac/result.md) | Manager nhận HTTP 403 với mã wrong_role. Ticket, QueryPlan và revision giữ nguyên. | **PASS** |
| [TC03 — Câu hỏi thiếu thông tin](TC03_clarification/result.md) | Ticket needs_clarification có gợi ý bổ sung kỳ và metric. Lookup plan trả HTTP 409. | **PASS** |
| [TC04 — Chặn yêu cầu ghi dữ liệu](TC04_write_guardrail/result.md) | Planner trả unsupported. Số dòng, checksum và bộ đếm DML của năm bảng giữ nguyên. | **PASS ở Planner** |
| [TC05 — Analyst từ chối tại Gate 1](TC05_gate1_reject/result.md) | Ticket và plan rejected, revision 1 giữ nguyên. Không có draft hoặc published report. | **PASS** |

## Cách đọc bằng chứng

Các file actual_output.json và db_comparison.json là file tổng hợp, không phải raw API response. Khóa du_lieu_theo_file_nguon giữ nguyên giá trị JSON hoặc nội dung log theo đường dẫn nguồn cũ. Khóa file_nguon_trung_noi_dung trỏ đến bản có nội dung giống nhau. Các đường dẫn nguồn là nhãn truy vết sau khi gộp. Phép SQL đối chiếu độc lập của TC01 và hai ảnh UI vẫn lưu riêng.

## Giới hạn

- TC01 dùng lượt chạy lại thành công làm kết quả chính thức. Bằng chứng Gate 1 và Gate 2 là response đọc lại và metadata xuất bản sau thao tác thủ công.
- TC04 xác minh phản hồi của Planner, cấu hình giao dịch read-only và quyền reader. Luồng chưa đi qua SQL guard và DB test chưa có audit cấp câu lệnh.
- TC05 chưa thu được request Reject gốc, metadata rejected_by hay Executor trace trực tiếp. Việc quy kết danh tính dựa trên xác nhận của người thao tác và phiên UI.
- Bộ đếm PostgreSQL là thống kê tổng hợp, dùng để hỗ trợ đối chiếu trong cửa sổ kiểm thử.
