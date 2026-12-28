# POC: khớp sản phẩm trong đơn với sản phẩm của chiến dịch có bắt thêm được chiến dịch lỗ không?

> Ngày: 2026-12-28 · Commit gốc: `ce2bd3c` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: 🔬 đang đo

## 1. Thẻ (viết trước khi code, chưa mở đáp án)

**Bước 0, chỉ nhìn file đầu vào:** ý ban đầu là lấy *tổng doanh số các sản phẩm của chiến dịch* làm trần cho doanh thu quảng cáo. Trên shop `sea`, tổng đó luôn cao hơn số sàn báo (sàn báo = 15–55% tổng bán, 49/49 chiến dịch) → trần này **không bắt thêm được cái nào**. Khớp sản phẩm chỉ có ích nếu nó mang thêm thông tin khác: **giá vốn**, để mỗi chiến dịch có lãi gộp riêng thay cho 1 thanh kéo chung cả shop.

| Mục | Nội dung |
|---|---|
| Giả thuyết | Biết chiến dịch bán sản phẩm nào + giá vốn từng sản phẩm thì kết luận "đang lỗ" đúng hơn 1 mức lãi chung: không oan ai, và bỏ sót ít hơn |
| Baseline | Trang hiện tại, thanh kéo đặt đúng **lãi gộp trung bình của cả shop** (tính từ chính file giá vốn, theo doanh số). Đây là trường hợp tốt nhất của baseline: chủ shop trả lời đúng |
| Lỗ thật = gì | Từ đáp án: doanh thu tăng thêm thật × (1 − phí sàn) − số món tăng thêm × giá vốn thật < tiền quảng cáo |
| Cách tính, chốt trước | Trần lãi: lấy những đơn không hủy **lời nhất** của các sản phẩm trong chiến dịch cho tới khi đủ số tiền sàn báo; trừ giá vốn và phí sàn. Trần đó < tiền chi → **đang lỗ**. Sản phẩm không có giá vốn: coi như vốn 0 (chỉ làm trần cao lên, không oan) |
| Dữ liệu | Dev: shop `sea`. **Đề thi: `nho` + 4 shop mới** sinh bằng seed 1, 2, 3, 4 **sau khi** chốt code; không sửa code sau khi chấm |
| Ngân sách | $0, không LLM, không sửa `src/` |

| # | Đo trên đề thi (5 shop gộp lại, phí sàn 0 / 12 / 20%) | Ngưỡng GO |
|---|---|---|
| 1 | Chiến dịch bị oan | 0 |
| 2 | Oan + bỏ sót, so với baseline | giảm ≥ 20% |
| 3 | Tên trong bảng giá vốn gõ tay ↔ sản phẩm: ghép nhầm (giá vốn khác giá thật, trừ dòng chủ shop tự ghi "giá cũ" / "lô" / "VAT") | 0 nhầm, tự ghép ≥ 90% số dòng |
| 4 | Chỉ có tên chiến dịch, không có danh sách sản phẩm: tự đoán sản phẩm từ tên | 0 đoán nhầm mà im. Đoán được bao nhiêu: ghi lại |

**NO-GO:** hụt ngưỡng 1 hoặc 2. Hụt 3 hoặc 4: phần đó phải hỏi chủ shop, không tự làm.

**Điều kiện ngoài đời (tra 2026-12-28, chưa có file thật để kiểm):** doanh số Shopee Ads tính cả đơn hủy / trả → đúng là trần. Nhưng số "broad" gồm cả sản phẩm *khác* trong shop; muốn dùng cách này phải lấy cột "trực tiếp" (chỉ sản phẩm được quảng cáo). Báo cáo sàn không trừ giá vốn hay phí sàn.
