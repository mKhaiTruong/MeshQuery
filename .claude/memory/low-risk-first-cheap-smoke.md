---
name: low-risk-first-cheap-smoke
description: MeshQuery cost policy — do low-risk strengthening ideas first; after each, smoke on ONE cheap set; full AR12+HO1 only once everything is stable
metadata:
  type: feedback
---

Khuê (2026-12-15, after OpenRouter switch, ~$4.4 credit left): "nên làm những idea có tính đảm bảo, kiểu strengthen hệ thống và ít rủi ro trước. Sau mỗi idea / feature … test sơ qua bằng 1 bộ thôi cho rẻ. khi ổn hết rồi mới nên chạy full".

**Why:** LLM spend is the main constraint; full AR12 + HO1 costs ~$0.5 and ~30 min sequential.
**How to apply:** pick ideas that harden the system and don't change planner behaviour first (tooling, tests, guards, monitoring, docs). After each: pytest + echo ($0); only if the change can affect LLM behaviour, one cheap live smoke (`eval/ar12/smoke26.txt`, ~$0.07, or the active set from the star ledger). Batch the full live AR12 + HO1 run for the end of a series, not per feature. Related: [[meshquery-handoff]], [[p168-eval-act-as-expected]].
