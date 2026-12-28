# Tests

Không cần API key, không tốn tiền, không cần database.

```bash
ruff check src tests
pytest -q -n 8                                   # tất cả
pytest tests/test_agents/test_range_signs.py     # 1 file, để debug
```

| | |
|---|---|
| `test_agents/` | Đọc câu hỏi, lập và sửa kế hoạch |
| `test_services/` | Chạy SQL, tính số, viết báo cáo, vận hành |
| `test_api/` | Endpoint, 2 cổng duyệt, phân quyền |
| Các file ở ngoài | Luật chung của repo: kích thước file, công tắc, sơ đồ, link README |

`conftest.py` tắt sẵn phần cần mạng. Bài nào cần Postgres thì bị bỏ qua trên máy không có, còn CI chạy đủ và báo đỏ nếu có bài bị bỏ qua.

App trả lời đúng ý người hỏi hay không là việc của [eval/](../eval/README.md).
