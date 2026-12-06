# Cost & Performance Report — MeshQuery AI (DATA-08, Gate 3)

> Mọi số đều kèm commit + ngày đo. Số "đo" = chạy thật; số "ước tính từ token" = token đo được × bảng giá, chưa đối chiếu hóa đơn.
> Lần đo mới nhất: `develop@ad0e794` (đã gồm #100), 06/12/2026, `gpt-4o-mini`, temperature 0, bật cả 2 cờ RAG như live. Dữ liệu thô ngoài repo: `~/.claude/benchmarks/P-168/cost-2026-12-06/214932/` (`raw.json`, `summary.txt`).

## 1. Tóm tắt

| Câu hỏi | Trả lời |
|---|---|
| Chi phí vận hành 1 ticket thường | **~0,0007 USD** (có cache) / **~0,0011 USD** (không cache), 1–2 lượt LLM. Ước tính từ token, `ad0e794`, 06/12. |
| Trần chi phí LLM thật | `LLM_DAILY_CAP`: mặc định code **150** lượt/ngày → tối đa ~0,13 USD/ngày, **~4 USD/30 ngày**; live đang đặt **300** (Railway backend, kiểm 06/12) → tối đa ~0,26 USD/ngày, **~8 USD/30 ngày** (không cache). |
| Latency Planner | p50 **2,0 s** / p95 **3,5 s** (AR11, 30 câu, `dcf6ed0`, 05/12). |
| Chi phí phát triển tháng 12 | **4,90 USD** OpenAI, chủ yếu do eval / thí nghiệm, không phải người dùng (mục 3). |
| Hạ tầng | Railway Hobby: usage **2,08 USD** / 5 USD included (25/11–25/12). |

## 2. Số lượt LLM mỗi ticket (theo code `ad0e794`)

Model mọi lượt: `gpt-4o-mini` (`model_classify`, `src/config.py`). Embedding: `text-embedding-3-small` (`src/agents/example_retriever.py`).

| Bước | Lượt LLM | Code |
|---|---|---|
| Planner — classifier | 1, thêm 1 nếu JSON sai (`max_attempts=2`) | `run_classifier`, `src/agents/planner.py` |
| Semantic verifier (#79) | +1, chỉ khi `ready` + `query_metric` (`max_attempts=1`) | `_verify_query_metric`, `planner.py` |
| RAG tầng 1 (tài liệu nghiệp vụ) | 0 — lexical | `LexicalKnowledgeRetriever`, `src/agents/agentic_rag/planner_context.py` |
| RAG tầng 2 (few-shot) | 1 embedding câu hỏi (~36 token); kho ví dụ embed 1 lần rồi cache | `ExampleRetriever`, `example_retriever.py` |
| Builder + SQL | 0 | `plan_builder.py`, `executor.py` |
| Mỗi lượt làm rõ | chạy lại Planner: 1–2 classifier + verifier nếu `query_metric` | `TicketService.clarify`, `src/services/ticket_service.py` |
| Revise Gate 1 | 0 nếu đi `_FAST_PATHS`, ngược lại 1–2 (không chạy verifier) | `src/agents/plan_revision.py` |
| Revise Gate 2 | 1–2 | `_interpret_feedback`, `src/services/report_regeneration.py` |

Lần đo 06/12 (10 câu AR11, `ad0e794`): 13 lượt LLM cho 10 ticket → **1,3 lượt/ticket**; không câu nào phải retry JSON.

## 3. Chi phí phát triển / eval (không phải người dùng)

Nguồn: OpenAI dashboard, project Default, ảnh chụp ngày 06/12/2026.

| Khoảng | Tổng token | Requests | Prompt cache hit | Chi tiêu |
|---|---|---|---|---|
| 30 ngày | 62.519.003 | 17.493 | 91,3% | Tháng 12 (Student): **4,90 USD** / budget 3 USD |
| 14 ngày | 61.944.254 | 16.453 | 92,0% | (như trên) |

- **99% token rơi vào 14 ngày gần nhất** — trùng giai đoạn A chạy eval Planner (AR02 × 5 lượt, 67 câu, ablation RAG) và thí nghiệm safety / approach mới.
- A ghi nhận số dư ~9,3 → ~6,88 USD ngày 02/12: **~2,4 USD do eval 01–02/12** (~5–6k lượt × ~5k token).
- Pilot 06/12 ([`eval/pilot/`](../eval/pilot/), backend `3e3e25d`): 52 ticket, 24 lượt làm rõ, 6 Revise Gate 1 + 4 Revise Gate 2 → **~110 lượt LLM, ước tính 0,06–0,10 USD** (từ token, mục 4) — rất nhỏ so với 4,90 USD ở trên; dashboard không phân loại theo nguồn nên không tách được trên hóa đơn.
- Đối chiếu nhanh: 62,5M token × (91% giá cached + 9% giá thường) ≈ 5 USD — cùng cỡ chi tiêu thực, nên số dashboard hợp lý.

**Đổi lại được gì:**

| Kết quả | Số | Commit · ngày | Nguồn |
|---|---|---|---|
| Status Planner (thô, trước Builder), AR02 + INT-02.1, N=5 | **62,4% → 67,2%** | `30e6144` → `420486c` (PR #69) · 30/11 | `~/.claude/benchmarks/P-168/planner-eval-2026-11-30/README.md` (ngoài repo) |
| Status Planner (thô), 67 câu, N=5 | **96,4%** | `5c6964a` (đã gồm #70) · 02/12 20:43 | `~/.claude/benchmarks/P-168/planner-eval-2026-12-02-67q/ar02_204346.json` (ngoài repo) |
| Status cuối sau Builder, AR02 held-out 26 câu × 5 (C4b) | **96,2%** | 02/12 | [`planner_rag_ablation.md`](../eval/results/planner_rag_ablation.md) |
| AR11 held-out (30 câu mới, 1 lượt) | **26/30**, false acceptance **0/6** | `dcf6ed0` · 05/12 | [`planner_ar11_v1.md`](../eval/results/planner_ar11_v1.md) |
| Revise Gate 1, held-out 3 | **0/15 → 5/15**, WRONG 0, ERR 0 | PR #86 · 04/12 | mô tả PR #86 |

> 96,4% là status **thô của Planner**; 96,2% là status **cuối sau Builder** — hai số khác bộ và khác cách chấm, không so trực tiếp. AR02 đã dùng để chọn cấu hình nên lạc quan; số trên câu mới là AR11.

## 4. Chi phí vận hành mỗi ticket

Bảng giá ([GPT-4o mini](https://developers.openai.com/api/docs/models/gpt-4o-mini), [text-embedding-3-small](https://developers.openai.com/api/docs/models/text-embedding-3-small), tra 06/12/2026), USD / 1M token:

| Model | Input | Cached input | Output |
|---|---|---|---|
| `gpt-4o-mini` | 0,15 | 0,075 | 0,60 |
| `text-embedding-3-small` | 0,02 | — | — |

Token đo được mỗi lượt (`ad0e794`, 06/12, bỏ lượt cold):

| Lượt | n | Input TB | trong đó cached | Output TB |
|---|---|---|---|---|
| Classifier | 10 | 5.608 | 4.224 (75%) | 67 |
| Verifier | 3 | 4.953 | 4.651 (94%) | 22 |
| Revise Gate 2 | 3 | 588 | 0 (prompt < 1.024 token, không đủ điều kiện cache) | 17 |
| Embedding câu hỏi | 10 | ~36 | — | — |

Chi phí (ước tính từ token):

| Kịch bản | Lượt LLM | Không cache | Có cache (như đo) |
|---|---|---|---|
| 1 lượt classifier | 1 | 0,00088 USD | 0,00056 USD |
| 1 lượt verifier | 1 | 0,00076 USD | 0,00041 USD |
| 1 lượt Revise Gate 2 | 1 | 0,00010 USD | 0,00010 USD |
| Embedding câu hỏi | — | 0,0000007 USD (bỏ qua được) | — |
| **Ticket thường, không query_metric** | 1 | **0,00088 USD** | **0,00056 USD** |
| **Ticket query_metric** (classifier + verifier) | 2 | **0,0016 USD** | **0,00097 USD** |
| Trung bình theo mẫu 06/12 (1,3 lượt/ticket) | 1,3 | 0,0011 USD | 0,00069 USD |
| **Ca nặng nhất có trần**: tạo + 3 lượt làm rõ, mỗi lượt Planner retry JSON + verifier (4 × 3) | 12 | 0,010 USD | 0,0061 USD |
| Mỗi lượt Revise thêm | Gate 1: 0–2 · Gate 2: 1–2 | ≤ 0,0018 / ≤ 0,0002 USD | ≤ 0,0011 / ≤ 0,0002 USD |

> Token Revise Gate 1 chưa đo riêng — tính theo token classifier (ước tính từ token).

⚠️ **Revise Gate 1 / Gate 2 không giới hạn số lượt mỗi ticket.** Code chỉ có `MAX_CLARIFICATIONS = 3`; không có trần tương đương cho Revise (kiểm `ticket_service.py`, `plan_revision.py`, `report_regeneration.py` ở `ad0e794`). Lớp chặn duy nhất là `LLM_DAILY_CAP`. **Đề xuất, cần B chốt:** thêm trần lượt Revise mỗi ticket (vd 5 lượt / cổng), vượt trần thì yêu cầu tạo ticket mới như luồng làm rõ.

## 5. Ước tính theo quy mô (so với `LLM_DAILY_CAP`: mặc định code 150 · live 300)

Live đang đặt `LLM_DAILY_CAP=300` (biến môi trường Railway backend, kiểm 06/12 (kiểm bằng `railway variables --service backend`, biến `LLM_DAILY_CAP`)); mặc định trong code (`src/config.py`) vẫn là 150.

| Quy mô / ngày | Lượt LLM / ngày | Chi phí / ngày (không cache · có cache) | Trần mặc định 150 | Trần live 300 |
|---|---|---|---|---|
| **Pilot thật 06/12** (52 ticket + 24 làm rõ + 10 Revise, 1 buổi) | **~110** | 0,10 · 0,06 USD | **≈ 73%** | **≈ 37%** |
| 50 ticket thẳng (1,3 lượt) | ~65 | 0,055 · 0,035 USD | 43% | 22% |
| 50 ticket, mỗi ticket thêm 1 làm rõ + 1 Revise Gate 2 (~3,6 lượt) | ~180 | 0,16 · 0,10 USD | **vượt trần** → từ lượt 151 trả 429 | 60% |
| 115 ticket thẳng | ~150 | 0,13 · 0,085 USD | chạm trần | 50% |
| 12 ticket ca nặng nhất (12 lượt) | ~144 | 0,12 · 0,074 USD | chạm trần | 48% |
| **Trần cứng 150** (mặc định code) | 150 | **0,13 · 0,085 USD** → **~4,0 · ~2,5 USD / 30 ngày** | — | — |
| **Trần cứng 300** (live) | 300 | **0,26 · 0,17 USD** → **~8,0 · ~5,1 USD / 30 ngày** | — | — |

- Pilot 06/12: 52 ticket, ~110 lượt LLM, ước tính **0,06–0,10 USD** cho cả buổi — nhỏ hơn nhiều so với chi phí thí nghiệm ở mục 3.
- **Pilot 1 buổi ≈ 73% trần mặc định / ≈ 37% trần live → trần mặc định 150 hơi chật cho người dùng thật, live đã nâng lên 300.** Lượt làm rõ + Revise chiếm ~37% số lượt (≈ 41/110: 24 làm rõ × 1,3 + 10 Revise); ở trần 300, chi phí tối đa vẫn chỉ ~8 USD/30 ngày (không cache).
- 50 ticket/ngày nằm trong trần live 300 kể cả khi mỗi ticket thêm 1 làm rõ + 1 Revise; với trần mặc định 150 thì kịch bản đó bị chặn.

## 6. Latency theo bước

| Bước | p50 | p95 | n | Commit · ngày | Ghi chú |
|---|---|---|---|---|---|
| RAG tầng 1 (lexical) | 98 ms | 144 ms | 10 | `ad0e794` · 06/12 | timeout 0,5 s (`RETRIEVAL_TIMEOUT_SECONDS`) |
| RAG tầng 2 (embedding + chọn few-shot) | 402 ms | 485 ms | 10 | `ad0e794` · 06/12 | timeout 1,5 s (`_RAG_EXAMPLES_TIMEOUT_SECONDS`) |
| Classifier (LLM) | 1,45 s | 2,12 s | 30 | `dcf6ed0` · 05/12 | AR11 |
| Classifier (LLM) | 1,48 s | 2,76 s | 10 | `ad0e794` · 06/12 | mẫu nhỏ, p95 chỉ tham khảo |
| Verifier (LLM) | 1,31 s | — | 3 | `ad0e794` · 06/12 | PR #79 ghi verifier tăng ~546 ms p50 trên nhóm câu đã đo |
| **Planner tổng** (RAG + classifier + verifier) | **2,03 s** | **3,53 s** | 30 | `dcf6ed0` · 05/12 | AR11, số chính |
| Planner tổng | 2,55 s | 4,04 s | 10 | `ad0e794` · 06/12 | có #100; mẫu nhỏ |
| Builder (chọn SQL mẫu + guard) | 2 ms | 5 ms | 30 | `dcf6ed0` · 05/12 | AR11 |
| SQL trên PostgreSQL | — | — | — | — | **chưa đo**: Postgres local không chạy lúc đo; golden SQL UC03 chỉ kiểm đúng (9/9), không đo thời gian |
| Revise Gate 2 (LLM) | 775 ms | 794 ms | 3 | `ad0e794` · 06/12 | gọi thẳng `regenerate_report` trên báo cáo nháp UC03 dựng sẵn |

**Cold start** (tách khỏi số chính, `ad0e794`, 06/12): embed cả kho few-shot **4,9 s**, lượt classifier đầu tiên **4,5 s**. Vì 4,9 s > timeout 1,5 s, ticket đầu tiên sau mỗi lần deploy dùng prompt gốc (không few-shot); lượt tìm vẫn chạy nền để cache cho ticket sau.

Quan sát phụ: ở lần đo 06/12, AR11_08 (ca tên kênh của issue #98) ra `needs_clarification` sau verifier — không còn `unsupported` nhầm, nhưng cũng chưa ra plan. Một lượt, cần đo lại AR11 đầy đủ trên bản có #100.

## 7. Các lớp chặn chi phí

| Lớp | Cơ chế | Bằng chứng |
|---|---|---|
| **`LLM_DAILY_CAP`** (lớp chặn thật) | Mặc định code 150 lượt/ngày cho cả app; live đang đặt 300 (Railway backend, kiểm 06/12); `llm_budget.consume()` trước **mỗi** lượt LLM thật (kể cả retry); hết lượt → HTTP 429 `rate_limited`, không gọi LLM. Bộ đếm lưu PostgreSQL (#61), không mất khi restart. | `src/config.py`, `src/services/llm.py`, `src/main.py` (`PostgresLLMUsageStore`), `tests/test_api/test_llm_rate_limit.py` |
| Timeout RAG 2 tầng | Tầng 1: 0,5 s; tầng 2: 1,5 s. Quá hạn / lỗi → dùng prompt gốc, request không lỗi. | `planner_context.py`, `planner.py` |
| Giới hạn 3 lượt làm rõ (#94) | `MAX_CLARIFICATIONS = 3`; lượt thứ 4 bị từ chối **trước khi** gọi Planner / LLM. | `ticket_service.py` |
| Không retry ở SDK | `get_llm(..., max_retries=0)`: mỗi lượt đếm = 1 request thật; retry chỉ ở tầng app (có đếm). | `planner.py`, `report_regeneration.py` |
| Trần output mỗi lượt | `llm_max_tokens=1024`. | `src/config.py` |
| **Route boilerplate `/chat`, `/chat/resume`, `/status` đã tắt** | Trước đây gọi được công khai qua BFF, không cần role, **không qua `LLM_DAILY_CAP`**, dùng `model_generate` (gpt-4o) và trả `str(exc)` khi lỗi. Nay mặc định 404, chỉ bật bằng `LEGACY_CHAT_ENABLED`. | [PR #105](https://github.com/AI20K-Build-Phase-Cohort-5/P-168/pull/105) merge `9099823`, live 06/12 22:10 (`/api/v1/status`, `/api/v1/chat` trả 404) |
| Budget OpenAI 3 USD (Student) | **Chỉ cảnh báo**, không chặn: tháng 12 đã chi 4,90 USD > 3 USD mà API vẫn chạy. Không coi là lớp chặn. | OpenAI dashboard, 06/12 |

Lỗ hổng còn lại:

- Embedding câu hỏi **không đi qua** `LLM_DAILY_CAP` (chi phí ~0,0000007 USD/lượt nên rủi ro tiền thấp, nhưng số lượt không bị chặn).
- Revise không giới hạn lượt (mục 4) — đề xuất, cần B chốt.

## 8. Chi phí hạ tầng

| Dịch vụ | Số | Kỳ | Nguồn |
|---|---|---|---|
| Railway (Hobby) | Usage **2,08 USD** / included 5,00 USD; project `data08` **1,59 USD** | 25/11 → 25/12/2026 (đến 06/12) | Railway Usage, ảnh chụp 06/12 |
| Railway usage limit | ~10 USD | — | usage limit ~10 USD, đặt trong Railway settings (A) |
| OpenAI | 4,90 USD tháng 12 (mục 3); vận hành ước tính ≤ 4 USD/30 ngày ở trần mặc định 150, ≤ 8 USD/30 ngày ở trần live 300 (mục 5) | 12/2026 | OpenAI dashboard 06/12 + ước tính từ token |

Tổng hạ tầng hiện tại nằm trong phần Railway included (5 USD) + OpenAI dưới 5 USD/tháng.

## 9. Giới hạn của báo cáo

- Lần đo 06/12 chỉ 10 ticket + 3 lượt Revise Gate 2 (17 lượt LLM, trần 30): p95 trên mẫu nhỏ chỉ để tham khảo; số latency chính lấy từ AR11.
- Đo local, không qua Railway / BFF; latency mạng production chưa tính.
- Token Revise Gate 1 và thời gian SQL chưa đo.
- `eval/cost_benchmark.py` dùng token giả định (1.500 in / 200 out) và giá hardcode — không dùng làm bằng chứng ở đây.
- Chi phí dashboard gộp pilot + thí nghiệm; chi phí pilot (0,06–0,10 USD) là ước tính từ số lượt trong [`eval/pilot/`](../eval/pilot/) × token đo 06/12, chưa đối chiếu hóa đơn.

## Chạy lại

Script đo là script tạm ngoài repo (bọc LLM để đếm lượt + đọc `usage_metadata`, trần cứng 30 lượt; xóa `TICKET_DB_URL`, `LLM_DAILY_CAP=1000`; cold start tách riêng). Dữ liệu thô: `~/.claude/benchmarks/P-168/cost-2026-12-06/214932/`.
