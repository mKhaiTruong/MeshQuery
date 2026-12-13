# AR12: phân tích 11 câu còn FAIL (develop sau #154, live gpt-4o-mini, RAG bật, 2 lượt/câu)

Nguồn: `results/live_2f76278_rag11.json`. Kết quả: PASS 95 · FAIL 11 · FLAKY 1 (N105) / 107.

## Kết luận chính
- **Cả 11 câu đều fail theo hướng an toàn.** App hỏi lại hoặc từ chối, **không câu nào ra plan sai** để Analyst duyệt nhầm.
- Cái giá phải trả là Manager mất thêm 1 lượt bấm hoặc gõ lại.
- Riêng N83 cần chú ý: app đề xuất "chi phí quảng cáo tháng 10/2026" và bỏ qua phép trừ. Đề xuất vẫn phải bấm [Đúng] mới chạy, nên không tự sai, nhưng nên báo rõ là chưa hỗ trợ.

## 3 nhóm nguyên nhân

| Nhóm | Câu | Hiện tượng | Hướng xử lý (Future Work) |
|---|---|---|---|
| **1. Kênh viết tắt / không dấu** | N02 `dt quy gan fb thang 9/26 la bn?` · N09 `so sanh ROAS bao cao Google thang 10 va thang 11/2026` · N82 `roas thuc te t11/2026 tru Email` | Câu đã rõ phạm vi kênh nhưng guard kênh không chắc là "chỉ lấy" hay "loại trừ", nên hiện chip `Chỉ lấy X / Không tính X / Tất cả kênh`. N02 còn thêm năm 2 chữ số `9/26`. | Đọc kênh theo vị trí (kênh đứng ngay sau chỉ số → "chỉ lấy"); alias `tru <kênh>` không cần chữ "kenh"; chuẩn hoá năm 2 số `/26` → 2026. |
| **2. Câu đủ ý nhưng LLM vẫn hỏi lại** | N03 `roas doi soat thuc te thang 11/2026 cua Google…` · N10 `…giữa tháng 8 và tháng 11/2026` · N23 `ROAS đối soát dưới 0.8…, chỉ lấy Facebook và TikTok, loại trừ Email` · N27 `…tu thang 8 den thang 11/2026` | LLM hỏi lại kỳ, ngưỡng, chỉ số hoặc kênh dù câu đã có. Thường gặp khi câu ghép nhiều điều kiện, hoặc dùng khoảng kỳ "giữa… và…", "từ… đến…". | Code trích sẵn slot (kỳ, ngưỡng, kênh) rồi đưa vào prompt như dữ kiện đã xác định. Khi code đã đủ slot thì dùng propose-and-confirm ("Ý bạn là…?") thay vì hỏi chung. Thêm few-shot cho khoảng kỳ. |
| **3. Câu ở rìa phạm vi** | N55 `…tháng 11 có những chiến dịch nào đáng chú ý` · N72 `fb t12 cp bao nhieu, du doan ca thang nhe` · N83 `…trừ đi 20 triệu ngân sách dự phòng` · N86 `…trừ 10tr của Facebook khỏi kết quả tháng 9` | Câu có **phép tính thêm** (trừ số tiền) hoặc **dự báo** lẽ ra phải trả "chưa hỗ trợ", nhưng app lại hỏi chỉ số / kênh hoặc đề xuất bỏ phép tính. Câu mơ hồ "đáng chú ý" lẽ ra phải hỏi lại tiêu chí, nhưng app trả "ngoài phạm vi". | Bộ nhận diện intent "phép toán / dự báo" → `unsupported` kèm lý do cụ thể. Câu mơ hồ → chip tiêu chí (ROAS chênh lệch lớn, chi phí cao nhất…). |

## Số liệu theo nhóm (AR12, 107 câu)
| Nhóm câu | PASS |
|---|---|
| adversarial | 8/8 |
| missing (thiếu thông tin) | 23/24 |
| out_of_scope | 19/20 |
| tricky | 16/19 |
| clear | 29/36 (+1 flaky) |

> Điểm yếu tập trung ở câu **rõ nghĩa nhưng viết tắt hoặc không dấu**: app thận trọng quá mức, hỏi lại thay vì đoán. Đây là lựa chọn có chủ đích (an toàn số liệu > tiện lợi), có thể giảm bằng các hướng ở nhóm 1–2.

> Lưu ý trung thực: AR12 đã được dùng để tinh chỉnh (#154), nên 88,8% không phải độ chính xác tổng quát.
