# "Kênh nào tốn nhất?" + so sánh / xu hướng / lọc từng kênh: ✅ GO (2026-12-27, ~$0.05)

**Vấn đề:** sau `poc/2026-12-27-per-channel/`, chỉ câu hỏi 1 con số mới ra từng kênh. So sánh, xu hướng, "top 2 kênh" vẫn ra từng
chiến dịch mà không báo; "kênh nào tốn nhất" thì bị hỏi lại về chiến dịch hoặc bị từ chối.
**Cách làm:** code đọc chữ (`src/agents/channel_split.py`), LLM vẫn chỉ biết chiến dịch: nó đọc "chiến dịch nào tốn nhất", code đặt
`scope = "channel"` và cộng các dòng đã duyệt theo kênh. Không thêm SQL, schema trong prompt giữ nguyên. "Kênh nào … nhất" xếp **hết** các
kênh, để hai kênh bằng nhau đều hiện (tháng 10/2026: Facebook = Google = 400 triệu).

Ngưỡng và nhãn 20 câu (`eval/channels/channels_v2.yaml`) viết trước khi code:

| Đo | Trước | Ngưỡng | Sau |
|---|---|---|---|
| Bộ mới, AI thật, 2 lượt | 0/10 câu thử | ≥ 90% | lần đầu 18/20, sau khi sửa **20/20** |
| Bẫy (doanh thu đối soát, CPM, chiến dịch trong từng kênh…) | | 0 lọt | **0 lọt** |
| AR12 / HO1 / tuần / theo kênh v1 (phát lại) | 107 / 105 + K76 lúc được lúc không / 15 / 20 | 0 🟢 rớt | y hệt, 0 miss |
| Ladder echo | 155/160 | không giảm | **155/160** |
| Số trên màn hình so với SQL viết riêng | | khớp | khớp cả 4 câu (xếp hạng, so sánh, xu hướng, lọc) |

Lần đầu rớt P09 và P14: chữ "chi quảng cáo" bị LLM từ chối, **kể cả khi hỏi về chiến dịch** (lỗi có từ trước). Sửa bằng alias "chi quảng cáo"
→ "chi phí quảng cáo" trong `catalog/aliases.yaml`, không sửa nhãn. Vì đã sửa theo bộ này nên 20/20 là điểm trên dev set.
HO1 K09 gửi LLM chữ khác trước nên hỏi lại AI thật 2 lượt: vẫn đúng.

**Còn lại:**
- "Chiến dịch nào tốn nhất ở mỗi kênh": từ chối và nói rõ lý do, chưa làm.
- UC03 "kênh nào có chênh lệch ROAS…" vẫn ra từng chiến dịch.
- "Chi qcao" (viết tắt trong ladder) không đụng tới: bộ held-out, chờ Khuê.

Chạy lại ($0): `python eval/ar12/act_eval.py run --dataset eval/channels/channels_v2.yaml --mode live --llm-cache replay --repeats 2 --output <json>`
