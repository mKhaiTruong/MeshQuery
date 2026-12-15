**▶ Phiên mới (Khuê chỉ nói "làm tiếp") — cập nhật 2026-12-15 tối:** provider = **OpenRouter** (~$4.4 credit trước lần live cuối), xem CLAUDE.md mục Provider. Luật chi phí: memory `low-risk-first-cheap-smoke`.
**Đợt hardening 2026-12-15 đã xong (đều push):** sổ cờ `catalog/flags.yaml` + kill switch + RUNBOOK · `act_eval --workers` · CI echo `--strict` · `docs/AGENT_PERMISSIONS.md` · ✅ cảnh báo Discord (`catalog/alerts.yaml`, cờ secret `ALERT_DISCORD_WEBHOOK`, Khuê còn phải tạo webhook + đặt biến trên Railway) @3b655c8 · ✅ kiểm "không bịa số" cho Business Insights (`src/services/insight_numbers.py`, bộ bẫy `eval/gr06_numbers/`: bắt 0/21 → 17/21, chặn nhầm 0/27) @de0e49a.
**Việc dở, làm theo thứ tự (Khuê đã chốt cả 3):**
1. **Full live @de0e49a** (baseline ép provider đủ; RAG 1/1, 2 lượt, `--workers 4`): file `eval/{ar12,ho1}/results/live_de0e49a_openrouter_full.json`. AR12 đã có file; HO1 đang chạy lúc Khuê về. Thiếu file / còn thư mục `.shards` → chạy lại bộ đó (lệnh trong `eval/ar12/README.md`, nhớ `PLANNER_RAG_ENABLED=1 PLANNER_RAG_EXAMPLES=1`). Rồi: `act_eval.py compare` với `live_96b8250_openrouter_full.json` của mỗi bộ (báo diff màu từng câu), `stars.py update --set eval/ar12|eval/ho1 --run …`, so cache hit 4.1-mini, cập nhật mục baseline ở CLAUDE.md.
2. **Đổi tên tầng (5) `text_to_sql` → `rag_sql`** ($0, không đổi hành vi): module `src/agents/text_to_sql.py`, cờ `PLANNER_TEXT_TO_SQL` → `PLANNER_RAG_SQL` (flags.yaml + `python -m src.flags`), test, monitor stage, alerts.yaml, docs/IDEAS. Lý do (Khuê): text-to-SQL thuần "near impossible", ý tưởng là **RAG** (lấy SQL mẫu đã kiểm trong `golden/sql` → LLM chỉnh → SQL Guard → Analyst duyệt); đường chính vẫn là SQL template. Đừng gọi tầng này là "text-to-SQL" nữa.
3. **`/pr-gate` trên `96b8250..HEAD`** (lần đầu dùng skill, free mode): review cả đợt hardening; sửa lỗi nó tìm ra rồi mới chốt.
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
