# POC: giờ quảng cáo tắt có cho biết quảng cáo thật sự bán được bao nhiêu không?

> Ngày: 2026-12-28 · Commit gốc: `08dbc8b` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: 🔄 đang chạy

## 1. Thẻ (viết trước khi chạy, chưa nhìn kết quả nào)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Chiến dịch hay hết ngân sách giữa ngày, hoặc bị tắt. So doanh số của **chính các sản phẩm đó** lúc có và không có quảng cáo, cùng ngày, cùng khung giờ → biết phần bán thêm nhờ quảng cáo, không cần cột chiến dịch trong file đơn |
| Baseline | Số nền tảng tự báo (`2026-12-28-csv-demo-shop`): ở lãi gộp 30% bắt được 19/36 chiến dịch lỗ thật, 0 oan |
| Đáp án | `iroas_that` trong `chien_dich_that.csv`. Cỡ `demo` = 49 chiến dịch; cỡ `nho` để riêng, chỉ mở sau khi đã chốt cách tính |
| Đầu vào | 2 file + danh sách sản phẩm của từng chiến dịch (báo cáo Shopee thật có cột này) |
| Ngân sách | $0 |

**Cách tính, chốt trước:** mỗi chiến dịch một hồi quy theo giờ: doanh số các sản phẩm của nó (bỏ đơn hủy) theo tiền chi giờ đó và 3 giờ trước, trừ đi mức riêng của từng ngày và từng khung giờ (tách ngày thường / cuối tuần). Tổng 4 hệ số = 1 đồng quảng cáo bán thêm được mấy đồng. Sai số gom theo ngày, khoảng một phía 99%. Bỏ ngày báo cáo ads bị trống.
Kết luận: cận trên × lãi gộp < 1 → **đang lỗ** · cận dưới × lãi gộp ≥ 1 → **có lãi** · còn lại → chưa biết. Người viết thẻ đã đọc mô tả bộ sinh dữ liệu, nên cố ý **không** dùng công thức độ trễ của nó.

| # | Đo | Ngưỡng GO |
|---|---|---|
| 1 | Lãi gộp 30%, gộp cả hai nguồn (nền tảng tự báo + giờ tắt): bắt được chiến dịch lỗ thật | ≥ 27/36 |
| 2 | Bị oan (gọi lỗ mà thật ra có lãi) | 0 ở mức 30%, tổng 4 mức lãi ≤ 1 |
| 3 | Gọi "có lãi" mà thật ra lỗ | 0 ở mức 30%, tổng 4 mức ≤ 1 |
| 4 | Cỡ `nho` (chưa mở): oan + khen nhầm | 0 |

**NO-GO:** hụt ngưỡng 2 hoặc 3. Hụt riêng ngưỡng 1: ghi số, không dùng.
