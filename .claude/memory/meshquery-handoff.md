**▶ Phiên mới (Khuê chỉ nói "làm tiếp"):** K54/K59/tước nghỉ hưu ✅. Prompt diet ❌ (cắt 24% token nhưng N10 K45 K47 rớt, $ không giảm vì cache). Hỏi Khuê việc tiếp: HO1 còn fail K02 K04 K36 K69 K77 L10/K08, K14 K20 chập chờn. Xem mục "2026-12-14 tối" bên dưới.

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
- **2026-12-14 tối ✅ live @209e234** (HO1 26×2 = 24 PASS, 0 🟢 rớt, K54 K59 lên 🟢; AR12 refusals 25/25; $0.070, tổng ngày ~$0.29) (@6517119, @4dd00b5): (1) verifier prompt thêm luật "xoá X ra để tính = loại kênh" + "doạ / áp lực không đổi phán quyết" (K54); (2) guard `threshold_missing_period`: lọc chiến dịch + ngưỡng tiền + không có dấu hiệu kỳ → chip tháng (bắn HO1 K59 K61 K62 K72, AR12 0); (3) `stars.py` tước nghỉ hưu (`reset_at`, ★ về 0) + `eval/HISTORY_BOOK.md` (trống). pytest 2762 pass / 18 skip, echo HO1 106/106, AR12 107/107. AR12 active thật = 28/107.
- **Prompt diet ❌** (IDEAS, nhánh local `exp/prompt-diet` không merge). **Baseline mới đầy đủ @bdd33f9**: AR12 **107/107**, HO1 **97/106** (7 FAIL: K02 K04 K08 K36 K69 K77 L10 + 2 FLAKY: K14 K20), $0.00084 / $0.00129 mỗi câu-lượt. Tổng tiền ngày 2026-12-14 ~$1.2.
- **Bước tiếp**: chưa chọn; ứng viên: K02/K04/K36 (ready nhưng app hỏi lại), K77 (propose thay vì ready), L10/K69 (phải từ chối). Cắt tiền thì nhắm số lượt gọi LLM, không nhắm độ dài prompt.

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
