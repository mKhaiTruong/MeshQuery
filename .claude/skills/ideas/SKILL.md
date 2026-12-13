---
name: ideas
description: Read and update the shared idea board IDEAS.md at the repo root — add ideas, mark them in progress, succeeded (✅), failed (❌) or dropped (strikethrough). Use when the user types /ideas, says "thêm idea", "ghi idea", "idea nào chưa làm", "brainstorm", or when an experiment from the board finishes.
---

# ideas — sổ ý tưởng chung

File: `IDEAS.md` ở gốc repo. Trả lời tiếng Việt, ngắn, emoji. Một idea = một dòng.

## Định dạng dòng

| Trạng thái | Dòng | Nằm ở mục |
|---|---|---|
| Chưa làm | `- [ ] \`tag\` **Tên**: mô tả 1 câu. _(YYYY-MM-DD)_` | 🧠 Chưa làm / đang làm |
| Đang làm | `- [ ] 🔄 \`tag\` **Tên**: … _(ngày bắt đầu)_` | 🧠 Chưa làm / đang làm |
| Thành công | `- [x] ✅ \`tag\` **Tên**: kết quả có số (baseline → mới). _(ngày xong)_` | ✅❌ Đã làm |
| Thất bại | `- [x] ❌ \`tag\` **Tên**: số liệu + vì sao fail, bài học. _(ngày)_` | ✅❌ Đã làm |
| Bỏ | `- ~~\`tag\` **Tên**: mô tả~~ 🚫 lý do bỏ. _(ngày)_` | 🚫 Đã bỏ |

Tag: `cost`, `quality`, `feature`, `devops`, `portfolio` (thêm tag mới nếu cần, ghi vào dòng **Tag** ở đầu file).

## Cách làm

- **Không gõ gì thêm / "idea nào chưa làm"** → đọc `IDEAS.md`, tóm tắt theo tag: đang làm gì, chưa làm gì; gợi ý 1–2 cái nên làm tiếp và vì sao.
- **Thêm idea** → thêm dòng `- [ ]` vào mục 🧠 (đúng tag, ngày hôm nay). Trùng idea có sẵn → cập nhật dòng cũ, không thêm dòng mới.
- **Bắt đầu làm** → thêm `🔄`. Trước khi code: ghi baseline + metric vào mô tả (workflow experiment).
- **Xong** → chuyển dòng sang mục ✅❌, đổi thành `[x] ✅` hoặc `[x] ❌`, luôn kèm số liệu so với baseline. Thất bại thì ghi bài học, không xoá.
- **Bỏ** → chuyển sang mục 🚫, gạch ngang, ghi lý do.
- Ý tưởng nảy ra giữa cuộc trò chuyện mà user đồng ý giữ → ghi luôn, đừng để user nhắc.
- Không xoá dòng nào; lịch sử thất bại cũng là dữ liệu cho brainstorm sau.
- Sau khi sửa `IDEAS.md`: commit riêng (`docs(ideas): …`) và push lên `origin` (repo cá nhân), không push lên remote `school`.
