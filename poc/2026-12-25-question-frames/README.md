# POC: nhớ khung câu, code thay kỳ

> Ngày: 2026-12-25 · Commit: `7beb82a` · Idea: IDEAS.md › **Nhớ khung câu, code thay kỳ** · Issue #4 · Trạng thái: ✅ GO, đã vào app, cờ `question_frames` (Khuê duyệt bật mặc định 2026-12-25)

**Vì sao cần đo:** muốn dùng lại cách hiểu của LLM cho tháng khác thì LLM phải hiểu cùng một khung câu **y như nhau ở mọi tháng**. Không bộ eval nào có 1 khung ở 2 tháng, nên chưa ai biết. Thứ có thể làm lệch: few-shot lấy theo câu (đổi tháng là đổi ví dụ), và LLM tự dao động.

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Đổi tháng trong cùng 1 khung thì LLM ra cùng một plan, chỉ khác kỳ. |
| Baseline | Hiện tại: mỗi tháng gọi LLM lại từ đầu ($0.00098–0.00139 / câu-lượt, p50 4.4–5.8 giây @de0e49a). |
| Metric chính | Số khung `ready` **lệch**: có ít nhất 1 tháng ra plan mà 4 tháng không giống hệt nhau sau khi bỏ kỳ (tính cả tháng này ra plan, tháng kia hỏi lại). |
| Guardrail | Dùng lại câu trả lời của tháng A cho tháng B (đủ 12 cặp / khung, chạy qua đúng guard + `_validate_analysis` + plan builder): **0 cặp** mà LLM hỏi thẳng tháng B thì đúng, còn dùng lại thì sai. |
| Ngưỡng GO | 0 khung `ready` lệch **và** guardrail = 0. |
| NO-GO | Có 2 tháng ra 2 plan khác nhau trong cùng 1 khung. Lệch kiểu "ra plan / hỏi lại" → ITERATE, ghi rõ nguyên nhân. |
| Dữ liệu | 10 khung × 4 tháng (08–11/2026) = 40 câu. 8 khung `ready` đủ loại (1 số, theo campaign, xếp hạng, lọc ngưỡng, ROAS gap; có / không kênh; gõ tắt, sai chính tả), 1 hỏi lại, 1 từ chối. 9 khung lấy nguyên từ AR12 / HO1 / ladder nên có đáp án; khung thứ 10 là câu của Khuê trong issue. |
| Ngân sách | **$0.10**, 40 câu, 1 lượt / câu (Khuê duyệt 2026-12-25). Script tự dừng trước khi vượt. |

## 2. Cách chạy

```bash
.venv/Scripts/python.exe poc/2026-12-25-question-frames/run.py --llm-cache readwrite --max-usd 0.10   # tốn tiền, đã ghi lại
.venv/Scripts/python.exe poc/2026-12-25-question-frames/run.py --llm-cache replay                      # chạy lại $0
```

Cấu hình: profile `baseline` (cascade gpt-4o-mini → gpt-4.1-mini, few-shot bật), qua đúng `POST /tickets`.

## 3. Kết quả

| | Ngưỡng | Đo được | |
|---|---|---|---|
| Khung `ready` lệch giữa 4 tháng | 0 | **0 / 7** | ✅ |
| Cặp dùng lại làm hỏng câu LLM trả đúng | 0 | **0 / 84** (cả 84 đúng plan) | ✅ |
| Chi phí | $0.10 | **$0.064** / 40 câu, trung bình 4.8 giây / câu | ✅ |

- **7 khung chứ không phải 8 như dự kiến:** Q25 ("doanh thu thuần ghi công tuyến tính theo camp…") có đáp án `ready` nhưng app hỏi lại ở cả 4 tháng, nên không tính là khung `ready`.
- **Câu từ chối thì có lệch:** Q16 (giá trị trung bình mỗi đơn) bị từ chối ở tháng 9, bị hỏi lại ở 3 tháng kia → app **chỉ nhớ câu `ready`**.
- Lời LLM không giống hệt nhau (K02 thiếu domain ở 3 tháng, K36 tháng 8 hỏi lại rồi code lật thành `ready`), nhưng plan sau khi code kiểm thì y hệt.
- Khung "issue" không có đáp án sẵn: đã đọc tay, đúng (`attributed_revenue`, tổng, không lọc kênh).

**Giới hạn:** 1 lượt / câu, 7 khung, chỉ đo **tháng**. Tuần chưa đo nên bản đầu không nhớ câu theo tuần.

## 4. Kiểm sau khi vào app ($0)

| Kiểm | Kết quả |
|---|---|
| `check_memory.py`: mọi câu `ready` của 5 bộ eval, nhớ ở tháng gốc rồi hỏi 3 tháng kia | 258 câu × 3 = **774 lần hỏi lại, 0 sai, 0 lời gọi LLM**. 123 câu không đúng 1 tháng → đi đường LLM; 12 câu app hỏi lại / đề xuất ngay từ tháng gốc |
| `check_app.py`: API thật + Postgres tạm, chỉ phát lại | Đạt: 1 tháng đã ghi → 3 tháng kia ra plan, 0.3–0.6 giây; sống qua restart; tháng 5 (không dữ liệu) hỏi lại; Analyst từ chối → quên |

Thử bằng chuột thật trên `/manager` + `/analyst` (2026-12-25, chỉ phát lại): hỏi tháng 11 (đã ghi) → tháng 10 sang Analyst sau 0.1 giây, duyệt, chạy, báo cáo ghi 2.98 = đúng số tính lại từ bảng gốc; tháng 5 hỏi lại; Analyst từ chối → tháng 8 phải hỏi LLM lại.

`check_memory.py` dùng đáp án làm lời LLM, nên nó kiểm phần **code thay kỳ**, không kiểm LLM. Phần LLM là mục 3.

```bash
.venv/Scripts/python.exe poc/2026-12-25-question-frames/check_memory.py --workers 8   # ~15 giây
.venv/Scripts/python.exe poc/2026-12-25-question-frames/check_app.py --pytest         # ~20 giây, tự dựng + xoá Postgres tạm
```

## 5. Quyết định

✅ **GO.** Code: `src/agents/question_frames.py`. Khác bản thiết kế trong issue 2 chỗ:
- **Thêm: Analyst sửa / từ chối plan → quên khung.** Không có nó thì một lần LLM hiểu sai sẽ lặp lại ở mọi tháng.
- **Bớt: chưa nhớ câu theo tuần** (chưa đo).
