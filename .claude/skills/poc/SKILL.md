---
name: poc
description: Đo đạc POC (proof of concept) cho một ý tưởng trước khi tích hợp — quyết định có cần POC không, viết thẻ POC (giả thuyết, baseline, metric, ngưỡng, ngân sách), chạy rẻ nhất có thể, báo bảng so sánh và kết luận GO / NO-GO / ITERATE. Use when the user types /poc, says "làm POC", "đo thử", "có cần POC không", or before building an idea from IDEAS.md whose mechanism is unproven (new model, embedding, classifier, new provider, new pipeline stage).
---

# poc — đo trước, xây sau

Mục tiêu: mọi ý tưởng chưa chắc chạy đều có **một bản ghi để đối chiếu** (giả thuyết → số liệu → quyết định), và không ai tốn công tích hợp thứ chưa chứng minh được. Trả lời tiếng Việt, ngắn, emoji.

## Bước 0 — Có cần POC không? (luôn làm trước, nói rõ kết luận)

Đánh giá theo khối lượng đã có, rồi **đề xuất thẳng**:

| Tình huống | Kết luận |
|---|---|
| Thay đổi đã có test end-to-end (LLM giả) + echo eval không rớt | ❌ **Không cần POC** → smoke live là đủ |
| Cơ chế đã chứng minh ở chỗ khác trong repo (cùng pattern, chỉ thêm 1 luật / 1 alias) | ❌ **Không cần POC** |
| Xây thử rẻ hơn đo (< ~30 phút, dễ revert, có cờ tắt) | ❌ **Không cần POC** → làm sau cờ + đo trực tiếp |
| Cơ chế mới chưa từng chạy ở đây (embedding, classifier, model / provider mới, tầng pipeline mới) | ✅ **Cần POC** |
| Có rủi ro chặn nhầm / sai tiền / sai số liệu khó thấy | ✅ **Cần POC** |
| Tốn tiền API đáng kể nếu sai hướng | ✅ **Cần POC** (trên tập nhỏ trước) |

Không cần POC → nói 1 dòng lý do + bước tiếp (vd "smoke live 5 câu, ~$0.01"), dừng skill.

## Bước 1 — Thẻ POC (viết TRƯỚC khi chạy, không sửa ngưỡng sau khi thấy số)

Tạo `poc/<YYYY-MM-DD>-<slug>/README.md` từ [template.md](template.md). Bắt buộc có:
- **Giả thuyết** 1 câu, đo được.
- **Baseline**: cách hiện tại + số hiện tại (lấy từ baseline chính thức trong CLAUDE.md / eval results).
- **Metric chính** + **guardrail** (vd: precision lớp "chặn" = 100%, 0 câu 🟢 rớt — theo luật màu của memory `p168-eval-act-as-expected`).
- **Ngưỡng GO** cụ thể (số), **điều kiện NO-GO** (dừng sớm).
- **Dữ liệu**: tập nào, bao nhiêu câu; tách dev / held-out nếu có chọn ngưỡng (chọn ngưỡng trên dev, báo số trên held-out).
- **Ngân sách**: $ tối đa + thời gian. Gọi API trả phí → hỏi Khuê trước (CLAUDE.md).

Đưa thẻ cho Khuê xem nhanh (3–5 dòng tóm tắt) rồi mới chạy.

## Bước 2 — Chạy, rẻ nhất trước

Thứ tự: dữ liệu có sẵn / replay ($0) → mock / echo ($0) → model local / embedding rẻ → API thật trên tập nhỏ → (chỉ khi cần) tập đầy đủ.
- Code POC để trong `poc/<slug>/` (script + `results.json`), **không** sửa `src/`. POC là bỏ đi được.
- Cố định seed / model / prompt; ghi commit SHA, model id, ngày, chi phí thực vào results.

## Bước 3 — Báo cáo (trong README của POC + trả lời chat)

1. Bảng **baseline vs POC** trên cùng tập (số tuyệt đối + %).
2. Theo loại bài: classifier / lọc → confusion matrix + precision / recall, **quét ngưỡng** (bảng 3–5 ngưỡng); planner → diff màu từng câu 🟢🟡🔴.
3. Chi phí ($ / câu, tổng) + độ trễ nếu liên quan.
4. **Ví dụ lỗi**: 3–5 câu sai tiêu biểu, đọc tận mắt.
5. **Quyết định**: ✅ GO (tích hợp sau cờ, ghi bước tiếp) / ❌ NO-GO (ghi bài học) / 🔁 ITERATE (đúng 1 thay đổi kế tiếp + giới hạn số vòng).

## Bước 4 — Lưu vết

- Cập nhật dòng idea trong `IDEAS.md` (skill `/ideas`): link `poc/<slug>/`, số chính, quyết định.
- GO → khi tích hợp, dùng chính thẻ POC làm baseline + metric cho experiment thật.
- Commit `poc/<slug>/` (trừ dữ liệu nhạy cảm / file lớn), push, chạy backup theo CLAUDE.md.

## Luật

- Không đổi ngưỡng / metric sau khi thấy kết quả; muốn đổi → ghi rõ "đổi ngưỡng vì …" và coi như POC mới.
- Thất bại vẫn giữ thư mục POC: đó là dữ liệu cho brainstorm sau.
- POC không bao giờ là lý do để bỏ qua smoke / full live khi tích hợp thật.
