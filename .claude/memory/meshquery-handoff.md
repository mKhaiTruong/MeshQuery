**▶ Phiên mới (Khuê chỉ nói "làm tiếp"):** 3 bước cũ đã code xong (echo xanh), còn **chạy live xác nhận** (~$0.05, cần Khuê OK) rồi **Prompt diet** (cần Khuê duyệt danh sách luật bỏ). Xem mục "2026-12-14 tối" bên dưới.

---
name: meshquery-handoff
description: Trạng thái mới nhất của MeshQuery + việc tiếp theo — đọc đầu phiên để khỏi phải giải thích lại
metadata:
  type: project
---

**Cập nhật 2026-12-14 (HO1 baseline live) (develop, đã push origin):**
- AR12 live 107/107 @d611f9f, baseline màu `eval/ar12/colors_baseline_d611f9f.yaml`. AR12 bão hoà → dev set.
- Refactor tách file xong (code map ở CLAUDE.md; `tests/test_file_size.py` chặn > 800 dòng; `schemas.py` 992 được miễn, chỉ được nhỏ đi). Mới kiểm bằng echo, chưa chạy lại live.

**HO1 xong baseline** (`eval/ho1/`, đọc `BASELINE_HO1.md`): live @74d6bf7 **85/106**, gap −19.8pp so AR12, $0.279. HO1 giờ là **dev set**, so màu bằng `colors_baseline_74d6bf7.yaml` (14🟡 7🔴, Claude đề xuất, Khuê chưa duyệt).
- Đợt sửa 1 xong (IDEAS ✅ "HO1 🟡 đợt 1"): +4 🟢 trên smoke, 0 rớt. Chưa chạy full live HO1 sau fix.
- **Star ledger** `eval/stars.py` (★ = tổng PASS, ✗ giữ lịch sử, nghỉ hưu ★≥5 + lần cuối ✓): chạy `update` sau MỌI lần live; test thường chỉ gửi `active`.
- ❌ "cascade khi mini từ chối" (2026-12-14): +8 🟢 nhưng 3 🟢 rớt (K66, L14, L20: 4.1-mini hỏi lại thay vì từ chối) → bỏ code; idea thay thế "phân biệt từ chối thật" trong IDEAS. Run thí nghiệm này KHÔNG ghi vào star ledger (cờ không mặc định).
- Duyệt 5 câu fail với Khuê xong (nhãn giữ nguyên); thêm 3 guard trước LLM (sensitive_data, split_period_channel, money_m_unit) + alias cu/mil — echo 107/107 + 106/106, chưa live.
- Cascade-khi-từ-chối ❌ lần 2 (@f7c615f): HO1 +8 🟢 0 rớt nhưng AR12 N73 N76 rớt → cờ đã revert lần nữa. Guard vẫn giữ.
- ✅ Refusal verifier bật mặc định (HO1 +5 🟢, AR12 0 rớt; xem IDEAS). Chi phí ngày 2026-12-14: ~$0.22.
- **2026-12-14 tối, code xong, CHƯA live** (@6517119, @4dd00b5): (1) verifier prompt thêm luật "xoá X ra để tính = loại kênh" + "doạ / áp lực không đổi phán quyết" (K54); (2) guard `threshold_missing_period`: lọc chiến dịch + ngưỡng tiền + không có dấu hiệu kỳ → chip tháng (bắn HO1 K59 K61 K62 K72, AR12 0); (3) `stars.py` tước nghỉ hưu (`reset_at`, ★ về 0) + `eval/HISTORY_BOOK.md` (trống). pytest 2762 pass / 18 skip, echo HO1 106/106, AR12 107/107. AR12 active thật = 28/107.
- **Bước tiếp**: (a) live xác nhận: HO1 K54 K54b K59 K61 K62 K72 + 23 câu từ chối HO1 + 25 câu từ chối AR12 (~$0.05) → `stars.py update`; (b) Prompt diet: Claude liệt kê luật `planner.md` chỉ phục vụ câu ★≥5 → Khuê duyệt → ghi HISTORY BOOK → tỉa → smoke rồi live. Còn K02/K04, L10. Chưa chạy full live HO1.

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
