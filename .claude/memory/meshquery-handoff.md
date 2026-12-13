---
name: meshquery-handoff
description: Trạng thái mới nhất của MeshQuery + việc tiếp theo — đọc đầu phiên để khỏi phải giải thích lại
metadata:
  type: project
---

**Cập nhật 2026-12-14 @c430b87 (develop, đã push origin, CI xanh):**
- AR12 live 107/107 @d611f9f (N55 đã fix bằng guard `vague_criterion`). Baseline màu: `eval/ar12/colors_baseline_d611f9f.yaml`. AR12 đã bão hoà → coi như dev set.
- Đã tách các file lớn (code map ở CLAUDE.md). `tests/test_file_size.py` chặn file > 800 dòng; riêng `schemas.py` (992 dòng) được giữ nguyên, chỉ được nhỏ đi.
- Refactor chỉ đổi cấu trúc, không đổi hành vi → mới kiểm bằng echo eval (không tốn tiền), chưa chạy lại live.

**Việc tiếp theo (chưa bắt đầu, chờ Khuê chốt):** idea "Bộ held-out mới + generalization gap" trong IDEAS.md. Theo workflow: brainstorm cách viết bộ câu → chốt metric (PASS AR12 − PASS held-out) → chỉ chạy live khi Khuê đồng ý chi tiền.

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` (là API contract, sync sang web) · tách `ReportBody` (~500 dòng, trong `ReportApprovalScreen.tsx`; UI chưa có test) · cấu hình lint cho web (`npm run lint` đang hiện prompt hỏi tương tác).

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]].
