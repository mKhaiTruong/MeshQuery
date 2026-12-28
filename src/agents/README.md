# Từ câu hỏi ra kế hoạch

**AI trích, code phán**: AI chỉ điền chỉ số, kỳ, kênh; code quyết định chạy, hỏi lại hay từ chối.

| Bước | File |
|---|---|
| 1. Sửa chữ: viết tắt, lỗi gõ, kỳ | `question_aliases` `metric_typos` `channel_typos` `bare_periods` `channel_retraction` `manager_amount` |
| 2. Chặn trước khi tốn tiền AI | `planner_guards/`, mỗi luật 1 file |
| 3. Nhớ câu cũ, chỉ đổi kỳ | `question_frames` |
| 4. AI đọc câu hỏi | `planner` (cửa vào), `planner_fewshot` `example_retriever` `agentic_rag/` |
| 5. Code phán | `planner_code_decides` `planner_validation` `planner_periods` `planner_channels` `planner_metrics` `channel_split` |
| 6. Kiểm lại AI | `second_opinion` |
| 7. Hỏi lại, từ chối | `ask_back_buttons` `relative_periods` `range_signs` `refusals` `typed_answers` `changed_subject` |
| 8. Dựng kế hoạch | `plan_builder` `template_selector` |
| 9. Analyst góp ý, sửa kế hoạch | `plan_revision*` |

Tắt mặc định: `rag_sql` (AI nháp SQL cho câu lạ), luôn đi qua `rag_sql_guard`.

Xem 1 câu đi qua từng bước: `scripts/trace_question.py`.
