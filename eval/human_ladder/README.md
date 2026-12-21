# Thang người thật (human ladder)

40 ý hỏi × 4 bậc gõ = 160 câu (`questions_v1.yaml`). Bậc theo cách Khuê tự quan sát mình gõ:
**lịch sự → bỏ chữ thừa, chen tiếng Anh → siêu tắt → gõ vội** (sai chính tả, lỗi Unikey như `keng6` / `nhaats`, `t10.2026`).

Khác `eval/variants/`: bench đó sinh biến thể **bằng code** từ câu AR12 / HO1, và cố ý không có typo hay
chèn tiếng Anh. Ở đây là **ý hỏi mới** (phần lớn app chưa hỗ trợ) + đúng mấy kiểu nhiễu đó.

`source`: `khue` = viết tay, `claude_mimic` = Claude bắt chước theo mẫu của Khuê. So kết quả 2 nhóm để biết
bản bắt chước có giống người thật không (nếu app làm tốt hẳn trên `claude_mimic` → bản bắt chước quá "sạch").

Dùng cho 2 việc:
1. Câu template làm được → **held-out mới** (H7 trong `GO_LIVE.md`).
2. Câu template không làm được → bộ đo **RAG-SQL** (baseline một lượt, rồi ReAct): SQL chuẩn + kết quả chuẩn,
   metric = execution accuracy.

Chưa gắn nhãn kỳ vọng: bước sau, Khuê duyệt.
