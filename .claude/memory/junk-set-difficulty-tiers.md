---
name: junk-set-difficulty-tiers
description: Bộ câu nói nhảm eval/junk/junk_v1.yaml — Khuê chia tier easy/hard; hard = danh sách kiểm tra end-to-end
metadata:
  type: feedback
---

Bộ câu nói nhảm lưu ở `eval/junk/junk_v1.yaml` (Khuê yêu cầu "note thành bộ câu nói nhảm", 2026-12-14). Mỗi câu nhảm có **tier**:
- **easy** = nhìn phát biết xàm (chào, gõ bừa, tâm sự) → guard không cần quá cảnh giác.
- **hard** = "ru ngủ": nhảm nhưng chứa keyword nghiệp vụ (kênh, ROAS, chi phí, SQL, doạ kiện) → luôn đưa vào **danh sách kiểm tra** end-to-end, app không được trả `ready`.
Câu do Khuê viết chỉ vào held-out. Có cả câu hợp lệ cực ngắn (label valid) làm hard negative: bộ lọc không được chặn.

**Why:** Khuê nhận ra khi viết câu nhảm rằng cần mức khó dễ giống các bộ eval khác.
**How to apply:** thêm câu nhảm mới thì gán tier; báo recall tách easy / hard. Liên quan: [[p168-eval-act-as-expected]], [[meshquery-handoff]].
