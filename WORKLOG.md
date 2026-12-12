# Worklog — Team G03 T168

> Ghi lại tất cả công việc đã làm theo ngày. Ai làm gì, kết quả gì.
>
> Nhóm không đo thời gian làm việc nên không ghi giờ; cột Commits đếm từ git log, không dùng để so khối lượng.

---

## 2026-11-15

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Thêm .gitattributes để chuẩn hoá line endings | ✅ Done | [PR #1](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/1) | 1 |
| A Khuê | Vẽ bản nháp architecture diagram DATA-08 | ✅ Done | [PR #2](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/2) | 1 |
| A Khuê | Thu hẹp architecture còn 2 domain, thêm check grain month x region_code | ✅ Done | [PR #4](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/4) | 1 |
| A Khuê | Thêm mục scope demo 21/11 vào architecture diagram | ✅ Done | [PR #5](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/5) | 1 |
| D Long | Thêm wireframe và UI flow | ✅ Done | [PR #3](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/3) | 2 |

**Tổng kết ngày:** Team chốt khung repo, architecture 2 domain + scope demo 21/11 và bản wireframe/UI flow đầu tiên.

---

## 2026-11-16

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Viết bản nháp API contract cho demo 21/11 (commit 8f82f62, 05657c5) | 🔄 WIP | Merge ở [PR #6](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/6) ngày 17/11 | 2 |

**Tổng kết ngày:** Chưa có PR merge; bắt đầu soạn API contract cho demo.

---

## 2026-11-17

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | API contract + chuyển HITL ra sau validator | ✅ Done | [PR #6](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/6) | 5 |
| A Khuê | Chuyển HITL lên trước router, duyệt plan bằng ngôn ngữ thường | ✅ Done | [PR #8](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/8) | 1 |
| D Long | Thêm web frontend Next.js, frontend contract docs và design docs (commit c0f8a7b) | 🔄 WIP | Merge ở [PR #7](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/7) ngày 21/11 | 1 |

**Tổng kết ngày:** API contract được merge và luồng HITL chốt ở vị trí trước router; frontend Next.js bắt đầu được dựng.

---

## 2026-11-18

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| C Sơn | Thêm 2 database, seed, semantic catalog, read-only connectors và golden SQL cases (commit 7e590e0, cdf572a) | 🔄 WIP | Merge ở [PR #12](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/12) ngày 21/11 | 2 |

**Tổng kết ngày:** Chưa có PR merge; data layer bắt đầu có database, seed và connector.

---

## 2026-11-19

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Đồng bộ API contract và UI flow theo HITL-before-router | ✅ Done | [PR #9](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/9) | 13 |
| B Ý | QueryPlan schema + registry v0, LLM planner có validation và retry (commit 890bd35, ed246da) | 🔄 WIP | Merge ở [PR #13](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/13) ngày 20/11 | 2 |

**Tổng kết ngày:** Contract và UI flow được căn lại cho khớp quyết định HITL trước router; planner có bản đầu với QueryPlan registry.

---

## 2026-11-20

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| B Ý | Implement QueryPlan registry và LLM Planner | ✅ Done | [PR #13](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/13) | 2 |
| A Khuê | Schema theo API contract + mock /query, /decision, /catalog | ✅ Done | [PR #10](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/10) | 5 |
| A Khuê | HITL approval state với in-memory SessionStore | ✅ Done | [PR #11](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/11) | 6 |
| C Sơn | Căn chỉnh data layer marketing/sales UC03, sửa param UC03 và domain registry (commit 694c188, 5f73f04) | 🔄 WIP | Merge ở [PR #12](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/12) ngày 21/11 | 2 |
| D Long | Cập nhật Next.js và frontend (commit 6897a01) | 🔄 WIP | Merge ở [PR #7](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/7) ngày 21/11 | 1 |

**Tổng kết ngày:** Có planner đầu tiên và API mock theo contract kèm state duyệt HITL; data layer UC03 và frontend đang hoàn thiện cho demo.

---

## 2026-11-21

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| C Sơn | Data layer: 2 database, seed, semantic catalog, connectors, golden SQL, căn chỉnh UC03 | ✅ Done | [PR #12](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/12) | 4 |
| B Ý | Planner: cải thiện chuẩn hoá period và business validation | ✅ Done | [PR #15](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/15) | 1 |
| B Ý | Planner: QueryPlan builder B03, SQL template selector, validate query PostgreSQL, spec/eval B04 UC03 | ✅ Done | [PR #17](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/17) | 4 |
| A Khuê | Chuyển CI runner sang self-hosted | ✅ Done | [PR #16](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/16) | 2 |
| D Long | Wireframe/UI flow, frontend contract và web Next.js | ✅ Done | [PR #7](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/7) | 3 |
| A Khuê | Pipeline A03 dev-only từ planner tới executor | ✅ Done | [PR #18](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/18) | 1 |
| A Khuê | Endpoint làm rõ ticket và quyết định 2 gate (A05–A08, A10 một phần) | ✅ Done | [PR #19](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/19) | 6 |
| A Khuê | Bỏ route dev run (follow-up #19) | ✅ Done | [PR #20](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/20) | 2 |

**Tổng kết ngày:** Ngày demo 21/11: data layer, planner, frontend Next.js và luồng ticket 2 gate cùng được merge, nối thành pipeline end-to-end.

---

## 2026-11-22

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| C Sơn | Reconcile KPI UC03 và dựng evidence kiểm chứng được | ✅ Done | [PR #22](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/22) | 1 |
| B Ý | Revert PR #22 | ✅ Done | [PR #23](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/23) | 1 |
| A Khuê | Revert lại bản revert, khôi phục PR #22 | ✅ Done | [PR #24](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/24) | 1 |
| B Ý | Report generator UC03 dựa trên evidence + adapter reconciliation report + integration test | ✅ Done | [PR #21](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/21) | 5 |
| B Ý | Tích hợp report generator vào runtime UC03 | ✅ Done | [PR #25](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/25) | 1 |
| D Long | Docker Compose cho UI, nối backend thật và runbook MVP1 (D04, D05) | ✅ Done | [PR #26](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/26) | 2 |
| B Ý | Thêm 5 evidence đánh giá thủ công MVP1 | ✅ Done | [PR #27](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/27) | 1 |

**Tổng kết ngày:** UC03 có reconciliation + report generator chạy trong runtime, UI chạy Docker nối backend thật; MVP1 có evidence đánh giá đầu tiên.

---

## 2026-11-23

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| B Ý | Thêm setup guide, biến môi trường và query mẫu | ✅ Done | [PR #28](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/28) | 1 |

**Tổng kết ngày:** Bổ sung tài liệu setup để người mới chạy được dự án.

---

## 2026-11-24

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| B Ý | Revise QueryPlan và regenerate report từ feedback analyst, kiểm tra grounding report, final eval suite (commit 5969fab → 4567b67) | 🔄 WIP | Merge ở [PR #29](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/29) ngày 25/11 | 5 |

**Tổng kết ngày:** Chưa có PR merge; agent được thêm khả năng sửa plan/report theo feedback và kiểm tra grounding.

---

## 2026-11-25

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| B Ý | Revise plan/report theo feedback, grounding theo policy, final eval suite | ✅ Done | [PR #29](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/29) | 5 |
| A Khuê | Gate 1 revise qua revise_query_plan | ✅ Done | [PR #30](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/30) | 2 |
| A Khuê | Gate 2 revise qua regenerate_report | ✅ Done | [PR #31](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/31) | 4 |
| C Sơn | Test edge case của reconciliation | ✅ Done | [PR #35](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/35) | 1 |
| C Sơn | Trace lineage UC03 và verify source contracts | ✅ Done | [PR #36](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/36) | 1 |
| D Long | UI Revise 2 Gate theo API thật + 6 manual E2E UI (MVP1) | ✅ Done | [PR #32](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/32) | 3 |
| A Khuê | Sửa Docker: cài deps vào /opt/venv để appuser chạy được uvicorn | ✅ Done | [PR #33](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/33) | 3 |

**Tổng kết ngày:** Revise ở cả 2 gate hoàn chỉnh từ agent, API tới UI; data layer có thêm test edge case và lineage.

---

## 2026-11-26

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Giới hạn số LLM call mỗi ngày và max_tokens (LLM10) | ✅ Done | [PR #37](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/37) | 3 |
| A Khuê | Input guardrail chặn ký tự ẩn và injection marker (LLM01) | ✅ Done | [PR #38](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/38) | 1 |
| D Long | Hiển thị lỗi 422 / 429 theo LLM guard + 5 manual E2E UI Revise 2 Gate | ✅ Done | [PR #39](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/39) | 2 |
| A Khuê | Thêm param exclude_channels cho template marketing UC03 và reconciliation | ✅ Done | [PR #40](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/40) | 2 |
| C Sơn | Validate số liệu report UC03 trước Gate 2 | ✅ Done | [PR #41](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/41) | 1 |
| A Khuê | Viết tiêu chí pilot go/no-go | 🔄 WIP | [PR #43](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/43) (đang mở) | 2 |
| C Sơn | Thêm evidence Gate 3 chạy local | 🔄 WIP | [PR #44](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/44) (đang mở) | 1 |

**Tổng kết ngày:** Tập trung hardening: LLM guard (LLM01, LLM10) kèm UI báo lỗi, và validate số liệu trước Gate 2; bắt đầu chuẩn bị tiêu chí pilot và evidence Gate 3.

---

## 2026-11-27

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Lưu ticket vào Postgres JSONB | ✅ Done | [PR #42](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/42) | 5 |
| B Ý | Hỗ trợ loại trừ channel trong planner và plan revision | ✅ Done | [PR #46](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/46) | 2 |
| D Long | Hiển thị exclude_channels ở ô Tham số Gate 1 | ✅ Done | [PR #45](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/45) | 1 |
| A Khuê | Viết reliability report | 🔄 WIP | [PR #47](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/47) (đang mở) | 2 |
| B Ý | Thêm validator grounding cho report cuối | 🔄 WIP | [PR #48](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/48) (đang mở) | 1 |
| A Khuê | Redeploy 9d5ecc4 lên Railway, bật TICKET_DB_URL, test restart ticket vẫn còn | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |
| A Khuê | Redeploy 63f2628 (gồm #45 #46) lên Railway | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |

**Tổng kết ngày:** Ticket được lưu bền vững trong Postgres (đã verify trên Railway sau restart) và tính năng exclude_channels hoàn chỉnh từ planner tới UI; reliability report và grounding validator đang review.

---

## 2026-11-28

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| B Ý | Thêm semantic benchmark và business knowledge base cho agentic RAG | ✅ Done | [PR #51](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/51) | 2 |
| C Sơn | Thêm evidence Gate 3 chạy local + sửa theo review | ✅ Done | [PR #44](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/44) | 2 |
| A Khuê | Validate grounding edited_summary khi approve Gate 2 | ✅ Done | [PR #50](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/50) | 1 |
| A Khuê | Viết reliability report | ✅ Done | [PR #47](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/47) | 2 |
| B Ý | Mở rộng analytical capabilities với runtime integration | ✅ Done | [PR #52](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/52) | 3 |
| A Khuê | Redeploy 8723f20 (#48 #50 #52) + test live Gate 2: sai số → 422, y nguyên draft → published | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |

**Tổng kết ngày:** Agentic RAG có knowledge base + benchmark baseline, Gate 2 chặn edited_summary không grounded, planner mở rộng analytical capabilities kèm runtime integration guards; evidence Gate 3 và reliability report đã merge.

---

## 2026-11-30

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | INT-02: bật `query_metric` ở runtime | ✅ Done | [PR #62](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/62) | 2 |
| A Khuê | INT-02: bảng metric theo campaign cho evidence `query_metric` | ✅ Done | [PR #63](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/63) | 1 |
| A Khuê | INT-02: xếp hạng campaign theo metric (`rank_metric`) end to end | ✅ Done | [PR #64](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/64) | 3 |
| A Khuê | INT-02: lọc campaign theo ngưỡng metric (`filter_metric`) end to end | ✅ Done | [PR #65](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/65) | 1 |
| A Khuê | INT-02: xu hướng metric qua nhiều kỳ (`trend_analysis`) end to end | ✅ Done | [PR #66](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/66) | 1 |
| A Khuê | Lưu bộ đếm `LLM_DAILY_CAP` vào Postgres | ✅ Done | [PR #61](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/61) | 1 |
| A Khuê | Planner: few-shot cho 4 intent INT-02, toán tử ngưỡng tiếng Việt và giới hạn xếp hạng | ✅ Done | [PR #68](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/68) | 6 |
| A Khuê | Planner: sửa lọc kênh (trường kênh đặt sai chỗ, thiếu phạm vi kênh) | 🔄 WIP | Merge ở [PR #69](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/69) ngày 01/12 | 3 |

**Tổng kết ngày:** 4 intent metric INT-02 chạy end to end (bảng tính bằng code, tóm tắt render tất định), D hiển thị bảng metric / trend trên UI ([PR #67](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/67)), và trần LLM lưu bền ở Postgres.

---

## 2026-12-01

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Planner: sửa lọc kênh, hết 502 | ✅ Done | [PR #69](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/69) | 3 |
| A Khuê | Planner: điền domain còn thiếu theo registry trước khi validate | 🔄 WIP | Merge ở [PR #70](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/70) ngày 02/12 | 1 |

**Tổng kết ngày:** Planner ổn định hơn ở lọc kênh và domain của metric.

---

## 2026-12-02

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Planner: điền domain còn thiếu theo registry trước khi validate | ✅ Done | [PR #70](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/70) | 1 |
| A Khuê | Planner: không đọc "trừ" trong phép tính và phần chữ phía sau như mệnh đề loại kênh | ✅ Done | [PR #71](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/71) | 1 |
| A Khuê | Planner: RAG few-shot sau cờ `PLANNER_RAG_EXAMPLES`, đo 5 cấu hình trên AR02 held-out | ✅ Done | [PR #73](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/73) | 4 |
| A Khuê | Thay OpenAI key trên Railway và `.env` (key cũ bị `401`) | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |
| A Khuê | Redeploy `0ff9f6cd` lên Railway, bật `PLANNER_RAG_ENABLED` + `PLANNER_RAG_EXAMPLES` | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |
| A Khuê | Kiến trúc RAG 2 tầng, báo cáo ablation, journal tuần, README / worklog; timeout few-shot; lời nhắn lỗi INT-02 và format số VND | 🔄 WIP | [PR #74](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/74) (đang mở) | 6 |

**Tổng kết ngày:** RAG 2 tầng cho Planner vào `develop` và bật trên live: B làm RAG tài liệu ([PR #72](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/72)), A làm RAG few-shot (PR #73); status đúng trên AR02 held-out 53.8% → 96.2%.

---

## 2026-12-12

| Member | Task | Status | Output | Commits |
|--------|------|--------|--------|------|
| A Khuê | Redeploy `f75d00f` (#135–#158) lên Railway, bật `BUSINESS_INSIGHTS_ENABLED` | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |
| A Khuê | Redeploy web `e4dd809` (#160 landing) lên Railway | ✅ Done | [Live URL](https://web-production-242c229d.up.railway.app) | — |

**Tổng kết ngày:** Live trên Railway đã có `develop` tới #160, bật Business Insights ở Gate 2.

---

<!-- Format: copy block trên cho mỗi ngày làm việc -->
