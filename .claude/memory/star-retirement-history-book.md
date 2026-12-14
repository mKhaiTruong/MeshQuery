---
name: star-retirement-history-book
description: Retired ★≥5 eval case that fails → strip retirement + reset stars to 0, back to dev set, look up its old rules in the HISTORY BOOK by id
metadata:
  type: feedback
---

Rule (Khuê 2026-12-14) for the star ledger (`eval/stars.py`, `eval/<set>/stars.yaml`):
- A case that is **retired** (★≥5) and then comes out **wrong** in any later live run → immediately lose retirement AND **reset its stars to 0** (must earn 5★ again). Current code still keeps old stars (one ✓ re-retires it) — needs changing.
- When Claude sees this: put the case back into the active dev/smoke set, then look it up **by id** in the **HISTORY BOOK** to recover the rules / guards / prompt lines / commits that once made it pass ("finding lost info"), especially ones removed by a prompt diet.
- HISTORY BOOK = Claude-only reference for retired cases. Do NOT read it at session start; the app never reads it. Open it only when a retired case regresses, and write to it whenever a rule tied to a retired case is removed or changed (rule text + case ids + commit).

**Why:** prompt diet will prune rules that only 5★ cases depend on; if one of those cases breaks later, the reason must be recoverable without re-deriving it.
**How to apply:** file and stars.py change are not built yet (IDEAS item). Build the book before/with the prompt diet. Related: [[meshquery-handoff]], [[eval-overfit-policy]], [[p168-eval-act-as-expected]].
