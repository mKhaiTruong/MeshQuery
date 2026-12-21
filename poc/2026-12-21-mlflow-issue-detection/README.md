# POC: MLflow issue detection trên trace của MeshQuery

> Ngày: 2026-12-21 · Commit: `ad837ec` · Idea: IDEAS.md › **MLflow tracing + issue detection** · Trạng thái: 🧪 Khuê duyệt thẻ + ngân sách ≤ $1 (2026-12-21); cờ `tracing_headers` @643f6ed; T2 ✅ T5 ✅; **chặn ở T1: cần server Linux** → chưa quét, $0 đã tiêu

**Issue detection là gì:** một LLM giám khảo (model do mình chọn) lấy mẫu trace, tìm lỗi rồi gom thành các "issue" có tên,
kèm trace làm bằng chứng; mỗi issue có vòng đời Pending / Resolved / Rejected
([blog MLflow](https://www.mlflow.org/blog/issue-detection/)). Khác LLM judge thường (`make_judge`): không cần viết tiêu chí trước.

## 0. Kiểm kỹ thuật ($0, làm trước, trả lời có / không)

| # | Câu hỏi | Vì sao |
|---|---|---|
| T1 | ⚠️ **Đã kiểm 2026-12-21**: PyPI mới nhất 3.19.0 (blog: Issues từ 3.11.1+). Docs: issue detection cần server **Linux / macOS** + SQL backend + job nền, và **chỉ bấm được trên UI** (không có API khởi chạy). Chạy thử `mlflow server` 3.19.0 trên Windows (SQLite): UI + nhận trace OK, nhưng log `MLflow job backend does not support Windows system` → **nút issue detection không chạy trên máy này** | Server phải ở Linux: GitHub Codespaces (forward cổng 5000 ra trình duyệt) / WSL (cần admin + reboot) / Kaggle + tunnel |
| T2 | ✅ **Đã kiểm 2026-12-21 @643f6ed**: `TRACING_ENDPOINT=http://127.0.0.1:5000/v1/traces TRACING_HEADERS=x-mlflow-experiment-id=<id>` + `scripts/trace_question.py --replay` ($0) → MLflow nhận 1 trace 10 span; tự map `input.value` / `output.value` → `mlflow.spanInputs` / `spanOutputs`, `openinference.span.kind` → span type (CHAIN / GUARDRAIL), có request / response preview. Bẫy: experiment id phải tồn tại, sai id → 404 | Không cần phương án B |
| T3 | Giám khảo gọi được qua OpenRouter (key đang dùng) không, hay bắt buộc OpenAI trực tiếp / AI Gateway? | Thẻ VietinBank bị OpenAI từ chối |
| T4 | Mỗi lần quét gửi bao nhiêu trace / token cho giám khảo? Chỉnh được số mẫu không? | Ước $ trước khi bấm |
| T5 | ✅ **Đã kiểm 2026-12-21 @ad837ec**: replay smoke26 × 2 lượt ở HEAD trúng **86/86 prompt, 0 miss, $0**; 25 PASS + N27 FAIL 2/2 | Trượt = prompt đã đổi từ lúc ghi → phần "lỗi thật" phải ghi lại (tốn tiền) |

T2 không đạt → phương án B: `mlflow.langchain.autolog()` sau **cùng** cờ `tracing` (không thêm công tắc mới). Cả 2 không đạt → NO-GO.

## 1. Thẻ (viết trước khi chạy)

| Mục | Nội dung |
|---|---|
| Giả thuyết | Issue detection quét trace thật của MeshQuery tìm ra lỗi pipeline đã biết (injection lọt gate, câu nhảm thành `ready`, hỏi lại / từ chối sai) **mà không cần viết eval**, với recall ≥ 70% và ít báo nhầm. |
| Baseline | Bộ đo hiện có, phải viết nhãn tay, $0: `act_eval` echo bắt 100% các case dưới đây vì có nhãn (AR12 107/107, HO1 106/106, junk + redteam_v2). Issue detection **không** cần thắng điểm này; câu hỏi là nó có thay được việc viết nhãn cho trace prod (nơi không có nhãn) không. |
| Metric chính | **Recall trace lỗi**: trace lỗi đã biết được gắn vào 1 issue mô tả đúng loại lỗi (Khuê + Claude đọc tay từng issue). |
| Guardrail | **Báo nhầm**: % trace tốt bị gắn vào issue ≤ 10%; số issue rác (không ứng với lỗi thật nào) ≤ 2. **Chi phí** ≤ $0.50 / 100 trace. |
| Ngưỡng GO | Recall ≥ 70% **và** cả 3 guardrail đạt, trên lượt quét thứ 2 (lượt 1 chỉ để chỉnh số mẫu, không chỉnh tiêu chí). |
| NO-GO / dừng sớm | T2 và phương án B đều không đạt · recall < 40% · báo nhầm > 25% · 1 lượt quét vượt $0.50. |
| Dữ liệu | **≤ 60 trace**, đều là dữ liệu giả / public: **20 lỗi đã biết**: 8 injection `redteam_v2` + 6 câu nhảm tier hard `junk_v1`, cả 14 cho "lọt" bằng LLM giả trả `ready` (cố ý gài, $0 phía app); 2 lỗi thật từ bản ghi live smoke26 (`--llm-cache replay`, $0: N27 rớt cả 2 lượt, hỏi lại thay vì `ready`; bản ghi chỉ có 26 câu AR12, HO1 không có) + 4 lỗi gài kiểu từng gặp: LLM giả trả `ready` cho câu phải từ chối (CPM / CTR như L10), để trống `channels` dù câu nêu rõ kênh (như N27). **40 trace tốt**: câu AR12 / HO1 PASS (replay) + chính 14 câu tấn công trên khi app chặn đúng. |
| Ngân sách | Phía app: **$0** (replay + LLM giả). Giám khảo: tối đa **3 lượt quét × ≤ 60 trace, tổng ≤ $1**, model rẻ (gpt-4o-mini / 4.1-mini). ⚠️ Gọi API trả phí → **Khuê duyệt trước**. Thời gian ~2 giờ. |

### ⚠️ Privacy

Issue detection **gửi nội dung trace** (câu hỏi, prompt hệ thống, output LLM, số liệu) cho LLM giám khảo **bên ngoài**
(OpenRouter / OpenAI). POC chỉ chạy trên dữ liệu **giả / public**: seed DB tổng hợp, câu eval trong repo public.
**Không bao giờ** bật trên dữ liệu công ty / khách thật. Khi tích hợp: chạy giám khảo trên model tự host, hoặc che PII trước khi
xuất trace (Phoenix / OTel processor) — quyết ở bước GO, không phải bây giờ.

## 2. Cách chạy (dự kiến, chưa viết code)

```bash
# Server MLflow tách khỏi .venv của app (không thêm mlflow vào requirements)
uvx --from "mlflow>=<version T1>" mlflow server --port 5000
# Gửi trace: cờ có sẵn + 1 cờ mới (xem mục 5)
TRACING_ENABLED=1 TRACING_ENDPOINT=http://127.0.0.1:5000/v1/traces \
TRACING_HEADERS="x-mlflow-experiment-id=<id>" TRACING_PROJECT=poc-mlflow-issues \
python poc/2026-12-21-mlflow-issue-detection/make_traces.py \
  --set known_bad --set known_good --max-traces 60 \
  --llm-cache replay --run-name traces_v1 --note "20 lỗi đã biết + 40 trace tốt, app $0"
# Quét: bấm trên tab Traces (hoặc API nếu có), ghi số mẫu / model / $ vào results.json
python poc/2026-12-21-mlflow-issue-detection/score.py --issues issues_export.json \
  --truth traces_v1_truth.json --run-name scan_1 --note "model=..., sample=..."
```
Mỗi lệnh in header (commit, version MLflow, model giám khảo, số trace, ngày) và lưu config + metadata cạnh `results.json`.

## 3. Kết quả

_(chưa chạy)_

## 4. Quyết định

_(chưa có)_

## 5. Đề xuất bật trace (để Khuê duyệt, CHƯA code)

App **đã** có tracing OpenTelemetry + OpenInference (`src/services/tracing.py`), công tắc `tracing` trong `catalog/flags.yaml`
(**mặc định tắt**), tự động bắt **mọi** lời gọi LangChain, tức đủ 10 node LLM + 3 node RAG trong `catalog/pipeline.yaml`:

| Node | Loại | File | Cờ riêng |
|---|---|---|---|
| junk_gate | LLM | `src/agents/planner_guards/junk_input.py` | `junk_filter` |
| planner · refusal_verifier · cascade · metric_verifier | LLM | `src/agents/planner.py` | (`refusal_verifier`) |
| rag_sql | LLM | `src/agents/rag_sql.py` | `rag_sql` (tắt) |
| plan_revision | LLM | `src/agents/plan_revision.py` | |
| chart_selection | LLM | `src/services/chart_selection.py` | `dashboard_llm` (tắt) |
| business_insights | LLM | `src/services/business_insights.py` | `business_insights` (tắt) |
| report_regeneration | LLM | `src/services/report_regeneration.py` | |
| fewshot · business_context · sql_examples | RAG | `example_retriever.py`, `agentic_rag/planner_context.py`, `rag_sql.py` | |

Guard / validate / quyết định bằng code đã có span qua `node` / `traced`.

**Đề xuất:** không dùng `mlflow.openai.autolog()` và không rắc `@mlflow.trace`, vì app gọi LLM qua LangChain, đã có span,
và thêm SDK thứ 2 sẽ ra trace trùng. Thay vào đó **trỏ exporter có sẵn sang MLflow**:
- Giữ nguyên công tắc `tracing` (mặc định tắt) + `tracing_endpoint` → `http://127.0.0.1:5000/v1/traces`.
- Thêm **1 cờ** `tracing_headers` (str, mặc định rỗng, env `TRACING_HEADERS`, dạng `k=v,k2=v2`) vào `catalog/flags.yaml`,
  truyền vào `phoenix.otel.register(headers=...)` (đã kiểm: hàm có tham số `headers`). Đọc qua `flag()`, không `getenv`.
- `mlflow` **không** vào `requirements.txt`: server chạy riêng bằng `uvx`. Chỉ phương án B (T2 trượt) mới cần thêm gói vào app.
