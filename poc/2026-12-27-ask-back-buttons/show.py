"""Print press.py results, one line per case, and the counts the card asks for. Usage: python show.py <part.json> ..."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")
from src.agents.ask_back_buttons import is_prompt  # noqa: E402

METRICS = {"chi phí quảng cáo": "ad_spend", "doanh thu quy gán quảng cáo": "attributed_revenue", "doanh thu đối soát": "reconciled_revenue",
           "ROAS báo cáo": "reported_roas", "ROAS đối soát": "reconciled_roas"}


def wrong(steps):
    """Which pressed buttons the final plan does not follow."""
    plan, bad = steps[-1].get("plan"), []
    if plan is None:
        return bad
    filters = plan["filters"]
    starts = {filters.get("period_start", "")[:7], filters.get("compare_start", "")[:7]}
    for answer in (step["answer"] for step in steps[1:]):
        if answer.startswith("Dùng ") and METRICS.get(answer[5:-1]) not in plan["metrics"]:
            bad.append(answer)
        if not answer.lower().startswith("tuần"):
            bad += [answer for month, year in re.findall(r"áng (\d+)/(\d{4})", answer) if f"{year}-{int(month):02}" not in starts]
        if size := re.match(r"(\d+) chiến dịch (cao|thấp)", answer):
            ranking = plan.get("ranking") or {}
            if (ranking.get("limit"), ranking.get("direction")) != (int(size[1]), "desc" if size[2] == "cao" else "asc"):
                bad.append(answer)
    return bad


rows = [row for path in sys.argv[1:] for row in json.loads(Path(path).read_text(encoding="utf-8"))]
presses = moved = loops = 0
ends, mismatched = {}, []
for row in rows:
    steps = row["steps"]
    for index, after in enumerate(steps[1:], 1):
        presses += 1
        asking = after["status"] == "needs_clarification" and not after["proposal"]
        buttons = [chip for chip in after["chips"] if not is_prompt(chip)]
        again = asking and any(step["chips"] == after["chips"] for step in steps[:index])
        loops += again
        moved += after["status"] == "awaiting_plan_approval" or after["proposal"] or (asking and bool(buttons) and not again)
    last = steps[-1]
    ends[last["status"]] = ends.get(last["status"], 0) + 1
    if bad := wrong(steps):
        mismatched.append((row["id"], bad))
    path = " → ".join(step["answer"] for step in steps[1:])
    if plan := last.get("plan"):
        filters = plan["filters"]
        end = f"{plan['intent']} {plan['metrics']} {filters.get('compare_start', '')} {filters.get('period_start')}..{filters.get('period_end')} {filters.get('channels') or ''} {plan.get('ranking') or ''} {plan.get('threshold') or ''}"
    else:
        end = f"STILL ASKING {last['chips']}"
    print(f"{row['id']} | {row['question'][:80]}\n     {path}\n     = {end}"[:420])
print(f"questions {len(rows)} | presses {presses} | moved on {moved} ({moved / presses:.0%}) | asked again {loops} | end {ends}")
print("plans that do not follow a pressed button:", mismatched or "none")
