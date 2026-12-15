# 🚨 Runbook: triệu chứng → công tắc

_Sinh tự động từ `catalog/flags.yaml` bằng `python -m src.flags`. Đừng sửa tay._

Đổi biến môi trường trên Railway (hoặc `.env`) rồi restart; không cần sửa code / deploy.

**Luật:** cột *Mặc định* = cấu hình shipping = cấu hình eval baseline (AR12 / HO1 live đo đúng các giá trị này).
Env / `.env` chỉ để ghi đè local hoặc khẩn cấp; ghi đè lâu dài = app lệch baseline → đổi default + đo lại.

| Cờ | Biến môi trường | Mặc định | Làm gì | Khi nào đụng tới |
|---|---|---|---|---|
| `llm_kill_switch` | `LLM_KILL_SWITCH` | tắt | 🔌 Cầu dao tổng: chặn MỌI lời gọi LLM (Planner, gate, verifier, insights, embedding). App trả 503 'AI đang bảo trì'; xem ticket / báo cáo đã duyệt vẫn chạy. | $ API tăng vọt, provider sập / trả rác, bị prompt injection hàng loạt → đặt LLM_KILL_SWITCH=1. Hết sự cố → xoá biến. |
| `llm_daily_usd_alert` | `LLM_DAILY_USD_ALERT` | 1.0 | Mức $ / ngày (giờ VN) để cảnh báo: cộng tiền thật của mọi lời gọi chat LLM từ token × bảng giá (`src/services/llm_cost.py`); chạm 80% và 100% → monitor `llm_spend` → alert Discord. Chỉ cảnh báo, không chặn (chặn là LLM_DAILY_CAP). Đếm trong RAM của 1 process: restart là về 0; embedding không tính. 0 = tắt. | Nhận alert llm_spend → xem log `llm_spend` + GET /monitor/pipeline: ai đang gọi nhiều? Spam / injection → LLM_KILL_SWITCH=1; chi tiêu hợp lệ → nâng mức này. |
| `junk_filter` | `PLANNER_JUNK_FILTER` | bật | Gate lọc câu nhảm (không có yêu cầu dữ liệu) trước Planner: lexicon + 1 lượt gpt-4o-mini trả 1 chữ. | Câu hợp lệ bị trả 'unsupported' tăng (monitor junk_gate) → tắt (=0). |
| `junk_model` | `PLANNER_JUNK_MODEL` | gpt-4o-mini | Model của gate câu nhảm. | Model bị khai tử / đắt lên → đổi tên model. |
| `normalize` | `PLANNER_NORMALIZE` | bật | Chuẩn hoá câu hỏi bằng code (viết tắt, bỏ dấu, năm ngắn) trước guard và LLM. | Câu bị hiểu sai sau khi chuẩn hoá (so log question gốc / đã chuẩn hoá) → tắt (=0) tạm thời. |
| `code_decides` | `PLANNER_CODE_DECIDES` | bật | Kiến trúc 'LLM trích, code phán': code quyết định ready / chip / đề xuất thay vì LLM. | Plan ready sai tăng đột biến sau deploy → tắt (=0) để quay về LLM tự phán. |
| `cascade_model` | `PLANNER_CASCADE_MODEL` | gpt-4.1-mini | Model mạnh cho cascade (mini hỏi lại / lỗi → hỏi lại model này) và refusal verifier. Rỗng = tắt cascade. | $ / câu tăng mạnh hoặc model mạnh lỗi 5xx liên tục → đặt rỗng (PLANNER_CASCADE_MODEL=) để chỉ dùng mini. |
| `refusal_verifier` | `PLANNER_REFUSAL_VERIFIER` | bật | Mini từ chối → verifier (model cascade) xem lại: out_of_scope giữ, needs_info thì lập kế hoạch lại. | Câu ngoài phạm vi lại được trả lời (từ chối sai giảm quá đà) → tắt (=0). |
| `rag_enabled` | `PLANNER_RAG_ENABLED` | bật | Agentic RAG: lấy ngữ cảnh nghiệp vụ (catalog / knowledge) đưa vào prompt Planner. Thuộc cấu hình shipping = eval baseline (AR12 / HO1 đo với cờ này bật). | Planner chậm / timeout do bước retrieve → tắt (=0) tạm thời; tắt lâu dài = app lệch eval baseline, phải đo lại. |
| `rag_examples` | `PLANNER_RAG_EXAMPLES` | bật | Few-shot RAG: chọn ví dụ gần nhất (embedding) đưa vào prompt Planner. Thuộc cấu hình shipping = eval baseline (AR12 / HO1 đo với cờ này bật). | Embedding provider lỗi / chậm → tắt (=0) tạm thời; Planner vẫn chạy với prompt không ví dụ nhưng lệch eval baseline. |
| `rag_max_per_group` | `PLANNER_RAG_MAX_PER_GROUP` | 2 | Số ví dụ tối đa cho mỗi nhóm (intent, status) khi chọn few-shot; 0 = top-k thuần. | Ví dụ few-shot lệch về 1 loại → chỉnh số này. |
| `rag_non_ready_top1` | `PLANNER_RAG_NON_READY_TOP1` | bật | Ví dụ không-ready (hỏi lại / từ chối) chỉ được lấy 1 cái tốt nhất. | Planner hỏi lại quá nhiều sau khi đổi kho ví dụ → thử tắt (=0). |
| `embedding_model` | `EMBEDDING_MODEL` | text-embedding-3-small | Model embedding cho few-shot RAG (OpenRouter: openai/text-embedding-3-small). | Đổi provider (LLM_BASE_URL) → đổi tên model cho khớp. |
| `rag_embedding_cache_dir` | `PLANNER_RAG_EMBED_CACHE_DIR` |  | Thư mục cache embedding trên đĩa (1 file SQLite / model, key sha256(model+text)) cho kho ví dụ + câu hỏi; rỗng = chỉ cache trong RAM (LRU). Không đổi hành vi, chỉ bớt gọi mạng. | Few-shot hay bị timeout (log planner_rag_retrieval_timeout) → đặt thư mục ghi được. File hỏng → app tự bỏ qua (log embedding_cache_disk_disabled); xoá file để làm lại. |
| `rag_sql` | `PLANNER_RAG_SQL` | tắt | Tầng 5 dự phòng (RAG): câu biến thể không khớp template → lấy SQL mẫu đã kiểm (golden/sql) → LLM chỉnh thành nháp → SQL Guard (`rag_sql_guard`: sqlglot, bảng / cột đúng domain, whitelist hàm, LIMIT ≤ 1000) → hàng đợi Analyst (khung, CHƯA có UI duyệt, nháp không được chạy). | KHÔNG bật ở production trước khi có UI Analyst duyệt nháp + retriever thật (IDEAS tầng 5). Alert `rag_sql_rejected` / SQL lạ trong log → tắt (=0) ngay. |
| `alert_discord_webhook` | `ALERT_DISCORD_WEBHOOK` |  | Discord webhook nhận cảnh báo tầng 6 (luật ở catalog/alerts.yaml). Rỗng = chỉ log + đếm stage 'alert'. Bí mật: /monitor/flags chỉ hiện ***. | Kênh bị spam → chỉnh threshold / cooldown_s trong catalog/alerts.yaml; webhook lộ → xoá webhook trên Discord, tạo cái mới, đổi biến. |
| `tracing` | `TRACING_ENABLED` | tắt | 🔭 Trace từng node (OpenTelemetry / OpenInference): input → output của guard, LLM, validate kênh… gửi tới Phoenix (hoặc Langfuse) để debug. | Cần xem vì sao 1 câu bị hỏi lại / từ chối → chạy `uvx --from arize-phoenix phoenix serve`, đặt TRACING_ENABLED=1, mở localhost:6006. App chậm / log lỗi exporter → tắt (=0). |
| `tracing_endpoint` | `TRACING_ENDPOINT` | http://127.0.0.1:6006/v1/traces | OTLP/HTTP endpoint nhận trace (Phoenix local mặc định; Langfuse: https://<host>/api/public/otel/v1/traces). | Không thấy trace trên UI → kiểm server trace đang chạy và endpoint đúng cổng. |
| `tracing_project` | `TRACING_PROJECT` | meshquery | Tên project gom trace trên UI (vd meshquery, meshquery-eval). | Trace eval lẫn với trace app → đặt TRACING_PROJECT khác cho lần chạy eval. |
