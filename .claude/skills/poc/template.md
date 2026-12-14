# POC: <tên ngắn>

> Ngày: YYYY-MM-DD · Commit: `<sha>` · Idea: IDEAS.md › **<tên idea>** · Trạng thái: 🧪 đang đo / ✅ GO / ❌ NO-GO / 🔁 ITERATE

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | <1 câu đo được, vd "embedding similarity tách câu lạc đề với precision 100%, recall ≥ 60%"> |
| Baseline | <cách hiện tại + số, vd "LLM xử lý mọi câu: K14 FLAKY, $0.0013/câu"> |
| Metric chính | <vd recall lớp "lạc đề"> |
| Guardrail | <vd precision lớp "lạc đề" = 100% (0 câu hợp lệ bị chặn); 0 câu 🟢 rớt> |
| Ngưỡng GO | <số cụ thể> |
| NO-GO / dừng sớm | <vd "precision < 100% ở mọi ngưỡng có recall ≥ 30%"> |
| Dữ liệu | <tập, số câu, cách tách dev / held-out> |
| Ngân sách | <$ tối đa · thời gian> (API trả phí: Khuê duyệt ngày …) |

## 2. Cách chạy

```bash
# lệnh tái lập kết quả
```
Model / seed / tham số: …

## 3. Kết quả

| | Baseline | POC |
|---|---|---|
| Metric chính | | |
| Guardrail | | |
| $ / câu | | |

Quét ngưỡng (nếu có):

| Ngưỡng | Precision | Recall | Ghi chú |
|---|---|---|---|

Ví dụ lỗi (đọc tận mắt):
1. …

Chi phí thực: $…

## 4. Quyết định

<GO / NO-GO / ITERATE + lý do 1–2 câu + bước tiếp>
