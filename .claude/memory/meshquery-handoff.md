---
name: meshquery-handoff
description: Trạng thái mới nhất của MeshQuery + việc tiếp theo — đọc đầu phiên để khỏi phải giải thích lại
metadata:
  type: project
---

**Cập nhật 2026-12-14 (HO1 frozen) (develop, đã push origin):**
- AR12 live 107/107 @d611f9f, baseline màu `eval/ar12/colors_baseline_d611f9f.yaml`. AR12 bão hoà → dev set.
- Refactor tách file xong (code map ở CLAUDE.md; `tests/test_file_size.py` chặn > 800 dòng; `schemas.py` 992 được miễn, chỉ được nhỏ đi). Mới kiểm bằng echo, chưa chạy lại live.

**Đang làm: bộ held-out HO1** (`eval/ho1/`, IDEAS 🔄). Đọc `README.md` + `DESIGN.md`.
- Đã đóng băng `ho1_v1.yaml` (106 câu, sha256 `7b38125b…d0fe`, sinh bằng `build_dataset.py`). Echo @a7143d4: **101/106** — 5 câu ready fail do code: K02 K21 K36 K45 không đọc "năm nay"/"tháng 11 này", K04 guard kênh không tin "của fb".
- Nhóm K01–K20 + mức L1/L2/L3 của câu Khuê do Claude gán (chỉ ảnh hưởng cách chia báo cáo) — Khuê chưa duyệt.
- **Bước tiếp**: live 2 lượt (~$0.17) khi Khuê đồng ý → báo PASS theo nhóm / family / L1–L3 + gap so AR12 → sau đó làm idea "đề xuất năm/kỳ" + sửa "năm nay" (HO1 thành dev set).

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
