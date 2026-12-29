# Giao diện

Next.js. Hai vai, hai màn.

| `/manager`: hỏi và nhận báo cáo | `/analyst`: duyệt kế hoạch và báo cáo |
|---|---|
| ![Manager](../docs/images/manager.webp) | ![Analyst](../docs/images/analyst.webp) |

`/try`: trang thử công khai, 2 shop mẫu tính sẵn (`lib/sample-shops.json`), không đăng nhập, không cần backend.

## Chạy

```bash
npm ci
npm run dev    # http://localhost:3000/app
```

Mặc định là dữ liệu giả trong trình duyệt. Nối backend thật: tạo `web/.env.local`

```text
NEXT_PUBLIC_USE_MOCK=0
BACKEND_URL=http://127.0.0.1:8000
```

## Ở đâu

| | |
|---|---|
| `components/orbit/` | Màn Manager |
| `components/desk/` | Màn Analyst |
| `components/shop/` | Trang tiền rò: mục Shop trong `/manager` và `/try` |
| `components/landing/` `components/auth/` | Trang giới thiệu, đăng nhập |
| `app/api/` | Proxy sang FastAPI |
| `hooks/` | Đọc và gửi ticket |
| `lib/ask-back.ts` | Câu hỏi lại và lời từ chối, tiếng Anh |
| `lib/mock/` | Backend giả |
| `lib/contract.ts` | Tự sinh, đừng sửa: sửa [types.ts](../docs/frontend/contract/types.ts) |

Chữ của app là tiếng Anh, báo cáo là tiếng Việt; `/try` dành cho chủ shop nên toàn tiếng Việt.

## Kiểm

```bash
npm run typecheck
npm run test:charts
```
