# POC: câu đơn giản thì code tự lập plan, không gọi LLM

> Ngày: 2026-12-25 · Commit: `0e38f1c` · Idea: IDEAS.md › **Câu đơn giản: code tự lập plan, không gọi LLM** · Trạng thái: ❌ NO-GO (độ phủ), hướng kế tiếp ở mục 5

**Vì sao** (Khuê 2026-12-25): "chả lẽ ta phải thêm chay tháng 8, tháng 9, rồi tương lai cứ thêm chay như vậy à?". Câu như "doanh thu quy gán tháng 9/2026" đã được code đọc ra đủ chỉ số + kỳ trước khi gọi LLM, mà vẫn tốn 1–3 lượt gọi và 4–7 giây.

**Câu "đơn giản"**: 1 dòng, đọc ra đúng 1 chỉ số + đúng 1 kỳ (tháng / tuần) đủ năm, và **mọi từ còn lại đều nằm trong danh sách từ đệm đóng**. Sót 1 từ lạ, 1 con số, 1 ký hiệu → code nhường LLM như cũ. Plan của code vẫn đi qua `_validate_analysis` + plan builder + Gate 1 như plan của LLM.

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Với luật "sót 1 từ lạ là nhường", code lập plan đúng 100% số câu nó nhận, và nhận được phần lớn câu 1 chỉ số + 1 kỳ. |
| Baseline | LLM cho mọi câu qua guard: AR12 105/107, HO1 105/106 (@de0e49a, 2 lượt); $0.00098–0.00139 / câu-lượt; p50 4.4–5.8 giây. |
| Các nhánh (chốt trước) | **A** chỉ số + kỳ · **B** = A + mệnh đề kênh rõ ràng ("chỉ Facebook", "không tính Google"), đọc bằng `read_channel_scope` có sẵn. |
| Metric chính | Độ phủ = số câu code tự lập plan / số câu nhãn `ready` + `query_metric`. |
| Guardrail | **0 plan sai** trên mọi bộ (gồm câu đáng lẽ phải hỏi lại / từ chối mà code lại trả plan) và **0 bẫy bị nuốt**. |
| Ngưỡng GO | Guardrail đạt, **và** độ phủ held-out ≥ 50%, **và** lưới ≥ 90% (mọi chỉ số, mọi tháng có dữ liệu). Chọn B thay A khi B cũng đạt guardrail. |
| NO-GO / dừng sớm | Muốn đạt guardrail phải siết tới mức độ phủ held-out < 20%. |
| Dữ liệu | Dev: AR12 (107), từ đệm chỉ chọn trên bộ này. Held-out: HO1 (106), ladder (160), biến thể (1246, tách phần sinh từ HO1), VTDD (90). **Lưới**: chỉ số × 4 tháng × cách gõ, nhãn có sẵn vì sinh bằng code. **Bẫy**: câu đơn giản + 1 ý phụ (loại kênh, ngưỡng, so sánh, theo tuần, trung bình, …), có dấu và không dấu; ý phụ phải hiện trong plan hoặc code phải nhường. |
| Ngân sách | $0 (không gọi mạng, script tự chặn DNS) · ~1 giờ. |

## 2. Cách chạy

```bash
.venv/Scripts/python.exe poc/2026-12-25-plan-without-llm/run.py --workers 10      # ~100 giây, ghi results.json
.venv/Scripts/python.exe poc/2026-12-25-plan-without-llm/probe_template.py        # mục 5, ~2 phút
```

Mỗi câu đi đúng luồng `POST /tickets`; chỗ của LLM thay bằng `code_plan.py`. Mạng bị chặn trong script. Không đụng `src/`.

2 vòng, vòng 2 là vòng sửa duy nhất và chỉ nhìn AR12 (dev):
- **Đổi luật:** nhận kênh đứng trần ("… Facebook tháng 9" = chỉ Facebook, như nhãn AR12 N02 / N03), thêm từ đệm "tính"; kèm 14 ý phụ khó hơn về kênh vào bộ bẫy.
- **Sửa nhãn bẫy** (không đổi ngưỡng): vòng 1 báo 16 bẫy "bị nuốt", đều là "cộng 5 triệu" / "trừ đi 20 triệu". Kiểm lại thì plan có đúng `adjustment` (app tách số tiền rồi gắn lại, `manager_amount.py`), nhãn "phải nhường" là sai. Vòng 2 đòi đúng phép tính + đúng số tiền.

## 3. Kết quả

| | Ngưỡng | Vòng 1 | Vòng 2 | |
|---|---|---|---|---|
| Plan sai, 5 bộ eval (1709 câu) | 0 | 0 | **0** (code trả 46 plan) | ✅ |
| Bẫy bị nuốt | 0 | 0 (sau khi sửa nhãn) / 1620 | **0** / 1908 (code trả 139 plan, đều đúng) | ✅ |
| **Độ phủ held-out** (HO1 + ladder, câu gốc) | ≥ 50% | 1/13 | **1/13 = 8%** | ❌ |
| Lưới chỉ số × tháng × cách gõ | ≥ 90% | 476/560 | **476/560 = 85%** | ❌ |

Độ phủ theo bộ, vòng 2: AR12 (dev) 5/9 · HO1 0/4 · ladder 1/9 · VTDD 6/10 (cả 6 sinh từ AR12) · biến thể 34/86 (cả 34 sinh từ AR12; phần từ HO1 0/24).

- **Lưới trượt vì đúng 2 cách gõ tắt** mà bước chuẩn hoá chưa biết: `cpqc` (56 câu) và `dt đối soát` có dấu (28 câu). Các cách gõ còn lại đúng 100% ở cả 4 tháng.
- 5 câu AR12 code lo được: LLM đang tốn trung bình 6.0 giây và $0.0017 / câu-lượt (@de0e49a), và cũng đúng cả 5. Lợi ích là tốc độ + tiền, không phải chất lượng.
- Ticket trên máy dev (chỉ đếm, không lưu câu): 17 ticket, 13 tới LLM, code lo được 6. Mẫu nhỏ và có nhiều câu thử lặp lại nên không dùng để quyết định.

Vì sao độ phủ rớt: câu held-out là lời người thật, có từ ngoài danh sách đệm hoặc gọi chỉ số bằng tên khác. Muốn phủ thêm thì phải thêm từ mãi, tức là **thêm chay từng từ thay vì từng tháng**, đúng thứ Khuê không muốn.

Chi phí thực: $0.

## 4. Quyết định

❌ **NO-GO**: an toàn tuyệt đối trên mọi bộ đo, nhưng độ phủ held-out 8% dưới cả ngưỡng dừng (20%). Không tích hợp `code_plan.py`.

Bài học: luật "sót 1 từ lạ là nhường" cho precision 100% nhưng chỉ nhận câu mẫu. Hiểu lời người gõ vẫn là việc của LLM; thứ code làm chắc được là **đọc kỳ**.

## 5. Hướng kế tiếp: nhớ khung câu, code thay kỳ

LLM hiểu "doanh thu quy gán `<tháng>`" **1 lần**; lần sau cùng khung mà khác tháng thì dùng lại cách hiểu đó, code điền kỳ, rồi vẫn qua `_validate_analysis` + Gate 1. Dùng được với mọi cách gõ và mọi loại câu có 1 kỳ, không cần danh sách từ.

Dò nhanh $0 (`probe_template.py`), **chưa phải bằng chứng để GO**:

| Bộ | Câu `ready` có đúng 1 kỳ rõ ràng | Kỳ code đọc = kỳ trong nhãn |
|---|---|---|
| AR12 | 33/39 | 33/33 |
| HO1 | 6/6 | 6/6 |
| ladder | 12/13 | 12/12 |
| VTDD | 36/42 | 36/36 |
| biến thể | 254/292 | 254/254 |

- Tín hiệu tốt: điều kiện để dùng lại (code đọc đúng kỳ) đạt 341/341, ở 341/392 = 87% câu `ready`.
- **Chưa biết:** không khung nào trong các bộ eval xuất hiện ở 2 tháng khác nhau, nên chưa đo được "đổi tháng thì LLM có hiểu y như cũ không". Phải đo bằng bộ câu đổi tháng + LLM thật (vài cent, hỏi Khuê trước).
- Lợi ích chỉ có khi câu lặp lại khung; câu mới lần đầu vẫn tốn 1 lượt LLM.

Issue: #4
