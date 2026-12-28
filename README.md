# MeshQuery

**Hỏi số liệu bằng tiếng Việt, nhận báo cáo đã đối soát giữa Marketing và Sales.**

![Manager hỏi, app trả lời kèm biểu đồ](docs/images/manager.webp)

Manager hỏi → AI đọc câu hỏi thành kế hoạch → **Analyst duyệt kế hoạch** → app chạy SQL → **Analyst duyệt báo cáo** → Manager nhận số.

AI chỉ đọc câu hỏi. SQL là mẫu có sẵn, chạy bằng tài khoản chỉ đọc.

## Chạy thử

Cần Node.js 22 trở lên. Bản này dùng dữ liệu giả trong trình duyệt: không cần backend, không cần API key.

```bash
git clone https://github.com/mKhaiTruong/MeshQuery.git
cd MeshQuery/web
npm ci
npm run dev
```

Mở http://localhost:3000/app ở 2 tab, mỗi tab 1 vai:

| Vai | Mã | Mật khẩu |
|---|---|---|
| Manager | `1111` | `demo123` |
| Analyst | `2222` | `demo123` |

1. **Manager** hỏi: *Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?*
2. **Analyst** mở thẻ câu hỏi, chấm ✓ từng thẻ kế hoạch → **Approve & run** → giữ hoặc bỏ từng nhận định của AI → **Send to the Manager**.
3. **Manager** thấy báo cáo ngay dưới câu hỏi.

Chạy với AI và PostgreSQL thật: [docs/SETUP.md](docs/SETUP.md).

## Xem thêm

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Các phần nối với nhau ra sao |
| [src/](src/README.md) | Backend: hiểu câu hỏi, 2 cổng duyệt, tính số |
| [web/](web/README.md) | Giao diện Manager và Analyst |
| [catalog/](catalog/README.md) | Luật, từ vựng, công tắc, mẫu SQL được phép chạy |
| [prompts/](prompts/README.md) | Prompt của từng bước AI |
| [db/](db/README.md) | Schema và dữ liệu mẫu |
| [eval/](eval/README.md) | App đúng bao nhiêu, đo thế nào |
| [poc/](poc/README.md) | Ý tưởng đã thử: cái nào được, cái nào bỏ |
| [tests/](tests/README.md) · [scripts/](scripts/README.md) · [docs/](docs/README.md) | Test, công cụ, tài liệu |

[MIT](LICENSE)
