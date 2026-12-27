# Phần C — UC03 Reconciliation

Đường truy vết dữ liệu và bảng đối chiếu semantic contract hiện tại:
[data_lineage_contract.md](data_lineage_contract.md).

Phạm vi theo phân công điều chỉnh: dùng Executor hiện có, tích hợp đối soát Marketing/Sales,
tính KPI và tạo EvidenceBundle cho B. Tuân thủ `api_contract.md` §1 #9, #16–18 và §5;
không đổi field/status/endpoint, không tạo định nghĩa nghiệp vụ ngoài contract.

## Interface

`execute_plan` → `DomainResult[]` → `ReconciliationEngine.reconcile(plan, results)` → `EvidenceBundle`.
`ReconciledReportBuilder` thực hiện Protocol `ReportBuilder.build/sources`; `TicketService` dùng adapter này mặc định.
B có thể gọi engine rồi dùng EvidenceBundle tạo lời báo cáo; C không triển khai LLM Writer hoặc Number check.

- Kiểm tra result khớp query ID/domain, đúng kỳ, đủ cột, không trùng/null khóa,
  không trùng cột, không có số không hữu hạn, spend không âm; sai → grain fail và rows rỗng.
- Hai data product/seed hiện dùng VND; yêu cầu currency khác bị từ chối bằng grain fail,
  không giả định đã chuyển đổi tiền tệ. DomainResult không có metadata tiền tệ runtime.
- DuckDB in-memory left join từ Marketing theo `period × campaign_id`. Không join DB trực tiếp.
- Sales không khớp Marketing không xuất hiện trong ROAS, nhưng giữ nguyên trong domain_results
  với query_id/domain. Không kết luận sales-only là lỗi mapping: có thể do lọc channels.
- Marketing không có Sales được reconciled_revenue=0 theo contract. Chỉ spend=0 mới trả ROAS=null.
- Sales SQL đã aggregate refund theo order trước khi phân bổ Linear; engine không áp credit_weight lần hai.
- Reported ROAS = attributed_revenue/ad_spend; Reconciled ROAS = reconciled_revenue/ad_spend.
- Khi có flag_roas_gap: median riêng mỗi kỳ trên campaign spend>0 sau filter channels;
  cao là >= median, thấp là < low_ratio × Reported ROAS (mặc định 0.7).
  So ngưỡng bằng Decimal; tiền giữ dạng chuỗi qua DuckDB để không mất precision trước khi tính.
- Nếu kỳ không có campaign đủ điều kiện, không tạo median giả: bỏ key kỳ đó trong thresholds;
  campaign zero-spend không có cờ. Consumers đọc thresholds theo key optional.
- Khi compare_period: giữ rows cả hai kỳ; so metric theo args base/target/metrics;
  thiếu campaign ở một kỳ hoặc tỷ lệ null thì diff=null.
- Plan đơn domain giữ RawReportBuilder: schema EvidenceRow bắt buộc cột Marketing;
  không suy ra doanh thu đối soát khi chưa query Sales.
- Từ 2026-12-27 (issue #7) lời của báo cáo có ROAS đối soát nói phần doanh thu Sales-only bị bỏ ra: số tiền + nguồn
  (`metric_evidence.left_out_sales`). Có lọc kênh thì im lặng, vì dòng Sales không ghi kênh nên không phân biệt được
  "không chạy quảng cáo" với "bị lọc ra". Analyst bỏ câu này được, sửa số trong câu thì Gate 2 chặn.
- Không thêm field API unmatched/coverage/unexplained_difference khi schema chưa có.
  Không suy diễn nguyên nhân chênh lệch Marketing reported revenue và Sales net revenue.

## Bàn giao cho A/B

Với UC03, writer B sinh summary_text từ evidence C và trả DraftReport qua Protocol hiện có.
ROAS trong evidence giữ nguyên precision. Với UC03, lời do writer sinh được kiểm độc lập
với evidence: khớp thì `checks.number=pass`; sai thì `checks.number=fail` và `summary_text=null`.
Analyst phải approve Gate 2 và có thể sửa lời bằng edited_summary.
Sources lấy bảng từ manifest theo template_id/version;
metadata dùng cho Analyst/Manager không chứa SQL, còn query_id giữ trong evidence thô của Analyst.
Manifest chỉ thêm metadata tables, không đổi SQL hoặc template_version.

Phân công mới giao engine cho C; các bảng owner B trong contract cũ mô tả aggregator nay được
thực hiện bởi C. Ranh giới và schema của A/B được giữ nguyên.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest tests/test_services/test_reconciliation.py tests/test_api/gates/ -q
.\.venv\Scripts\python.exe -m pytest tests/test_b04_evaluation.py -q
.\.venv\Scripts\python.exe scripts/run_golden_sql.py
```

Tests engine dùng expected aggregate trong golden/uc03_cases.yaml và fixture biên độc lập;
không gọi API trả phí. HTTP tests chạy Planner stub, Executor và engine thật với connector giả.
Các test PostgreSQL và script golden cần 2 DB seed và cấu hình reader hợp lệ; kết quả offline
không thay thế kiểm chứng DB thật. SQL Guard EXPLAIN production, quality checks nâng cao và
coverage không nằm trong thay đổi này.

Kết quả kiểm tra trên máy ngày 22/11/2026: `ruff check src/ tests/` pass;
`pytest tests/ -q -rs`: **377 passed, 4 skipped**. Các skip còn lại là 3 case cần
PostgreSQL và 1 module validator cần `pglast`. Docker Desktop Linux engine chưa chạy,
nên chưa xác minh DB thật trong lượt này. DuckDB trong venv đã được cài và chạy thật.
