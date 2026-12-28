# Catalog

Những gì đổi được mà không cần sửa code.

| File | Là gì | Sửa xong chạy |
|---|---|---|
| `flags.yaml` | Công tắc tính năng | `python -m src.flags` → [RUNBOOK.md](../RUNBOOK.md) |
| `pipeline.yaml` | Bản đồ các bước (chỉ mô tả, để vẽ sơ đồ) | `python -m src.pipeline_map` → [docs/PIPELINE.md](../docs/PIPELINE.md) |
| `template_manifest.yaml` | Mẫu SQL được phép chạy | [golden/](../golden/README.md) |
| `data_products.yaml` | Hai nguồn dữ liệu và quyền đọc: [Marketing](marketing_contract.md), [Sales](sales_contract.md) | |
| `aliases.yaml` | Viết tắt, văn nói → chữ chuẩn | |
| `guard_lexicon.yaml` | Từ khiến app từ chối hoặc hỏi lại | |
| `knowledge/` | Định nghĩa nghiệp vụ đưa cho AI đọc | |
| `alerts.yaml` | Khi nào báo động | |
| `eval_profiles.yaml` | Bộ công tắc cho từng kiểu đo | |
| `users.yaml` | Người dùng demo, bị cấm ở production | |

Sửa file nào cũng chạy `pytest` lại.
