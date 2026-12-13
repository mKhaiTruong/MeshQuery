---
name: p168-eval-act-as-expected
description: "P-168 planner eval — PASS = \"act as expected\" (ask back / chip / propose&confirm count); Green/Yellow/Red difficulty buckets and experiment success rule"
metadata:
  node_type: memory
  type: feedback
  originSessionId: 5ed85253-fb16-4ba5-8832-c22bdfd3baa2
  modified: 2026-12-11T16:51:50.868Z
---

For P-168 held-out evals (AR12 onward), a case PASSES when the app **acts as expected**: some cases should ask back, some should offer chips, some should PROPOSE & CONFIRM (#120 proposal) — not only exact `ready` plans.

Tag every case by difficulty against current code:
- **Green (Dễ)**: passes with current code.
- **Yellow (Vừa)**: obviously easy question, but code fails because of some logic bug.
- **Red (Khó)**: app is fragile here — very heavy abbreviation, or generally wrong cases that are hard to fix.

Experiment success rule (overrides plain "beat baseline" from global workflow for this project):
- FAIL if any Green case becomes Yellow/Red.
- Yellow→Red is NOT automatically a failure (the Yellow may really be hard; app may have overfit).
- Many Yellow/Red→Green = success.

**Why:** user (2026-12-11) has already tried many diverse approaches; ideas are running out, so the goal now is to make the app handle as many cases as possible — overfitting to the set is acceptable.
**How to apply:** report per-case color diff (before/after) for every experiment, not only aggregate accuracy. Related: [[p168-root-emp-workflow]].
