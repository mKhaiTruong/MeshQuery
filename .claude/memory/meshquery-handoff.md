---
name: meshquery-handoff
description: Trạng thái mới nhất của MeshQuery + việc tiếp theo — đọc đầu phiên để khỏi phải giải thích lại
metadata:
  type: project
---

**Cập nhật 2026-12-14 (HO1 baseline live) (develop, đã push origin):**
- AR12 live 107/107 @d611f9f, baseline màu `eval/ar12/colors_baseline_d611f9f.yaml`. AR12 bão hoà → dev set.
- Refactor tách file xong (code map ở CLAUDE.md; `tests/test_file_size.py` chặn > 800 dòng; `schemas.py` 992 được miễn, chỉ được nhỏ đi). Mới kiểm bằng echo, chưa chạy lại live.

**HO1 xong baseline** (`eval/ho1/`, đọc `BASELINE_HO1.md`): live @74d6bf7 **85/106**, gap −19.8pp so AR12, $0.279. HO1 giờ là **dev set**, so màu bằng `colors_baseline_74d6bf7.yaml` (14🟡 7🔴, Claude đề xuất, Khuê chưa duyệt; nhóm K01–K20 + mức L1–L3 cũng chưa duyệt).
- **Bước tiếp**: sửa 🟡 theo nhóm nguyên nhân A–E trong BASELINE_HO1.md (ưu tiên: E từ chối nhầm câu thiếu thông tin ×6, A "năm nay"/"tháng này" ×4) → echo → smoke live → so màu (FAIL nếu 🟢 rớt; chạy cả AR12 để chắc không rớt).

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
