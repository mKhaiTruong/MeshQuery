# 🗺️ Pipeline MeshQuery

<!-- Sinh từ catalog/pipeline.yaml: python -m src.pipeline_map. Đừng sửa tay. -->

**13 node LLM** (10 bật mặc định) · **3 node RAG** (2 bật mặc định). Nét đứt = tắt mặc định. 🤖 LLM · 📚 RAG · 🛡️ guard · ⚙️ code · 🧑 người duyệt · 💬 vào / ra.

```mermaid
flowchart TD
  subgraph plan["① Hiểu câu hỏi (POST /tickets, /clarification)"]
    n_question("💬 Manager hỏi")
    n_normalize["⚙️ Chuẩn hoá câu (viết tắt, dấu, năm), tách số tiền Manager cộng / trừ"]
    n_fewshot[("📚 Few-shot: câu mẫu gần nhất<br/><small>text-embedding-3-small</small>")]
    n_input_guards{{"🛡️ Guard trước LLM (luật cứng)"}}
    n_question_frames["⚙️ Khung câu đã nhớ: cùng câu, tháng khác"]
    n_junk_gate(["🤖 Gate câu nhảm<br/><small>gpt-4o-mini</small>"])
    n_business_context[("📚 Ngữ cảnh nghiệp vụ (từ khoá)")]
    n_planner(["🤖 Planner: trích slot<br/><small>gpt-4o-mini</small>"])
    n_code_decides["⚙️ Code phán: ready / hỏi lại / từ chối"]
    n_refusal_decision(["🤖 Kiểm từ chối: chọn 1 đáp án (Jev)<br/><small>typesafe/jev-1.16</small>"])
    n_refusal_verifier(["🤖 Kiểm từ chối (dự phòng)<br/><small>gpt-4.1-mini</small>"])
    n_cascade(["🤖 Cascade: hỏi lại model mạnh<br/><small>gpt-4.1-mini</small>"])
    n_wall_decision(["🤖 BlackWall: vì sao câu này bị từ chối? (Jev)<br/><small>typesafe/jev-1.16</small>"])
    n_metric_decision(["🤖 Kiểm metric: chọn 1 đáp án (Jev)<br/><small>typesafe/jev-1.16</small>"])
    n_metric_verifier(["🤖 Kiểm metric của plan (dự phòng)<br/><small>gpt-4o-mini</small>"])
    n_clarify("💬 Trả Manager: hỏi lại (câu hỏi · chip · Ý bạn là…) hoặc từ chối")
    n_rag_sql(["🤖 RAG-SQL: nháp SQL cho câu lạ<br/><small>tắt mặc định</small>"])
    n_sql_examples[("📚 SQL mẫu đã kiểm (từ khoá)<br/><small>tắt mặc định</small>")]
  end
  subgraph gate1["② Duyệt plan (Analyst)"]
    n_gate1[/"🧑 Analyst duyệt plan"/]
    n_plan_revision(["🤖 Sửa plan theo góp ý<br/><small>gpt-4o-mini</small>"])
  end
  subgraph report["③ Chạy + báo cáo"]
    n_execute["⚙️ Chạy SQL template"]
    n_chart_selection(["🤖 Chọn biểu đồ<br/><small>tắt mặc định</small>"])
    n_business_insights(["🤖 Business insights có trích dẫn<br/><small>gpt-4o</small><br/><small>tắt mặc định</small>"])
  end
  subgraph gate2["④ Duyệt báo cáo (Analyst)"]
    n_gate2[/"🧑 Analyst duyệt báo cáo"/]
    n_report_regeneration(["🤖 Viết lại báo cáo theo góp ý<br/><small>gpt-4o-mini</small>"])
    n_published("💬 Báo cáo gửi Manager")
  end
  n_question --> n_normalize
  n_normalize -->|"song song"| n_fewshot
  n_normalize --> n_input_guards
  n_input_guards -->|"vi phạm"| n_clarify
  n_input_guards --> n_junk_gate
  n_input_guards -->|"đúng 1 tháng"| n_question_frames
  n_question_frames -->|"chưa nhớ"| n_junk_gate
  n_question_frames -->|"đã nhớ: 0 lời gọi LLM"| n_gate1
  n_question_frames -->|"tháng ngoài dữ liệu"| n_clarify
  n_junk_gate -->|"câu nhảm"| n_clarify
  n_junk_gate --> n_business_context
  n_business_context --> n_planner
  n_fewshot -->|"≤ 4s"| n_planner
  n_planner --> n_code_decides
  n_planner -->|"hỏi lại / lỗi"| n_cascade
  n_cascade --> n_code_decides
  n_code_decides -->|"từ chối"| n_refusal_decision
  n_refusal_decision -->|"thiếu thông tin"| n_cascade
  n_refusal_decision -->|"ngoài phạm vi → từ chối"| n_clarify
  n_refusal_decision -->|"lỗi / tắt"| n_refusal_verifier
  n_refusal_decision -->|"từ chối, không rõ lý do"| n_wall_decision
  n_junk_gate -->|"câu nhảm"| n_wall_decision
  n_wall_decision -->|"cảnh báo hoặc lời từ chối thường"| n_clarify
  n_refusal_verifier -->|"thiếu thông tin"| n_cascade
  n_refusal_verifier -->|"ngoài phạm vi → từ chối"| n_clarify
  n_code_decides -->|"ready"| n_metric_decision
  n_metric_decision --> n_gate1
  n_metric_decision -->|"lỗi / tắt"| n_metric_verifier
  n_code_decides -->|"hỏi lại: thiếu / mơ hồ slot"| n_clarify
  n_clarify -->|"Manager trả lời"| n_question
  n_clarify -->|"unsupported"| n_sql_examples
  n_sql_examples --> n_rag_sql
  n_metric_verifier --> n_gate1
  n_gate1 -->|"sửa"| n_plan_revision
  n_plan_revision --> n_gate1
  n_gate1 -->|"duyệt"| n_execute
  n_execute --> n_chart_selection
  n_execute --> n_business_insights
  n_chart_selection --> n_gate2
  n_business_insights --> n_gate2
  n_gate2 -->|"sửa"| n_report_regeneration
  n_report_regeneration --> n_gate2
  n_gate2 -->|"duyệt"| n_published
  classDef llm fill:#fde7d3,stroke:#e8590c,color:#222
  classDef rag fill:#dbe9ff,stroke:#1c64d9,color:#222
  classDef guard fill:#eeeeee,stroke:#555,color:#222
  classDef code fill:#ffffff,stroke:#555,color:#222
  classDef human fill:#d8f5dc,stroke:#2b8a3e,color:#222
  classDef io fill:#fff9db,stroke:#b08900,color:#222
  classDef off stroke-dasharray:5 4,opacity:0.7
  class n_question io
  class n_normalize code
  class n_fewshot rag
  class n_input_guards guard
  class n_question_frames code
  class n_junk_gate llm
  class n_business_context rag
  class n_planner llm
  class n_code_decides code
  class n_refusal_decision llm
  class n_refusal_verifier llm
  class n_cascade llm
  class n_wall_decision llm
  class n_metric_decision llm
  class n_metric_verifier llm
  class n_clarify io
  class n_rag_sql llm
  class n_rag_sql off
  class n_sql_examples rag
  class n_sql_examples off
  class n_gate1 human
  class n_plan_revision llm
  class n_execute code
  class n_chart_selection llm
  class n_chart_selection off
  class n_business_insights llm
  class n_business_insights off
  class n_gate2 human
  class n_report_regeneration llm
  class n_published io
```

## Danh sách node

| Node | Loại | Model | Công tắc | File |
|---|---|---|---|---|
| 💬 Manager hỏi | io |  |  | `src/services/ticket_service.py` |
| ⚙️ Chuẩn hoá câu (viết tắt, dấu, năm), tách số tiền Manager cộng / trừ | code |  | `normalize` | `src/agents/question_aliases.py` |
| 📚 Few-shot: câu mẫu gần nhất | rag | text-embedding-3-small | `rag_examples` | `src/agents/example_retriever.py` |
| 🛡️ Guard trước LLM (luật cứng) | guard |  |  | `src/agents/planner_guards/__init__.py` |
| ⚙️ Khung câu đã nhớ: cùng câu, tháng khác | code |  | `question_frames` | `src/agents/question_frames.py` |
| 🤖 Gate câu nhảm | llm | gpt-4o-mini | `junk_filter` | `src/agents/planner_guards/junk_input.py` |
| 📚 Ngữ cảnh nghiệp vụ (từ khoá) | rag |  | `rag_enabled` | `src/agents/agentic_rag/planner_context.py` |
| 🤖 Planner: trích slot | llm | gpt-4o-mini |  | `src/agents/planner.py` |
| ⚙️ Code phán: ready / hỏi lại / từ chối | code |  | `code_decides` | `src/agents/planner_code_decides.py` |
| 🤖 Kiểm từ chối: chọn 1 đáp án (Jev) | llm | typesafe/jev-1.16 |  | `src/services/decisions.py` |
| 🤖 Kiểm từ chối (dự phòng) | llm | gpt-4.1-mini | `refusal_verifier` | `src/agents/planner.py` |
| 🤖 Cascade: hỏi lại model mạnh | llm | gpt-4.1-mini |  | `src/agents/planner.py` |
| 🤖 BlackWall: vì sao câu này bị từ chối? (Jev) | llm | typesafe/jev-1.16 |  | `src/agents/planner_guards/blackwall.py` |
| 🤖 Kiểm metric: chọn 1 đáp án (Jev) | llm | typesafe/jev-1.16 |  | `src/services/decisions.py` |
| 🤖 Kiểm metric của plan (dự phòng) | llm | gpt-4o-mini |  | `src/agents/planner.py` |
| 💬 Trả Manager: hỏi lại (câu hỏi · chip · Ý bạn là…) hoặc từ chối | io |  |  | `src/services/ticket_service.py` |
| 🤖 RAG-SQL: nháp SQL cho câu lạ | llm |  | `rag_sql` · tắt | `src/agents/rag_sql.py` |
| 📚 SQL mẫu đã kiểm (từ khoá) | rag |  | `rag_sql` · tắt | `src/agents/rag_sql.py` |
| 🧑 Analyst duyệt plan | human |  |  | `src/services/ticket_service.py` |
| 🤖 Sửa plan theo góp ý | llm | gpt-4o-mini |  | `src/agents/plan_revision.py` |
| ⚙️ Chạy SQL template | code |  |  | `src/services/executor.py` |
| 🤖 Chọn biểu đồ | llm |  | `dashboard_llm` · tắt | `src/services/chart_selection.py` |
| 🤖 Business insights có trích dẫn | llm | gpt-4o | `business_insights` · tắt | `src/services/business_insights.py` |
| 🧑 Analyst duyệt báo cáo | human |  |  | `src/services/ticket_service.py` |
| 🤖 Viết lại báo cáo theo góp ý | llm | gpt-4o-mini |  | `src/services/report_regeneration.py` |
| 💬 Báo cáo gửi Manager | io |  |  | `src/services/ticket_service.py` |
