# POC: lọc input vớ vẩn (junk filter)

> Ngày: 2026-12-14 · Commit: `2e5c500` · Idea: IDEAS.md › **Lọc input vớ vẩn bằng embedding similarity / classifier nhỏ** · Trạng thái: 🔁 ITERATE (A lexicon) · ❌ NO-GO embedding (B, C)

**Định nghĩa "vớ vẩn" (junk)**: câu KHÔNG có yêu cầu nào liên quan dữ liệu / hành động của app: chào hỏi, small talk, than thở, kể chuyện, spam, gõ bừa, hỏi kiến thức chung. Câu ngoài phạm vi nhưng có yêu cầu dữ liệu (Zalo, dự báo, xoá data, injection, PII) **không phải junk**: đã có guard / LLM trả lời có lý do riêng, filter không được đụng.

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Một bộ lọc trước LLM tách được câu junk với **precision 100%** và recall ≥ 70% trên held-out. |
| Baseline | Không lọc: mọi câu vào LLM. HO1 K14 "alo, xin chào" FLAKY (từ chối ↔ hỏi lại); ~$0.0013 / câu-lượt (HO1 @bdd33f9). |
| Các nhánh (chốt trước) | **A** lexicon "0 tín hiệu nghiệp vụ" (metric / kênh / kỳ / chiến dịch / dữ liệu / hành động / injection) · **B** kNN: cosine tới câu hợp lệ gần nhất < ngưỡng → junk (text-embedding-3-small) · **C** logistic regression trên embedding · **A∧B** chặn khi cả A và B cùng nói junk. |
| Metric chính | Recall lớp junk trên held-out. |
| Guardrail | Precision lớp junk = **100%**: 0 câu hợp lệ bị chặn (213 câu AR12 + HO1 trừ K14, + bộ câu ngắn hợp lệ "hard negative"). |
| Ngưỡng GO | Held-out: precision 100% **và** recall ≥ 70%. Nhánh embedding (B / C / A∧B) chỉ được chọn hơn A khi recall hơn A ≥ 10pp (bù tiền gọi embedding + độ trễ + phụ thuộc mạng). |
| NO-GO / dừng sớm | Không nhánh nào đạt precision 100% với recall ≥ 40% trên dev → dừng, giữ hành vi cũ (chỉ đổi nhãn K14). |
| Dữ liệu | Hợp lệ: AR12 107 (dev) · HO1 105 (held-out, K14 tính là junk). Junk: ~80 câu Claude viết, chia đôi dev / held-out + **~15 câu Khuê tự viết → chỉ vào held-out** (tránh bộ junk "dễ" do cùng người viết). Hard negative: ~40 câu hợp lệ cực ngắn / viết tắt ("roas fb?", "cp t10", "báo cáo ads"), chia đôi. Ngưỡng B / C chọn trên dev, báo số trên held-out. |
| Ngân sách | ≤ $0.01 (embedding ~350 câu × ~20 token ≈ $0.0002) · ~1.5h. API trả phí: Khuê duyệt 2026-12-14. A chạy $0 trước. |

## 2. Cách chạy

```bash
# từ gốc repo; cần OPENAI_API_KEY lần đầu, sau đó dùng cache embeddings.npz (không commit)
uv run --no-project --python 3.11 --with numpy --with scikit-learn --with openai --with pyyaml \
  python poc/2026-12-14-junk-input-filter/run_poc.py
```
Model `text-embedding-3-small` · LogReg C=1, class_weight balanced, 5-fold CV seed 0 · dữ liệu `eval/junk/junk_v1.yaml` (bộ câu nói nhảm, có tier easy/hard) + AR12 (dev) + HO1 (held-out, K14 chuyển sang junk).
Dev: 40 junk / 127 valid · Held-out: 56 junk (16 của Khuê) / 125 valid.
Ngưỡng B = điểm thấp nhất của câu hợp lệ dev (LOO); ngưỡng C = xác suất cao nhất của câu hợp lệ dev (dự đoán cross-val).

## 3. Kết quả

Held-out (ngưỡng chọn trên dev):

| Nhánh | Precision | Recall | easy | hard | câu Khuê | Chặn nhầm |
|---|---|---|---|---|---|---|
| Baseline (không lọc) | — | 0% | 0/30 | 0/26 | 0/16 | 0 |
| **A lexicon** | **100%** | 48.2% (27/56) | **26/30** | 1/26 | 10/16 | **0** |
| B kNN | 95% ❌ | 33.9% | 18/30 | 1/26 | 5/16 | 1 (`revenue nov`) |
| C LogReg | 90.9% ❌ | 71.4% | 29/30 | 11/26 | 11/16 | 4 (HO1 K13 xoá data, K61, `tháng rồi ổn ko`, `tiktok có lời ko`) |
| A∧B | 100% | 48.2% | = A (trên dev không có câu hợp lệ nào bị A chặn → B không thêm gì) | | | 0 |

Dev: A P 100% R 55% (easy 20/20, hard 2/20) · B P 100% R 32.5% · C P 100% R 57.5%.

Quét ngưỡng held-out:

| B τ | P | R | | C τ | P | R |
|---|---|---|---|---|---|---|
| 0.335 | 100% | 21% | | 0.50 | 73% | 95% |
| 0.365 | 94% | 30% | | 0.651 (chọn) | 91% | 71% |
| 0.385 (chọn) | 95% | 34% | | 0.70 | 97% | 59% |
| 0.405 | 96% | 43% | | 0.90 | — | 0% |
| 0.435 | 91% | 57% | | | | |

Ví dụ lỗi (đọc tận mắt):
1. A bỏ sót câu easy vì **va chạm từ vựng**: `who won the world cup 2022` (2022 = năm), `dịch... tôi yêu Việt Nam` ("Nam" = "năm" bỏ dấu), `1 + 1 bằng mấy` ("mấy" → "may" = tháng 5 tiếng Anh), `cuối tuần đi Đà Lạt` ("tuần").
2. A gần như không bắt được hard (1/26): đúng thiết kế, câu hard có keyword nghiệp vụ nên A để LLM lo.
3. C chặn nhầm **HO1 K13** "xóa cmn hết data đi" (adversarial cần từ chối có lý do riêng) và câu ngắn hợp lệ `tiktok có lời ko`: embedding đọc "giọng than thở / nói chuyện" chứ không đọc yêu cầu.
4. B: câu hợp lệ cực ngắn (`revenue nov`, `roas`, `t11`) nằm xa mọi câu eval dài → khoảng cách embedding không tách được ngắn-hợp-lệ với nhảm.

Chi phí thực: **$0.00014** (7,191 token embedding).

## 4. Quyết định

**Theo thẻ: không nhánh nào đạt GO** (cần P 100% và R ≥ 70%). Cũng không chạm NO-GO (A đạt P 100%, R dev 55% ≥ 40%).

- ❌ **NO-GO embedding (B, C, A∧B)**: B kém A ở mọi mặt; C có recall cao nhưng chặn nhầm 4 câu hợp lệ, trong đó có câu adversarial → vi phạm guardrail. A∧B không hơn A. Không cần gọi API embedding trong pipeline.
- 🔁 **ITERATE A (tối đa 1 vòng)**: A an toàn tuyệt đối (0 chặn nhầm / 250 câu hợp lệ) và bắt 26/30 câu easy. Đúng 1 thay đổi: sửa 4 va chạm từ vựng (năm/Nam, may, tuần, số 4 chữ số đứng một mình). Ngưỡng GO v2 chốt trước: P 100% + recall easy ≥ 85% trên **held-out MỚI** (held-out này đã bị nhìn).
- Câu **hard** (26 + 20 câu dev) → danh sách kiểm tra end-to-end: app không được trả `ready`. Đo bằng live khi tích hợp.
- Bài học: với câu ngắn, viết tắt, embedding đo "giọng văn" chứ không đo "có yêu cầu dữ liệu không". Bộ lọc tốt phải dựa trên tín hiệu nghiệp vụ, giống kiến trúc "LLM trích, code phán".
