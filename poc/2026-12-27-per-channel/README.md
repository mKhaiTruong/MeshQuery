# "Chi phí theo từng kênh" → 1 số mỗi kênh: ✅ GO (2026-12-27, $0.067)

**Vấn đề:** ladder Q01 "từng kênh" bị từ chối, vì kế hoạch chỉ có 2 kiểu: từng chiến dịch, hoặc 1 số tổng.
**Cách làm:** code đọc chữ "từng kênh / mỗi kênh / theo kênh / by channel" (`src/agents/channel_split.py`) → `scope = "channel"` → cộng
các dòng campaign đã duyệt theo kênh (`metric_evidence._roll_up`). Không thêm SQL. LLM không biết có lựa chọn này (schema trong prompt
giữ nguyên từng chữ), nên bản ghi cũ phát lại được hết.

Ngưỡng chốt trước khi code, nhãn 20 câu viết trước lượt live đầu tiên:

| Đo | Trước | Ngưỡng | Sau |
|---|---|---|---|
| Bộ mới `eval/channels` (20 câu, AI thật, 2 lượt) | không làm được | ≥ 90% | **20/20** |
| Trong đó 8 bẫy (%, CPA, cuối tuần, doanh thu đối soát, 1 kênh…) | | 0 lọt | **0 lọt** |
| Ladder Q01 (4 cách viết) | 0/4 | | **3/4** |
| Ladder echo | 152/160 | không giảm | **155/160** |
| AR12 / HO1 / tuần (phát lại) | 107 / 105 + K76 lúc được lúc không / 15 | 0 🟢 rớt | y hệt, 0 miss |
| Số trên màn hình so với SQL viết riêng | | khớp | khớp 3 câu, từng kênh + số chung |

Lượt live đầu: 16/20. C07 (khoảng 3 tháng) ra xu hướng theo chiến dịch → sửa ở `_only_names_a_range`. T01 T02 T04 bị hỏi lại vòng vòng
thay vì từ chối → luật `channel_split` chạy trước LLM (4s → 0,1s, $0). Sửa code, không sửa nhãn. Vì đã sửa theo bộ này nên 20/20 là điểm
trên dev set, không phải câu chưa từng thấy.

**Còn lại:**
- Q01 `voi` ("… từng keng6 10/2026"): app hỏi "tháng 10 hay tuần 10?" theo luật Khuê 2026-12-25; nhãn ladder thì muốn trả lời ngay. Chờ Khuê.
- So sánh 2 kỳ / xu hướng / xếp hạng mà nói "từng kênh" vẫn ra từng chiến dịch, không báo gì (có từ trước, ghi ở `IDEAS.md`).
- Báo cáo từng kênh không có nhận định AI (nhận định trỏ vào chiến dịch).

Chạy lại ($0): `python eval/ar12/act_eval.py run --dataset eval/channels/channels_v1.yaml --mode live --llm-cache replay --repeats 2 --output <json>`
