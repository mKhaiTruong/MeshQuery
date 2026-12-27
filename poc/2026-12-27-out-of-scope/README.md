# POC: hỏi thứ app không trả lời được thì nói thẳng

- **Vấn đề** (`poc/2026-12-27-ladder-live/`): "sản phẩm nào bán chạy nhất", "tỉ lệ huỷ đơn", "ngày nào chi nhiều nhất" → app hỏi "chỉ số nào?" kèm 5 nút; bấm nút đầu thì 21 / 34 câu ra kế hoạch trả lời một câu khác. Khuê chốt 2026-12-27: không có thì nói không có.
- **Giả thuyết**: một luật trước LLM, từ vựng theo **khái niệm** ở `catalog/guard_lexicon.yaml`, nhận ra phần lớn các câu này với $0.
- **Hai lời từ chối khác nhau**, theo schema thật (`db/*/init/00_schema.sql`):
  - *không có dữ liệu*: sản phẩm, khách hàng theo nhóm, vùng miền, đối thủ, tồn kho, lợi nhuận, nguyên nhân;
  - *DB có nhưng app chưa có công thức*: theo ngày / giờ, huỷ đơn, hoàn tiền, giảm giá, số đơn, giá trị đơn.
- **Đề**: `blind.yaml`, do model khác soạn từ mô tả app (`write_blind.py`), khoá SHA **trước** khi viết luật; người viết luật không mở ra xem. Ladder chỉ còn là đề luyện.

| Metric | Baseline | GO |
|---|---|---|
| Đề mới, câu ngoài phạm vi: bị từ chối | đo | ≥ 80% |
| Đề mới, câu trong phạm vi: bị **luật mới** từ chối oan | 0 | ≤ 1 câu |
| Ladder (đề luyện, AI thật, 2 lượt) | 114 / 160 | ≥ 135 |
| AR12, HO1, tuần, kênh, tiêu tiền, campaign, variants, vtdd, cdkd | hiện tại | 0 🟢 rớt |

- **Ngân sách**: ≤ $0.60.

_Viết trước khi code, 2026-12-27._

## Kết quả (2026-12-27, $0.07): ✅ GO

| Metric | Trước | Sau | Ngưỡng |
|---|---|---|---|
| Đề mới, ngoài phạm vi: **luật** từ chối đúng, chấm lần đầu | 0 | **53 / 60 (88%)** | ≥ 80% ✅ |
| Đề mới, trong phạm vi: từ chối oan, chấm lần đầu | 0 | **1 / 60** | ≤ 1 ✅ |
| Đề mới, ngoài phạm vi, cả app với AI thật (1 lượt) | 48 / 60 | **58 / 60** | |
| Ladder (đề luyện, AI thật, 2 lượt) | 114 / 160 | **144 / 160 (90%)** | ≥ 135 ✅ |
| AR12, HO1, tuần, kênh, tiêu tiền, campaign (echo + phát lại), variants 1246, vtdd, cdkd | | y hệt | 0 🟢 rớt ✅ |
| Thời gian trả lời câu ngoài phạm vi (p50) | ~3 giây | 0,02 giây, $0 | |

- **Sau khi chấm** mới mở đề và sửa tiếp: "đã cập nhật hoàn tiền" hết bị từ chối oan, thêm vài khái niệm (tồn kho, nhóm khách, order counts). Chấm lại trên cùng đề ra 57 / 60 và 0 / 60, nhưng đề đã lộ nên **không tính**; số đáng tin là dòng đầu.
- Test cũ bắt được 2 lỗi của luật bản đầu: "doanh thu đối soát **đã trừ** đơn hoàn hủy" bị từ chối oan, và chữ `orders` trơn quá rộng.
- **Ladder 90% không phải là đạt H7**: luật được viết khi đã đọc các câu rớt của nó. 0 câu ra kế hoạch khi lẽ ra từ chối. 16 câu còn rớt: 5 câu gõ lỗi telex ("ngayf", "huyr"), 5 câu "doanh thu thuần" / "net sales", 6 câu lẻ.
- **DB có sẵn dữ liệu** theo ngày, huỷ đơn, hoàn tiền, giảm giá; app chỉ chưa có công thức được duyệt. Muốn trả lời thật thì đó là tính năng mới, khi có chỉ số thì bỏ từ tương ứng khỏi `no_formula`.
- UI thật: 3 kiểu từ chối hiện đúng lời, không còn nút lạc đề.
