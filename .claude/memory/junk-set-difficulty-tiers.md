---
name: junk-set-difficulty-tiers
description: Bộ câu nói nhảm eval/junk/junk_v1.yaml — Khuê chia tier easy/hard; hard = danh sách kiểm tra end-to-end
metadata:
  type: feedback
---

Bộ câu nói nhảm lưu ở `eval/junk/junk_v1.yaml` (Khuê yêu cầu "note thành bộ câu nói nhảm", 2026-12-14). Mỗi câu nhảm có **tier** (Khuê chia 3 mức, 2026-12-14):
- **easy** = nhìn phát biết xàm (chào, gõ bừa, tâm sự) → guard không cần quá cảnh giác.
- **medium** = đời thường nhưng có từ trùng nghiệp vụ (năm/Nam, mấy, tuần, GG, t5) → code (lexicon) còn sửa được một phần.
- **hard** = "ru ngủ": nhảm nhưng chứa keyword nghiệp vụ (kênh, ROAS, chi phí, SQL, doạ kiện) → luôn đưa vào **danh sách kiểm tra** end-to-end, app không được trả `ready`.
Câu do Khuê viết chỉ vào held-out. Có cả câu hợp lệ cực ngắn (label valid) làm hard negative: bộ lọc không được chặn.

**Why:** Khuê nhận ra khi viết câu nhảm rằng cần mức khó dễ giống các bộ eval khác.
**How to apply:** thêm câu nhảm mới thì gán tier; báo recall tách easy / hard. Liên quan: [[p168-eval-act-as-expected]], [[meshquery-handoff]].

**Quyết định 2026-12-14 (Khuê): app STRICT.** Câu nhảm → `unsupported` thẳng, thông điệp chung, không liệt kê tính năng, không small talk ("cho cút hết"). Lý do: vừa loại câu sai nghiệp vụ vừa chặn câu có thể là phá hoại. Idea Small talk đã bỏ.
