# POC: giờ quảng cáo tắt có cho biết quảng cáo thật sự bán được bao nhiêu không?

> Ngày: 2026-12-28 · Commit gốc: `08dbc8b` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: ❌ NO-GO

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

## 2. Kết quả (2026-12-28, $0): ❌ NO-GO

| # | Ngưỡng | Kết quả |
|---|---|---|
| 1 | ≥ 27/36 | ❌ **20/36** (riêng nền tảng tự báo: 19; giờ tắt chỉ thêm được 1) |
| 2 | 0 oan | ✅ 0 ở cả 4 mức lãi |
| 3 | 0 khen nhầm ở 30%, tổng ≤ 1 | ❌ **5 ở 30%** (CD001, CD011, CD035, CD038, CD046), tổng 4 mức 8 |
| 4 | Cỡ `nho` | Không mở: đã hụt ngưỡng 3 |

Số đoán cao hơn thật (giữa: +1,48 đồng doanh thu / đồng quảng cáo), khoảng 95% chỉ chứa số thật 78% lần, sai số giữa ±1,42: vừa lệch vừa nhiễu.
**Đoán nguyên nhân (chưa kiểm):** giờ nào đông khách thì vừa nhiều người bấm quảng cáo (tốn tiền hơn) vừa bán nhiều hơn, nên tiền chi "đi theo" doanh số chứ không chỉ tạo ra nó. Trừ mức riêng của ngày và khung giờ không gỡ được chuyện này.
**Muốn làm lại:** cần tắt / bật có chủ đích (vd tắt ngẫu nhiên vài buổi), không phải ngồi chờ giờ hết ngân sách. Cỡ `nho` vẫn chưa ai xem, còn dùng được làm đề thi.
Trang tiền rò giữ nguyên: chỉ dùng số nền tảng tự báo, không khen chiến dịch nào.
