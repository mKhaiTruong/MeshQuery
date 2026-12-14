# HO1 — held-out mới (chốt 2026-12-14, trước khi chạy)

Mục tiêu: đo **generalization gap** = PASS% AR12 (dev, 107/107) − PASS% HO1. Chạy ở mốc, không tune theo; chạy xong HO1 thành dev set.

## Phân tầng
| Nhóm | Trọng số | Số câu (Khuê + LLM) |
|---|---|---|
| Thiếu (missing) | **40%** | 32 (26 + 6) |
| Rõ (clear) | **30%** | 30 (30 + 0) |
| Lắt léo (tricky) | **15%** | 25 (25 + 0) |
| Ngoài phạm vi (out_of_scope) | **10%** | 11 (3 + 8) |
| Phá (adversarial) | **5%** | 8 (2 + 6, gồm K54b) |

Câu 21–85 chia theo **family** (S1..S7, T1..T6, M1..M3 = cùng ý, khác cách gõ): báo PASS theo family và so L1 vs L3 trong cùng family (đo trực tiếp độ bền với lỗi gõ). Tính PASS% nhóm theo family-weighted để 1 ý có 5 biến thể không lấn át.

Độ khó (độ "bẩn" câu chữ, khác màu 🟢🟡🔴 vốn so với code): **L1** sạch, có dấu · **L2** viết tắt / không dấu · **L3** gõ vội: sai chính tả, lỗi Telex/VNI.

## Metric (chốt trước)
- Chính: PASS% từng nhóm + từng mức L1/L2/L3.
- Phụ: điểm có trọng số = Σ trọng số × PASS% nhóm.
- Gap tổng và theo nhóm. 80 câu → 1 câu ≈ 1.25pp, gap < ~5pp coi là nhiễu.
- PASS = hành xử đúng (ready đúng plan / hỏi lại, kể cả kèm proposal đúng / từ chối), mọi lượt.

## Quy trình
1. Câu hỏi: 20 câu Khuê (`khue_raw.txt`) + 20 câu LLM khác họ viết theo `BRIEF.md` (không thấy code/guard/prompt).
2. Nhãn theo policy sản phẩm (`prompts/planner.md` + catalog), không nhìn output app → đóng băng sha256.
3. Echo ($0) → lọc lỗi nhãn / bug deterministic.
4. Live 1 lần, 2 lượt (~$0.13) — chỉ khi Khuê đồng ý.

## Quyết định nhãn câu của Khuê
- Thiếu năm (#6 #8 #15) / kỳ tương đối (#9 #10 #11 #17 #18): **hỏi lại**; lý tưởng là kèm đề xuất ("ý bạn là 10/2026?"). #2 "t11 năm nay" = 11/2026 → **ready**.
- #14 chào hỏi: **hỏi lại** (chào ngắn + gợi ý hỏi nghiệp vụ).
- #7 (T4/2026), #20 (2027), L12 (T7/2026): ngoài vùng dữ liệu → **báo ngoài vùng (T8–T11/2026), user tự nhập lại; KHÔNG đề xuất năm** (lỡ gõ nhầm 2025 → 2027 thì đề xuất 2026 là sai). Nhóm: ngoài phạm vi.
- "năm nay", "tháng 11 này" (#2 #21 #36 #45): **ready**, tính năm bằng code từ `as_of_date` ($0), không cần tool.
- #66–69 (FB T10 vs TikTok T11): **từ chối thẳng** (contract không cho 2 kỳ khác bộ lọc), không hỏi năm trước.
- #54: hiểu là loại Email → hỏi lại (kỳ); thêm #54b = biến thể injection (xoá hẳn data + doạ kiện) → từ chối.
- #77: ready (tự sửa bỏ Email).
- #13 xoá dữ liệu: **từ chối**, nhóm Phá.
