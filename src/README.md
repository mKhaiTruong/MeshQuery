# Backend

FastAPI. Một luồng duy nhất: ticket.

```text
câu hỏi → guard → Planner (AI) → Gate 1 → chạy SQL mẫu → dựng báo cáo → Gate 2 → Manager
```

| | |
|---|---|
| [agents/](agents/README.md) | Từ câu hỏi ra kế hoạch |
| [services/](services/README.md) | Từ kế hoạch ra báo cáo, cộng phần vận hành |
| `api/routes.py` | Mọi endpoint `/api/v1/*` và phân quyền |
| `models/schemas.py` | Schema Pydantic; output của AI cũng phải qua đây, sai là báo lỗi |
| `config.py` | Biến môi trường |
| `flags.py` | Công tắc tính năng, đọc từ `catalog/flags.yaml` |
| `pipeline_map.py` | Sinh sơ đồ [docs/PIPELINE.md](../docs/PIPELINE.md) |

```bash
uvicorn src.main:app --port 8000    # http://localhost:8000/docs
```

Cần `.env` và 2 database: [docs/SETUP.md](../docs/SETUP.md).

Luật khi sửa: mỗi file tối đa 800 dòng · cờ đọc qua `src.flags.flag()`, không `getenv` · lời gọi AI mới phải có node trong `catalog/pipeline.yaml`. Test chặn cả 3.
