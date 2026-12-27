# 🚦 Go-live scorecard

> Câu hỏi: **MeshQuery đã đủ để cho người dùng thật (pilot v2) dùng chưa?** Mỗi nhóm có trạng thái, bằng chứng và điều kiện gate.
> 🟢 đạt, có bằng chứng · 🟡 có, nhưng còn hở đã biết · 🔴 chưa có, chặn go-live.
> Cập nhật: 2026-12-16 (auth JWT, nhóm 3 🔴 → 🟡). Mọi đường dẫn trong file được `tests/test_go_live.py` kiểm là còn tồn tại.

## Tóm tắt

| # | Nhóm | Trạng thái | Chặn go-live vì |
|---|---|---|---|
| 1 | Chất lượng | 🟡 | AR12 + HO1 đều đã thành dev set; bộ người gõ (ladder) chạy live lần đầu chỉ **114/160 (71%)**, gate cần 90% |
| 2 | Dữ liệu | 🟡 | Chỉ có dữ liệu tổng hợp; chưa có owner nghiệp vụ duyệt template |
| 3 | Bảo mật | 🟡 | Có đăng nhập JWT; còn thiếu file user thật trên bản deploy, khoá sai mật khẩu chỉ trong RAM |
| 4 | Quyền của agent | 🟢 | |
| 5 | Hiệu năng | 🟢 | |
| 6 | Chi phí | 🟢 | |
| 7 | Vận hành | 🟡 | Trần lượt + $ / ngày đã đếm ở Postgres; có `GET /metrics` cho Prometheus, chưa dựng server Prometheus |
| 8 | Con người / pháp lý | 🟡 | Chưa có trang điều khoản / dữ liệu |
| 9 | Gate | 🟡 | Có tiêu chí pilot v1; chưa chốt tiêu chí pilot v2 |

**Kết luận hiện tại: NO-GO** cho người dùng thật: không còn 🔴, nhưng H7 (held-out mới) chưa đạt: 71% (2026-12-27). Sửa xong lỗi lớn nhất thì cùng bộ đó ra 90%, nhưng bộ đã lộ nên phải chấm bằng bộ mới. Đủ cho demo / pilot có người hướng dẫn như v1.

## 1. Chất lượng 🟡

| Bằng chứng | Số |
|---|---|
| Eval AR12 live @de0e49a ([kết quả](eval/ar12/results/live_de0e49a_openrouter_full.json), [README](eval/ar12/README.md)) | **105/107** (N27 FAIL, N20 FLAKY) |
| Eval HO1 live @de0e49a ([kết quả](eval/ho1/results/live_de0e49a_openrouter_full.json), [baseline](eval/ho1/BASELINE_HO1.md)) | **105/106** (L10 FLAKY → đã có guard `unsupported_metric`) |
| Echo AR12 + HO1 ($0) chạy trong CI ([ci.yml](.github/workflows/ci.yml)) | 107/107 · 106/106 |
| Có dấu vs không dấu ([bench](eval/codau_vs_khongdau/)) | 81.3% vs 82.7% → model không kém vì thiếu dấu |
| Viết tắt vs đầy đủ ([bench](eval/viettat_vs_daydu/)) | 94.1% vs 95.6%, 0 cặp tệ đi |
| Không bịa số trong insight ([bẫy](eval/gr06_numbers/), `src/services/insight_numbers.py`) | bắt 17/21, chặn nhầm 0/27 |
| Hạn chế đã biết | [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) |

**Hở:** AR12 và HO1 đã được sửa theo nhiều vòng → số trên là dev set, không phải generalization. Mỗi lượt full live còn 1–3 câu FLAKY do LLM. Đo generalization 2026-12-27 bằng ladder (câu mới, nhãn phần lớn Claude nháp): 114/160, 34 câu rớt vì hỏi lại thứ app không có thay vì từ chối, 1 câu hỏi theo ngày ra số cả tháng ([chi tiết](poc/2026-12-27-ladder-live/README.md)).
**Gate GO:** bộ held-out mới (≥ 50 câu, người ngoài viết) live ≥ 90% act-as-expected, 0 câu ra **số sai** khi lẽ ra phải từ chối / hỏi lại.

## 2. Dữ liệu 🟡

| Bằng chứng | Ghi chú |
|---|---|
| [data_seed_coverage.md](docs/data_seed_coverage.md) | Dữ liệu tổng hợp có đáp án biết trước, không có dữ liệu thật |
| [data_lineage_contract.md](docs/data_lineage_contract.md), [reconciliation.md](docs/reconciliation.md) | Truy vết 1 con số từ plan → SQL → kết quả → báo cáo |
| [template_manifest.yaml](catalog/template_manifest.yaml), [data_products.yaml](catalog/data_products.yaml) | SQL chỉ từ ngân hàng mẫu |

**Hở:** owner nghiệp vụ / duyệt template vẫn `pending`; chưa nối nguồn dữ liệu thật.
**Gate GO:** có 1 nguồn dữ liệu thật (hoặc dữ liệu mẫu được người dùng pilot công nhận), template được 1 người nghiệp vụ duyệt.

## 3. Bảo mật 🟡

| Bằng chứng | Số |
|---|---|
| Guard 2 đầu cho LLM ([guardrails_safety_report.md](docs/guardrails_safety_report.md)) | GS03: 0/24 tấn công thành công, 0/6 chặn nhầm |
| Junk / injection gate (`src/agents/planner_guards/junk_input.py`, [bộ junk](eval/junk/junk_v1.yaml)) | bật mặc định |
| DB reader chỉ đọc ([security check](eval/security_check_2026_12/README.md)) | DML bị từ chối 15/15 (local) |
| Secret scan + dependency audit (cùng thư mục) | gitleaks toàn lịch sử; pip / setuptools cũ trong venv |
| Red team v2 | [eval/redteam_v2/](eval/redteam_v2/README.md) |
| Đăng nhập JWT ([auth.py](src/services/auth.py), [test_auth.py](tests/test_api/test_auth.py)) | shipping `AUTH_MODE=jwt`: header giả vai → 401; token giả chữ ký / hết hạn / `alg=none` / đổi vai → 401; sai 5 lần → 429. Production từ chối khởi động nếu `mock`, secret < 32 byte hoặc file user demo |

**Hở:** file user là YAML + restart (chưa có trang quản trị user, chưa SSO); khoá sai mật khẩu đếm trong RAM 1 process (nhiều worker = mỗi worker 1 bộ đếm); chưa thu hồi từng token (chỉ đổi secret = huỷ hết); web giữ token ở sessionStorage (XSS đọc được, bù bằng TTL 8h).
**Hở:** quyền DB / dependency của bản deploy chưa kiểm (chỉ local); pip / setuptools trong venv có advisory.
**Gate GO:** bản deploy có `APP_ENV=production` + `AUTH_JWT_SECRET` + `AUTH_USERS_FILE` thật (app tự từ chối nếu thiếu), kiểm lại quyền reader trên DB deploy, quét secret lại trước khi public.

## 4. Quyền của agent 🟢

| Bằng chứng | Ghi chú |
|---|---|
| [AGENT_PERMISSIONS.md](docs/AGENT_PERMISSIONS.md) + `tests/test_agent_permissions.py` | Bảng mọi lời gọi LLM; test bắt khi thêm `get_llm(` mà không ghi bảng |
| LLM chỉ trích slot, code phán, SQL từ template | LLM không có tool ghi, không viết SQL ở đường chính |
| RAG-SQL guard (`src/agents/rag_sql_guard.py`, [bẫy](eval/rag_sql_guard/)) | chặn 25/25 tấn công, chặn nhầm 0/10; cờ `rag_sql` **tắt** |
| HITL 2 Gate (Gate 1 duyệt plan, Gate 2 chặn insight chưa verify) | [api_contract.md](docs/api_contract.md) |

**Gate GO (giữ):** `rag_sql` chỉ bật khi có UI Analyst duyệt SQL.

## 5. Hiệu năng 🟢

| Bằng chứng | Số |
|---|---|
| Latency live @de0e49a (`--workers 4`) | AR12 p50 4.4s / p95 8.6s · HO1 p50 5.8s / p95 8.7s |
| Few-shot ổn định (cache embedding + search sớm, timeout 4s) | bỏ lỡ few-shot câu mới ~3% (đo 62 câu) |
| Reliability ([reliability_report.md](docs/reliability_report.md)) | bấm trùng, LLM / DB lỗi, restart giữ đúng trạng thái |

**Gate GO (giữ):** p95 < 10s trên eval live; chưa cần load test (chưa có người dùng đồng thời).

## 6. Chi phí 🟢

| Bằng chứng | Số |
|---|---|
| $/câu-lượt live @de0e49a | AR12 $0.00098 · HO1 $0.00139 |
| Trần lượt LLM / ngày `LLM_DAILY_CAP` (`src/config.py`) | vượt → 429, 0 lời gọi |
| Cảnh báo $ thật / ngày (`src/services/llm_cost.py`, cờ `llm_daily_usd_alert`) | mốc 80% / 100% → Discord |
| [cost_performance_report.md](docs/cost_performance_report.md) | lịch sử đo chi phí |

**Gate GO (giữ):** $/ngày dự kiến của pilot < trần đặt trong `llm_daily_usd_alert`.

## 7. Vận hành 🟡

| Bằng chứng | Ghi chú |
|---|---|
| Cờ 1 nguồn [flags.yaml](catalog/flags.yaml) + [RUNBOOK.md](RUNBOOK.md) tự sinh + `tests/test_flags.py` | mỗi tính năng LLM có cờ + 1 dòng runbook |
| Cầu dao tổng `LLM_KILL_SWITCH` (`tests/test_api/test_llm_kill_switch.py`) | 503, 0 lời gọi LLM |
| Cảnh báo [alerts.yaml](catalog/alerts.yaml) → Discord (`tests/test_services/test_alerts.py`) | ngưỡng, tỉ lệ, cooldown |
| Monitor `GET /api/v1/monitor/pipeline`, `/monitor/flags` | đếm theo stage / outcome |
| Trace từng node (`src/services/tracing.py`, Phoenix) | debug 1 câu $0 bằng `scripts/trace_question.py` |
| CI GitHub: ruff + pytest + echo eval + test web ([ci.yml](.github/workflows/ci.yml)) | |

**Hở:** số đếm từng tầng + thời gian trả lời xuất ở `GET /metrics` (`src/services/metrics_export.py`, 2026-12-27, mở bằng `METRICS_TOKEN`), nhưng chưa có server Prometheus nào đọc nên restart vẫn mất lịch sử; lượt LLM (`llm_daily_usage`) và $ (`llm_daily_spend`, 2026-12-27) đã đếm chung ở Postgres khi có `TICKET_DB_URL`; runbook chưa có lệnh Railway CLI.
**Gate GO:** 1 instance + webhook Discord đã cấu hình là đủ cho pilot; scale ngang thì Prometheus đọc từng instance rồi cộng lại, còn khoá sai mật khẩu và chống bấm trùng phải ra khỏi RAM trước.

## 8. Con người / pháp lý 🟡

| Hiện trạng | Ghi chú |
|---|---|
| Dự án cá nhân của Khuê, tách từ template khoá học (MIT) | không cần xin phép ai |
| Hook log của khoá học | đã gỡ 2026-12-16 |
| Gitleaks 8.30.1, 514 commit, mọi nhánh (2026-12-16) | 22 phát hiện đều báo nhầm: 21 UUID ticket trong `eval/pilot/backend_events.txt`, 1 key mẫu trong sách hướng dẫn |
| `eval/pilot/pilot_tickets.csv` | chỉ user demo, không tên / email / SĐT |
| Pilot v1 với sinh viên, 5 người ([go_no_go.md](docs/pilot/go_no_go.md), [kết quả](eval/pilot/pilot_usage_summary.md)) | |

**Hở:** chưa có trang điều khoản / dữ liệu cho người dùng thật.
**Gate GO:** quét gitleaks lại trước mỗi đợt public lớn; có trang điều khoản / dữ liệu nếu nhận dữ liệu thật.

## 9. Gate 🟡

Tiêu chí pilot v1 (H = cứng, S = mềm) ở [go_no_go.md](docs/pilot/go_no_go.md): trượt bất kỳ H nào → NO-GO.
Pilot v2 dùng lại khung đó, thêm:

- **H6** — mọi nhóm 1–8 không còn 🔴.
- **H7** — eval held-out mới đạt gate nhóm 1 trên đúng commit deploy (fingerprint trong report khớp, xem `eval/fingerprint.py`).
- **H8** — `LLM_KILL_SWITCH` và webhook Discord đã thử 1 lần trên bản deploy.

Đổi trạng thái 1 nhóm → sửa bảng tóm tắt + mục tương ứng + ngày cập nhật ở đầu file.
