# Eval

Mọi bộ đo của MeshQuery. Chạy `--mode echo` ($0, LLM giả trả đúng nhãn) trước; live chỉ để chốt số.

| Thư mục / file | Đo gì |
|---|---|
| `ar12/` | Runner chung `act_eval.py` (echo / live, `--profile`, `--llm-cache`) + bộ AR12 107 câu (dev set, bão hoà) + `smoke26.txt` |
| `ho1/` | HO1 106 câu (dev set thứ 2) |
| `variants/` | Biến thể giữ nghĩa (metamorphic testing), 1246 case, $0 |
| `codau_vs_khongdau/` | Cùng câu có dấu vs không dấu |
| `viettat_vs_daydu/` | Cùng câu viết tắt vs đầy đủ |
| `weeks/` | Hỏi theo tuần + khoảng nhiều tháng / tuần, 15 câu, như màn Manager gửi (`grain` luôn là tháng) |
| `channels/` | Hỏi "từng kênh" → 1 số mỗi kênh. `channels_v1`: 20 câu gồm 8 bẫy (%, CPA, cuối tuần, lọc 1 kênh…). `channels_v2`: 20 câu so sánh, xu hướng, "kênh nào … nhất", "kênh nào trên 300 triệu", gồm 6 bẫy |
| `spending/` | Kể chuyện tiêu tiền mà không nói "chi phí" ("đốt tiền nhất", "chi hơn 200 triệu"): 24 câu, nửa sau là khoản khác phải từ chối |
| `campaigns/` | "Campaign nào / lọc campaign" không được ra 1 số tổng: 19 câu, nửa sau là câu hỏi 1 số tổng thật |
| `numbers/` | Mọi con số trong báo cáo so với phép tính thứ hai viết riêng, trên seed + dữ liệu ngẫu nhiên; `--break-it` cài lỗi vào SQL để thử chính bộ soát. $0, ~1 phút |
| `backend_e2e.md` (`run_backend_e2e.py`) | 30 câu đi trọn API thật: tạo ticket → 2 cổng → báo cáo Manager đọc, so với đáp án tính riêng. $0, ~5 giây; pytest chạy cả 30 |
| `junk/` | Câu nhảm cho junk gate |
| `rag_sql_guard/` | Bộ bẫy SQL cho `rag_sql_guard` |
| `FLAKY_MAP.md` (`flaky_map.py`) | Câu nào lật kết quả giữa các lượt live |
| `stars.py` | Star ledger: chạy `update` sau mọi lần live |
| `fingerprint.py`, `profiles.py` | Fingerprint cấu hình trong mọi report + profile eval (`catalog/eval_profiles.yaml`) |
| `paired_compare.py` | So 2 nhánh từng cặp câu + flake rate |

Các bộ còn lại (`gs01/`, `gs03/`, `redteam_v2/`, `gr06_*`, `run_*.py`…) có từ thời P-168.
