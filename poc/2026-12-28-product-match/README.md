# POC: khớp sản phẩm trong đơn với sản phẩm của chiến dịch có bắt thêm được chiến dịch lỗ không?

> Ngày: 2026-12-28 · Commit gốc: `ce2bd3c` · Nhánh **chỉ ở máy** `local/csv-roundtrip` · Trạng thái: ❌ NO-GO với shop này, có điều kiện mở lại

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

## 2. Kết quả (2026-12-28, $0): ❌ NO-GO

**Chỉ đo được trên shop dev `sea`.** Đề thi theo thẻ (4 shop sinh mới + giá vốn của `nho`) **không chạy**: việc chạy bộ sinh dữ liệu tải từ mạng không được cho phép. Giả thuyết đã rớt ngay trên dev nên kết luận vẫn là NO-GO, nhưng đây là số của **1 shop giả lập**.

| Phí sàn | Lỗ thật | 1 mức lãi cả shop (baseline) | Trần lãi theo sản phẩm (cách trong thẻ) | Lãi trung bình từng chiến dịch | Từng chiến dịch, giá vốn **đúng tuyệt đối** |
|---|---|---|---|---|---|
| 0% | 17 | bắt 11, oan 0 | bắt 7, oan 0 | bắt 11, oan 1 | bắt 10, oan 0 |
| 12% | 27 | bắt 16, oan 0 | bắt 8, oan 0 | bắt 16, oan 0 | bắt 14, oan 0 |
| 20% | 40 | bắt 24, oan 0 | bắt 13, oan 0 | bắt 22, oan 0 | bắt 22, oan 0 |

| # | Ngưỡng | Kết quả (dev) |
|---|---|---|
| 1 | 0 oan | ✅ 0 |
| 2 | Oan + sót giảm ≥ 20% | ❌ **tăng** từ 33 lên 56 (gộp 3 mức phí) |
| 3 | 0 ghép nhầm, tự ghép ≥ 90% | ❌ tự ghép 257/282 (91%), nhưng **2 món nhầm thật**: bảng gõ tay làm rơi chữ "(mẫu N)" nên giá của mẫu khác rơi vào mẫu gốc (chảo nhỏ: ghép 125.000, thật 200.500). 25 món khác lệch ≤ 500đ do chủ shop gõ tròn "66k" |
| 4 | Đoán từ tên chiến dịch: 0 nhầm mà im | ✅ 0 nhầm. Đủ sản phẩm chỉ từ tên: 21/49 ở `sea`, 5/8 ở `nho`; còn lại ("+ 2 SP khác") phải hỏi |

**Vì sao:** cột cuối là trường hợp tốt nhất có thể, và nó cũng không hơn 1 mức lãi chung. Lãi gộp các chiến dịch ở shop này gần bằng nhau (đa số 40–55%). Cái làm sót chiến dịch lỗ là **sàn nhận vơ**, không phải lãi gộp; khớp sản phẩm không chạm vào chỗ đó.

## 3. Khi nào thì đáng làm: khi các món chênh lãi nhau nhiều
Giữ nguyên đơn, quảng cáo và hiệu quả thật; rút lại giá vốn từng sản phẩm 300 lần (`spread.py`, lãi giữa 45%, phí sàn 12%, chủ shop biết đúng giá vốn). Phần này nghĩ ra **sau khi** thấy số dev, nên là gợi ý, chưa phải bằng chứng.

| Lãi gộp các món nằm trong | 1 mức cả shop: bắt / sót / oan | Từng chiến dịch: bắt / sót / oan | Số lần sai |
|---|---|---|---|
| 40–50% | 16,0 / 14,6 / 0 | 16,4 / 14,2 / 0 | −3% |
| 35–55% | 16,0 / 14,6 / 0,03 | 17,3 / 13,4 / 0 | −9% |
| 25–65% | 16,4 / 15,1 / 0,12 | 19,9 / 11,6 / 0,02 | **−24%** |
| 15–75% | 16,0 / 15,6 / 0,52 | 22,2 / 9,4 / 0,07 | **−41%** |
| 5–85% | 15,9 / 15,3 / 1,37 | 23,3 / 7,9 / 0,35 | **−51%** |

**Mở lại khi:** có bảng giá vốn của shop thật và lãi gộp các món trải rộng khoảng 40 điểm trở lên (vd 25–65%). Nhìn bảng giá vốn là biết ngay, không cần thử.

## 4. Ghi lại để lần sau khỏi vấp
- "Trần lãi" (lấy đơn lời nhất trước) an toàn nhưng quá rộng rãi: trong một chiến dịch luôn có đủ đơn bán giá gốc để lấp đầy số sàn báo.
- Bảng giá vốn gõ tay phải cho chủ shop xem lại. Dấu hiệu nhầm dễ thấy: hai màu / cỡ của cùng một món mà giá vốn chênh xa.
- "Giấy lót" ở CD002 ăn vào món "Combo nồi chiên mini + giấy lót": không sai vì combo cũng thuộc chiến dịch đó, nhưng là **may**.

## 5. Chạy lại
```bash
python measure.py --shops <thư mục shop có ground_truth/> --output results_dev.json                       # ~10 giây
python spread.py --shop <thư mục shop> --draws 300 --seed 7 --output results_spread.json   # ~3 giây
```
Cột "giá vốn đúng tuyệt đối" tính bằng `usual_margin` với giá vốn trong file đáp án.
