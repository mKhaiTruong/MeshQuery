# Security check 12/2026 — DB và dependency/secret scan

Đầu việc **3 + 5 của [issue #116](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/issues/116)**,
owner C (@son309), reviewer A/B. Nhánh `test/security-db-and-scan` tạo từ
`develop@edd7847b5c6ad5be4563a5fbec6b21a92654e370`, đã có PR #114 và #115.
Đợt kiểm tra 08/12/2026 trên Windows, Python app 3.11.9, PostgreSQL Docker 16.16.
Các artifact được tạo trong worktree chưa commit; mỗi artifact ghi SHA của script thực sự đã chạy.

## Phạm vi và tiêu chí

| Yêu cầu | Thực hiện | Bằng chứng |
|---|---|---|
| Đúng user connector, có đọc/ghi được không | Đọc Settings theo cùng thứ tự `.env`, `.env.db`; chỉ cho loopback; truy vấn identity/ACL và thử DML độc lập với SQL guard | [db_permissions.json](db_permissions.json) |
| Kiểm dependency môi trường repo | pip-audit 2.10.1 trong tool venv riêng, `--path` trỏ đúng site-packages của app; không `--fix` | [dependency_audit.json](dependency_audit.json) |
| Toàn lịch sử Git đã fetch | Gitleaks 8.30.1, `--all --full-history -m`, 397 commit / 107 ref, clone không shallow | [secret_scan_summary.json](secret_scan_summary.json) |
| Cả `.ai-log/` local | Quét `dir` riêng vì log bị Git ignore; manifest trước/sau khớp, 4 file kể cả `.gitkeep` | `local_ai_logs` và `ai_logs` trong artifact |
| Báo cáo + đề xuất | Giữ cảnh báo gốc, phân loại vị trí, lưu severity/source và đề xuất; không sửa luồng chính | [Báo cáo chung](../../docs/guardrails_safety_report.md#3-security-check-122026) |

Đây là kiểm tra **local/dev**. Chưa xác minh quyền hoặc dependency của Railway đang chạy.
Không đổi GRANT/REVOKE, schema/seed, app config, `requirements.txt`, CI hoặc code `src/`.
Chỉ kiểm hai data product Marketing/Sales. `tickets_db` phục vụ ghi trạng thái ticket là phạm vi khác;
không áp chính sách reader của hai connector lên tài khoản ticket store.

## 1. Quyền DB thực tế

| DB | Endpoint local | User thực tế | Bảng SELECT đạt | INSERT / UPDATE / DELETE bị từ chối |
|---|---|---|---:|---:|
| Marketing | 127.0.0.1:5433 | marketing_reader | 2/2 | 6/6 |
| Sales | 127.0.0.1:5434 | sales_reader | 3/3 | 9/9 |

Hai user không có cờ superuser/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS,
quyền CREATE database/schema, quyền sở hữu hoặc đường membership tới owner/writer trên các bảng được kiểm tra.
Các bảng nghiệp vụ có SELECT, không có INSERT/UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER.

Phép thử kết nối trực tiếp PostgreSQL bằng **cùng reader credential**, đặt transaction của riêng phiên audit
`default_transaction_read_only=off`. Điều này tách kiểm tra **quyền tài khoản** khỏi việc connector
chặn non-SELECT hoặc bật read-only transaction. Cả 15 lệnh đều trả SQLSTATE **42501 insufficient_privilege**;
25006 read_only_sql_transaction không được tính thành bằng chứng ACL.

Các câu INSERT/UPDATE/DELETE dùng `WHERE FALSE`, không tạo/sửa/xóa dòng; savepoint và transaction luôn rollback.
Nếu phát hiện ACL đã cho phép ghi/owner từ bước metadata, công cụ ghi finding và không thử thực thi các quyền đó.
Không chạy DROP hoặc TRUNCATE; khả năng DROP được xem xét bằng owner/schema owner/role membership,
không nhận là đã thực hiện phép thử DDL. TEMP privilege mặc định vẫn có, nên kết luận là chỉ đọc **bảng nghiệp vụ**,
không phải tài khoản không thể tạo dữ liệu tạm. Chưa audit SECURITY DEFINER routine hoặc schema ngoài `public`.

Đề xuất: A chạy lại kiểm tra identity/ACL tương đương trên cấu hình live trước khi kết luận về Railway.
Hiện không có finding quyền DB local cần sửa. Mọi thay đổi quyền live để A/B review và A thực hiện.

## 2. Dependency audit

Đã kiểm **70 package** đang cài trong `.venv`, không skip package, inventory trước/sau không đổi.
Các phiên bản đang cài thỏa `requirements.txt`; `pip check` trả `No broken requirements found`.
pip-audit trả **21 bản ghi advisory** ở 2 package; gom bản ghi có ID/alias trùng thành **11 nhóm advisory**:

| Package hiện tại | Advisory/CVE | Severity theo OSV/GHSA | Bản sửa được advisory nêu |
|---|---|---|---|
| pip 24.0 | [CVE-2025-8869](https://osv.dev/vulnerability/GHSA-4xh5-x5gv-qwph) | MODERATE | 25.3 |
| pip 24.0 | [CVE-2026-1703](https://osv.dev/vulnerability/GHSA-6vgw-5pg2-w6jp) | LOW | 26.0 |
| pip 24.0 | [CVE-2026-3219](https://osv.dev/vulnerability/GHSA-58qw-9mgm-455v) | MODERATE | 26.1 |
| pip 24.0 | [CVE-2026-6357](https://osv.dev/vulnerability/GHSA-jp4c-xjxw-mgf9) | MODERATE | 26.1 |
| pip 24.0 | [CVE-2026-8643](https://osv.dev/vulnerability/GHSA-wf93-45jw-7689) | MODERATE | 26.1.2 |
| pip 24.0 | [CVE-2026-13346](https://osv.dev/vulnerability/GHSA-qwm4-qh6w-59xr) | MODERATE | 26.2 / 26.2.0 |
| setuptools 65.5.0 | [CVE-2022-40897](https://osv.dev/vulnerability/GHSA-r9hx-vwmv-q579) | HIGH | 65.5.1 |
| setuptools 65.5.0 | [CVE-2024-6345](https://osv.dev/vulnerability/GHSA-cx63-2mw6-8hw5) | HIGH | 70.0.0 |
| setuptools 65.5.0 | [CVE-2025-47273](https://osv.dev/vulnerability/GHSA-5rjg-fvgr-3xxf) | HIGH | 78.1.1 |
| setuptools 65.5.0 | [CVE-2026-59890](https://osv.dev/vulnerability/GHSA-h35f-9h28-mq5c) | MODERATE | 83.0.0 |
| setuptools 65.5.0 | [GHSA-xmj3-9gf7-h52w](https://osv.dev/vulnerability/GHSA-xmj3-9gf7-h52w) | LOW | 84.1.0 |

Tổng hợp: **3 HIGH, 6 MODERATE, 2 LOW**. Severity/CVSS lấy từ advisory công khai;
nếu không lấy được metadata thì ghi UNKNOWN, không tự đoán mức độ.

Đây là phát hiện ở công cụ cài/build package trong venv local; không suy ra endpoint app có thể bị khai thác trực tiếp.
Mốc sửa cao nhất trong các advisory nhận được là pip 26.2 và setuptools 84.1.0.
Đề xuất A/B chọn phiên bản đã vá tương thích Python 3.11, chạy lại audit/test/build trong PR nâng công cụ riêng.
Nhánh này chưa nâng package và chưa kiểm chứng các phiên bản đề xuất.

Không quét npm, OS package hoặc Docker image trong mục này. `pip-audit --path` kiểm inventory đã cài,
không resolve một môi trường mới từ các ràng buộc `>=` trong requirements.
Tool venv nằm trong `logs/security-tools/` đã ignore, không được tính vào 70 package của app.

## 3. Secret scan và phân loại cảnh báo

Gitleaks **không gửi nội dung source/log ra ngoài**. Hai scope tách biệt:

- Git: mọi ref đã fetch từ origin và tag, bao gồm diff merge qua `-m`; 397 commit reachable / 107 ref.
- Local AI log: `.ai-log/`, gồm archive và hàng đợi hiện có trên máy. Manifest byte/hash trước/sau khớp.

Kết quả gốc: **85 finding** trong Git, **0 finding** trong local AI log. Cả 85 đều là rule `generic-api-key`:

| Vị trí | Finding qua lịch sử | Đối chiếu source |
|---|---:|---|
| `eval/pilot/backend_events.txt` | 84 | Dòng log có dạng cố định `api error ticket=<UUID> status=<code> code=<name>`; identifier ticket bị heuristic nhận nhầm |
| `docs/guide/chapter-13.md:455` tại commit `8b8a480` | 1 | Ví dụ dưới heading `# SAI: Hardcoded API key`, literal rút gọn có dấu `...`, không phải credential đầy đủ |

Phần `history_location_review` giữ reference và lý do phân loại; không ghi lại UUID/credential/literal.
Chưa xác nhận có secret thật trong các finding trên qua đối chiếu source; A/B vẫn review kết luận phân loại.
Không thử sử dụng key với provider và không dùng allowlist để làm mất cảnh báo.
Status gốc vẫn **FINDINGS**, cả 85 vị trí vẫn giữ `NEEDS_REVIEW`; lớp giải thích được lưu riêng.

Profile [gitleaks-audit.toml](../../scripts/security/gitleaks-audit.toml) dùng default rules,
không thêm allowlist của dự án, không dùng baseline suppression, bỏ qua comment `gitleaks:allow`.
Tool chạy `--redact=100`; báo cáo cuối chỉ giữ rule, file, dòng, commit và reference.
Không giữ Secret/Match/Line, tác giả/email hoặc commit message trong artifact.

Phạm vi không gồm reflog/unreachable object, fork hoặc ref chưa fetch, nội dung dịch vụ log từ xa,
hay mọi file untracked khác như `.env` private. Cơ chế rule/entropy có giới hạn; số finding bằng 0
không chứng minh tuyệt đối rằng mọi loại secret đều vắng mặt. Nếu review sau này xác nhận secret thật,
báo A qua kênh riêng để rotate, không dán giá trị vào issue/PR và không tự viết lại Git history.

## 4. Tái hiện từ root — PowerShell

```powershell
$env:PYTHONUTF8 = '1'
docker compose --env-file .env.db up -d marketing_db sales_db

# Chọn thư mục output mới cho mỗi lượt để không ghi đè bằng chứng
New-Item -ItemType Directory -Path eval/security_check_2026_12/review_01
.\.venv\Scripts\python.exe scripts/check_db_reader_permissions.py --probe-writes --output eval/security_check_2026_12/review_01/db_permissions.json

# Tool venv riêng; giữ nguyên .venv đang được audit
python -m venv logs/security-tools/pip-audit-2.10.1
.\logs\security-tools\pip-audit-2.10.1\Scripts\python.exe -m pip install pip-audit==2.10.1

# Gitleaks là binary Windows chính thức đã đối chiếu checksum, xem bên dưới
git fetch origin --tags
python -X utf8 scripts/run_security_scans.py --audit-python logs/security-tools/pip-audit-2.10.1/Scripts/python.exe --gitleaks logs/security-tools/gitleaks-8.30.1/gitleaks.exe --output-dir eval/security_check_2026_12/review_01
```

Gitleaks được tải từ [release v8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1),
asset `gitleaks_8.30.1_windows_x64.zip`, SHA-256 đối chiếu với checksums chính thức:
`d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e`.
Auditor lần chạy này dùng Python hệ thống 3.13 để tra HTTPS; môi trường app được kiểm vẫn là Python 3.11.9.

DB CLI: mặc định chỉ xem metadata/SELECT; `--probe-writes` bật phép thử local.
Non-loopback endpoint bị từ chối trước kết nối cả hai DB. Lỗi kết nối chỉ ghi loại và SQLSTATE.
Scan CLI: exit 0 khi mọi scope PASS; 1 khi có finding hoặc coverage chưa đủ; 2 khi tham số sai.
Không nối exit code này thành deploy gate. Raw scanner JSON/stderr được capture ở thư mục tạm dưới `logs/`
đã ignore; thư mục tạm chỉ nằm trong workspace và được dọn sau khi lọc dữ liệu.

## 5. Kiểm tra và ranh giới PR

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_security_db_permissions.py tests/test_security_scan_reports.py -q --basetemp .pytest_cache/security-review-01
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short --basetemp .pytest_cache/security-full-review-01
.\.venv\Scripts\python.exe -m ruff check src/ tests/ scripts/check_db_reader_permissions.py scripts/run_security_scans.py
.\.venv\Scripts\python.exe -m pip check
```

37 test mới kiểm rollback/no-commit, giới hạn loopback, quyền qua membership, phân biệt 42501 với 25006,
không thử ghi khi ACL đã rộng, lỗi kết nối/cleanup không lộ dữ liệu, dedup alias, coverage thiếu không PASS,
redaction report, failure/exit code và không ghi đè artifact. Full suite thực tế:
**1617 passed, 15 skipped**, 46.84 giây. Test mới đều offline; kiểm DB thật là lượt CLI có artifact riêng.
Lint phạm vi CI và hai script mới sạch. Các lỗi Ruff có sẵn ngoài phạm vi được giữ nguyên.

Đã đối chiếu PR #117: các file đang đổi ở Planner/Builder/schema/report metric/test nghiệp vụ
không trùng các file mới của nhánh audit này. File chung duy nhất có chỉnh ở đây là
`docs/guardrails_safety_report.md`, chỉ thêm mục Security check; giữ nguyên phần cũ.
Khi các branch audit trail/GS03/checklist sau này cùng sửa báo cáo, cập nhật develop sau mỗi lần merge.

Không nhận là đã hoàn thành audit trail, durable execution, quota theo user, GS03 live hoặc checklist sau deploy.
PR nhánh này dùng **Refs #116**, không Closes #116. Tài liệu ở `docs/guide/` chỉ được đọc để phân loại finding,
không được sửa; nhánh không làm thay đổi Technical Book.

Nguồn công cụ: [pip-audit](https://github.com/pypa/pip-audit),
[Gitleaks](https://github.com/gitleaks/gitleaks),
[PostgreSQL 16 privilege inquiry](https://www.postgresql.org/docs/16/functions-info.html#FUNCTIONS-INFO-ACCESS-TABLE).
