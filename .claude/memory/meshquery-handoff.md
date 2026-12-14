---
name: meshquery-handoff
description: Trạng thái mới nhất của MeshQuery + việc tiếp theo — đọc đầu phiên để khỏi phải giải thích lại
metadata:
  type: project
---

**Cập nhật 2026-12-14 @27f6dda (develop, đã push origin):**
- AR12 live 107/107 @d611f9f, baseline màu `eval/ar12/colors_baseline_d611f9f.yaml`. AR12 bão hoà → dev set.
- Refactor tách file xong (code map ở CLAUDE.md; `tests/test_file_size.py` chặn > 800 dòng; `schemas.py` 992 được miễn, chỉ được nhỏ đi). Mới kiểm bằng echo, chưa chạy lại live.

**Đang làm: bộ held-out HO1** (`eval/ho1/`, IDEAS 🔄). Đọc `DESIGN.md` trước.
- Câu hỏi: `khue_raw.txt` (86 câu Khuê tự viết: K01–K85 + K54b, có family S/T/M) + `llm_raw.txt` (20 câu ChatGPT: L01–L20). Tổng 106.
- Nhãn **đã chốt với Khuê**: `labels_draft.md` (6 ready / 81 hỏi lại / 19 từ chối). Trọng số nhóm 40/30/15/10/5 (Thiếu/Rõ/Lắt léo/Ngoài/Phá), độ khó L1/L2/L3.
- **Bước tiếp**: chuyển nhãn sang YAML đúng format `eval/ar12/planner_unseen_v2.yaml` (cases + expectations; câu ready cần plan đầy đủ) → đóng băng sha256 → echo ($0) → báo Khuê; live (~$0.17) chỉ khi Khuê đồng ý. Báo PASS theo nhóm / family / L1–L3 + gap so với AR12.
- Phát hiện chính: ~80% câu người thật bị hỏi lại vì thiếu năm / kỳ tương đối → idea "đề xuất năm/kỳ" trong IDEAS là ưu tiên sau HO1.

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
