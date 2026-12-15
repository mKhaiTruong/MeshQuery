**▶ Phiên mới (Khuê chỉ nói "làm tiếp") — cập nhật 2026-12-15 đêm:** provider = **OpenRouter** (~$3.6 credit), xem CLAUDE.md mục Provider. Luật chi phí: memory `low-risk-first-cheap-smoke`. Phiên này đổi gió sang **sửa bug**; UI `/board` (nối API) để phiên sau.
**Đợt 2026-12-15 đêm (đều push, tiền ngày ~$0.20):**
1. ✅ **Tracing từng node** @21e8417: `src/services/tracing.py` (OpenTelemetry/OpenInference, cờ `TRACING_ENABLED` tắt = no-op), UI Phoenix `uvx --from arize-phoenix phoenix serve` → 127.0.0.1:6006 (Khuê chọn Phoenix vì nhẹ, không Docker; đổi Langfuse = đổi `TRACING_ENDPOINT`). `scripts/trace_question.py "<câu>" --replay '<json>'` ($0) / `--live`.
2. **N27**: trace cho thấy gpt-4o-mini để trống `channels` (rụt rè, chập chờn), live x5 đều PASS → FLAKY do LLM. Khuê **không** cho vá theo câu (fragile/overfit).
3. ✅ **Bench CDKD** `eval/codau_vs_khongdau/` (Khuê đặt: "so sánh có dấu vs không dấu tiếng Việt", 50 cặp cùng câu): mini-only x3 có dấu 81.3% vs không dấu 82.7% → **model không kém vì thiếu dấu**; con số −3% cũ là so 2 nhóm câu khác nhau (đã gỡ khỏi UI, UI chỉ còn "Mẹo: gõ có dấu"). Lỗi thật là code: echo không dấu 47/50 → ✅ **50/50** @4e501b3 bằng thêm dấu từ nghiệp vụ trong `catalog/aliases.yaml` `unaccented_words` (thêm theo cặp, `chi`/`tru` để nguyên). `docs/KNOWN_LIMITATIONS.md` #1.
4. ✅ **(i) xong — N82/N54 "rớt" @4e501b3 là LỆCH CẤU HÌNH**, không phải provider drift hay commit: smoke + recheck @4e501b3 (và bench CDKD) chạy `PLANNER_RAG_ENABLED=0 PLANNER_RAG_EXAMPLES=0` (từ `.env`), baseline @de0e49a chạy =1/=1. Bắt messages ($0): cùng cờ → HEAD vs @de0e49a giống từng byte 4/4 lần. Vá: `act_eval` live **từ chối** khi cờ RAG lệch `BASELINE_FLAGS` (`--allow-config-drift` cho ablation) + đếm `few_shot_missed` (phát hiện phụ: embedding > 1.5s → few-shot rớt IM LẶNG = nguồn nhiễu live). CDKD vẫn hợp lệ vì 2 nhánh cùng cấu hình. Smoke26 @HEAD với cấu hình đúng: **chưa chạy** (~$0.07, hỏi Khuê).
**▶▶ Khuê chốt (2026-12-15): sau /clear làm NGAY, theo thứ tự:** (i) ✅; (ii) bench "viết tắt vs viết đầy đủ" (IDEAS, dựng như CDKD: echo $0 trước, live mini x3 ~$0.12 — hỏi Khuê trước khi chạy live) + flake rate; (iii) quyết self-consistency hay không; rồi L10.
5. **L10** (CPM/CTR phải từ chối): đề xuất guard chung "chỉ số không có trong catalog → unsupported", $0. Chưa làm.
6. IDEAS mới: BYOK / nạp credit chọn model mạnh (MOCK).
**UI Analyst mới (2026-12-15 khuya, prototype)**: route `/board` (`web/components/board/`), Review Table kiểu thẻ bài, mood Inscryption (tối: đen tuyền + giấy kem + vàng; sáng: trắng/đen/tím như landing; ảnh tham khảo ở `design/refs/` đã gitignore). Khung MLflow: sidebar làn G1/G2/Err/S/R tự thu gọn, ticket treo như rèm (hover vén + trượt xuống), click / kéo thả (vùng sáng đỏ) → thẻ phóng xuống bàn, thẻ slot soi phóng to giữa màn (lật = SQL), ✗ → thẻ đen viền đỏ lắc đầu, ✗ hết → easter egg thẻ đề đỏ + tiến trình tối, thẻ đề lật = lịch sử, `CHECK SQL ^` → thẻ SQL to trượt lên/xuống. Dữ liệu demo `boardData.ts`, CHƯA nối API; UI cũ (`/queue`) giữ nguyên. **Tiếp:** nối API thật cho /board → UI Manager kiểu chatbot (Khuê chốt: tách 2 UI từ màn đăng nhập) → thống nhất theme cho login. Ý để sau: thẻ nhiệm vụ + nút đổi vai cho pilot sinh viên, seed data thân thuộc (trà sữa / shop hoodie, cần kiểm tác động eval).
**Sau đó (gợi ý):** Go-live scorecard `GO_LIVE.md` ($0, gom bằng chứng) → bộ kiểm SQL cho nháp RAG (sqlglot, SELECT-only, whitelist, LIMIT) → luật cảnh báo theo tỉ lệ + $/ngày. Skill global ở `D:\projects\skills` (junction từ `~/.claude/skills`).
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

- **2026-12-14 đêm — kiến trúc mới (Khuê chốt):** (1) input guard chỉ chặn vi phạm → (2) normalizer code → (3) LLM chỉ trích slot → (4) code phán ready / chip / "Ý bạn là…" → (5) SQL template (đã có, LLM không viết SQL) + RAG text-to-SQL cho câu biến thể sau này → (6) output guard + monitor. Lý do: guard + validation chỉ nói KHÔNG, quyền READY nằm ở LLM vốn rụt rè. **Bước 1 xong** (`src/agents/planner_code_decides.py`): full live @5bc5be7 HO1 97 → 98/106 (K02 K04 K36 K20 lên; K37 K84 K85 FLAKY, Khuê chấp nhận; K84/K85 502 đã sửa @0ea1b8c chưa đo lại), AR12 107/107. Bài học: regex nhãn ROAS ở `roas_gap_threshold._named_roas_metrics` khác regex `planner_metrics` → "đối sát" lọt; đây là lý do cần bước (2). HO1 còn fail: K08 K69 K77 L10 + FLAKY K14 K37 K84 K85. Tiền ngày 2026-12-14 ~$1.8.

**Nợ kỹ thuật còn lại (chưa ai giao):** tách `schemas.py` · tách `ReportBody` trong `ReportApprovalScreen.tsx` (UI chưa có test) · cấu hình lint cho web.

**Why:** Khuê muốn phiên sau đọc là làm tiếp được ngay, không phải tóm tắt lại.
**How to apply:** đọc đầu phiên, xong mỗi mốc thì cập nhật file này (thay nội dung cũ, không viết nối thêm). Liên quan: [[meshquery-solo-continuation]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
