---
name: eval-config-parity
description: Before blaming LLM/provider for a live regression, check the run's flag config matches the baseline's (report "rag" block)
metadata:
  type: feedback
---

2026-12-15: N82/N54 "regressed" on smoke @4e501b3; a whole investigation was queued (provider drift vs commit). Cause was the run config: `.env` has `PLANNER_RAG_ENABLED=0 PLANNER_RAG_EXAMPLES=0`, baseline ran with both =1. With matching flags the LLM messages were byte-identical to @de0e49a.

**Why:** comparing runs with different configs gives fake regressions and wastes paid reruns.
**How to apply:** first step of any live-regression triage = diff the `rag` / `cascade_model` blocks of the two result JSONs. `act_eval` now runs under a declared profile (`catalog/eval_profiles.yaml`, `--profile`, live default `baseline`, applied over `.env`, recorded as report `"profile"`); when a new flag changes Planner behaviour, pin it in the `baseline` profile. Also check `summary.few_shot_missed` (slow embedding silently drops few-shot). Related: [[meshquery-handoff]], [[low-risk-first-cheap-smoke]], [[clean-config-switches]].
