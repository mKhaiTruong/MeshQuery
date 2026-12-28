# Từ kế hoạch ra báo cáo

| Việc | File |
|---|---|
| **Vòng đời ticket**, 2 cổng duyệt | `ticket_service` (cửa vào), `ticket_adapters` `ticket_records` `ticket_repository` |
| Hỏi lại câu cũ, bấm gửi 2 lần | `ticket_reuse` `idempotency` |
| **Chạy SQL**, chỉ đọc | `executor` `db_connectors` |
| **Đối soát** Marketing × Sales | `reconciliation` |
| **Viết báo cáo** bằng code | `report_builder` `report_generator`, mỗi loại câu 1 file: `metric_` `rank_` `filter_` `trend_` `comparison_report` |
| Chặn số không khớp dữ liệu | `report_grounding*` `report_artifact_validation` |
| Biểu đồ | `chart_rules` `chart_selection` |
| Nhận định AI | `business_insights` `claim_validation` `insight_numbers` |
| **Gọi AI** | `llm` `llm_transport` `llm_cache` (ghi / phát lại) `llm_cost` ($ mỗi ngày) `decisions` |
| **Vận hành** | `pipeline_monitor` `alerts` `metrics_export` `tracing` |
| Đăng nhập | `auth` |
