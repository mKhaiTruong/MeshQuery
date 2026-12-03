# Issue #76 — seed tháng 8–11/2026 và vùng dữ liệu

## Phạm vi và nguồn dữ liệu

Đây là **dữ liệu tổng hợp có đáp án biết trước**, mở rộng bộ demo
`deterministic_synthetic_uc03` trong catalog. Không lấy từ tài khoản quảng cáo,
khách hàng hoặc đơn hàng thật. Ngày tương lai trong fixture là một phần của
kịch bản kiểm thử, không phải bằng chứng đã thu thập dữ liệu thực tế.

Hai file mới chỉ thêm dòng có ID tiền tố `c76_`:

- [Marketing](../db/marketing/init/03_seed_aug_nov.sql): thêm 11 dòng chi phí
  tháng 8, 9 và 11 vào các campaign đã có.
- [Sales](../db/sales/init/03_seed_aug_nov.sql): thêm 16 đơn, 13 refund và
  19 dòng attribution. Mỗi đơn có tổng trọng số bằng 1; đơn chạm hai campaign
  được chia đều 0.5/0.5.

Schema, dữ liệu gốc tháng 10, catalog, SQL template nghiệp vụ, Planner,
API và frontend giữ nguyên. Dòng Marketing `sept_only` tháng 9 đã có được giữ lại.

Các trường hợp chủ đích:

- TikTok chưa xuất hiện tháng 8: trend hiện `null`, không tự điền số 0.
- `fb_prospect` không có đơn hoàn tất ở Sales; tháng 11 có spend = 0 nhưng
  attributed revenue = 100 triệu: ROAS campaign là `null`, không vào median/cờ.
- `email_organic` chỉ có doanh thu Sales: có trong nguồn và metric Sales,
  bị loại khỏi phép đối soát ROAS lấy Marketing làm nền.
- Đơn hủy không được tính; đơn có hai refund phải cộng refund trước attribution.
- Refund August ngày 10/9 nằm ngoài 30 ngày nên không trừ.
- Refund TikTok ngày 6/12 còn trong cửa sổ 30 ngày nhưng sau snapshot
  `as_of_date=2026-12-05`: chưa trừ. Case riêng dùng `2026-12-07` phải giảm
  doanh thu TikTok tháng 11 từ 750 xuống 725 triệu.

**Tháng có dữ liệu không đồng nghĩa đã chốt toàn bộ refund.** Với snapshot
05/12, một số đơn tháng 11 chưa đủ 30 ngày. Bộ seed không thay đổi quy tắc
cohort maturity hay giá trị `as_of_date` mặc định của hệ thống.

## Nạp trên local

Chạy tại thư mục gốc repo; dùng Python trong `.venv`. Không cần gọi LLM/API key.
Docker Compose sử dụng cấu hình DB local trong `.env.db` có sẵn, không sửa file này.

```powershell
docker compose --env-file .env.db up -d marketing_db sales_db
.\.venv\Scripts\python.exe scripts/seed_demo_months.py
```

- DB mới: entrypoint Postgres tự chạy `00_schema.sql`, `01_seed.sql`,
  `02_readonly_user.sh`, rồi `03_seed_aug_nov.sql`.
- Volume đã tồn tại: entrypoint không chạy lại init; dùng script trên để nạp
  **chỉ file 03**. Script dùng loader của từng DB; truy vấn kiểm chứng dùng reader.
- Có thể chạy riêng `--domain marketing` hoặc `--domain sales`.
- Mỗi file chạy trong một transaction và dùng `ON CONFLICT ... DO NOTHING`:
  chạy lại không nhân dòng và không ghi đè dữ liệu đã có. Nếu một DB lỗi, sửa
  lỗi rồi chạy lại; không có transaction xuyên hai DB.
- Không chạy lại file 01, không cần xóa volume, không xóa ticket hoặc dữ liệu cũ.
  Nếu ID `c76_` đã có nhưng giá trị bị sửa, golden sẽ báo FAIL; loader không tự
  ghi đè để che sai lệch đó.

## Đáp án tổng hợp độc lập

Đơn vị bảng: **triệu VND**, tại snapshot 05/12/2026. Golden JSON dùng VND nguyên.

| Tháng | Spend Marketing | Revenue Marketing | Revenue toàn nguồn Sales | Revenue sau Marketing LEFT JOIN Sales |
|---|---:|---:|---:|---:|
| 08/2026 | 550 | 2.150 | 1.600 | 1.500 |
| 09/2026 | 875 | 3.775 | 2.670 | 2.550 |
| 10/2026 | 1.000 | 5.000 | 3.260 | 3.110 |
| 11/2026 | 1.050 | 5.525 | 3.280 | 3.100 |

Ví dụ tính tay August:

- FB riêng: `650 - 50 discount - 50 refund = 550` triệu.
- Đơn chung: `400 - (40 + 60 refund) = 300` triệu; mỗi campaign nhận 150.
- Google riêng: `700 - 50 discount = 650` triệu.
- FB nhận `550 + 150 = 700`; Google nhận `650 + 150 = 800` triệu.
- Organic 100 triệu ở Sales được giữ trong source, không thêm vào ROAS.

Tổng ROAS của bốn kỳ (Σ revenue / Σ spend, làm tròn half-up 2 chữ số
theo code hiện tại): Reported = `3.91, 4.31, 5.00, 5.26`;
Reconciled = `2.73, 2.91, 3.11, 2.95`.
Đây là tỷ lệ tổng, không phải trung bình ROAS campaign.

## Kiểm chứng

Giữ nguyên runner và ba golden case tháng 10. Bộ bổ sung có 6 case: August,
September, November, November với snapshot 07/12, November bỏ Facebook,
và July không có dữ liệu. Đáp án được khai báo độc lập trong
[uc03_seed_aug_nov_cases.yaml](../golden/uc03_seed_aug_nov_cases.yaml), không lấy
output thực tế làm expected.

```powershell
.\.venv\Scripts\python.exe scripts/run_golden_sql.py
.\.venv\Scripts\python.exe scripts/run_golden_sql.py --cases golden/uc03_seed_aug_nov_cases.yaml
.\.venv\Scripts\python.exe scripts/report_data_coverage.py

$env:P168_SEED_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest tests/test_seed_months_postgres.py tests/test_data_coverage.py -q
Remove-Item Env:P168_SEED_INTEGRATION
```

Integration test chạy SQL thực qua ConnectorRegistry/Executor, dựng QueryPlan
đã validate, rồi qua ReportBuilderAdapter và ReconciliationEngine; không dùng
LLM hay mock kết quả DB. Nó kiểm tra cả 5 metric trên 4 kỳ, giữ `null` đúng
nghĩa, Number Check của trend và median/zero spend của UC03 tháng 11.

Để chạy toàn bộ suite cùng các ca PostgreSQL mới, đặt biến trên rồi chạy
`python -m pytest tests -q`. Nếu không đặt biến, 9 ca DB này được skip rõ lý do.
Kết quả đã chạy: [bằng chứng local](../eval/evidences/issue76_seed_coverage/README.md).

## Coverage bàn giao cho A/D

[Marketing SQL](../golden/sql/marketing_data_coverage.sql) dùng `spend_date`.
[Sales SQL](../golden/sql/sales_data_coverage.sql) dùng `order_date` của đơn
`completed` có attribution; không dùng `refunded_at`. Đếm DISTINCT `order_id`
để đơn chia hai campaign vẫn chỉ là một đơn. SQL chỉ đọc, chạy qua reader có
timeout/row limit như các query khác.

`scripts/report_data_coverage.py` trả JSON cho từng domain:

- `date_basis`, `row_scope`: cột ngày và tập dòng được đo.
- `first_date`, `last_date`: ngày sự kiện đầu/cuối; nguồn trống trả `null`.
- `nonempty_months`: các tháng thực sự có dòng thuộc tập trên.
- `missing_months_between_bounds`: tháng trống giữa hai đầu, tránh chỉ nhìn min/max.
- `months`: ngày đầu/cuối, số dòng nguồn và campaign theo từng tháng.

Sau seed, hai nguồn có đủ `2026-08` đến `2026-11`. Số dòng mỗi tháng:
Marketing = `3, 5, 4, 4`; Sales completed có attribution = `4, 5, 6, 5`.
Ngày Marketing: 05/08–08/11; Sales thuộc phạm vi trên: 04/08–09/11.

Đây là **coverage quan sát từ dữ liệu**, không phải metadata xác nhận nạp đủ.
Không có dòng có thể do chưa nạp hoặc thực sự không phát sinh. A/D có thể dùng
để cảnh báo "kỳ có thể trống"; muốn kết luận "kỳ chưa nạp" cần metadata nạp
dữ liệu riêng. Không suy diễn rằng mọi ngày hoặc campaign trong khoảng đều có số.

## Review và production

- C bàn giao seed, golden và báo cáo coverage; nhờ A review cách nạp, B/domain
  owner review dữ liệu demo và snapshot/refund khi nghiệm thu.
- A tích hợp cảnh báo vào API/contract; D tích hợp giao diện theo issue #76.
  Branch này chưa làm hai phần đó.
- Hướng dẫn loader ở trên **chỉ áp dụng local Compose**. A nạp hai file SQL đã
  review bằng quyền loader của đúng DB production, theo quy trình triển khai
  của nhóm, rồi chạy lại golden/coverage trên production. Không dùng reader
  để nạp, không xóa volume hay chạy lại schema/seed gốc.
- Bằng chứng hiện lưu là local. Chưa nạp hoặc kiểm thử bộ seed mới trên production.
