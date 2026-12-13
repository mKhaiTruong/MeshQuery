---
name: eval-overfit-policy
description: Decision on tuning code/regex to AR12 — allowed at concept level with paraphrase tests; track a dev vs held-out gap
metadata:
  type: project
---

2026-12-13 decision (user asked, agreed to "chốt"): fitting the app to users' Vietnamese phrasing is accepted (no weights are trained, but tuning on AR12 makes AR12 a dev set — adaptive overfitting, cf. Dwork 2015 reusable holdout, Recht 2019 ImageNet v2).

Rules for every code/regex/prompt fix:
- Write it at **concept level**: a product policy ("arithmetic on results → unsupported", "forecast → unsupported") or a mechanism bug fix (accent folding, "tru <kênh>"), never a patch matching one AR12 sentence.
- Ship with 3–5 **paraphrases not in AR12** (must pass) + controls that must not fire; scan all eval/test questions for false positives.
- Domain lexicon (cp, qc, t11/26, gg) is knowledge, not overfitting, as long as it reflects real users.
- Metric to add: **generalization gap = PASS AR12 − PASS on a fresh held-out set**; held-out is run only at milestones, never tuned on, and becomes a dev set once used.

**Why:** user worried that regex fixes don't generalize; wanted a standing policy instead of re-debating.
**How to apply:** follow for N55 and later fixes; push the "Bộ held-out mới" idea when AR12 nears saturation. Related: [[p168-eval-act-as-expected]].
