"""Planner guard: two periods each tied to a different channel ("t10 fb vs t11 tiktok") → unsupported.

The contract applies one channel filter to both periods (prompts/planner.md); the LLM tends to ask
for the year instead of refusing (HO1 K66–K68). K66 also hides the months on purpose ("bỏ data về tháng").
"""

import logging
import re

from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.agents.question_aliases import load_aliases
from src.agents.refusals import SPLIT_CHANNELS, cut, refuse

logger = logging.getLogger("ai20k.planner")

_PERIOD = re.compile(
    r"(?<!\w)(?:(?P<month>t|thang\s*|month\s*)|q|quy\s*)(?P<n>\d{1,2})(?:\s*/\s*\d{2,4})?(?!\w)", re.IGNORECASE,
)
_MAX_GAP_WORDS = 3  # "data Facebook t10", "t10 của Facebook"


def _channel_pattern() -> re.Pattern[str]:
    catalog = load_aliases()
    names = {*catalog.channels.keys(), *catalog.channels.values()}
    body = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)


def split_period_channel_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse when ≥2 (period, channel) pairs differ in both period and channel; 1 channel or 1 period passes."""
    line = question.split("\n", 1)[0]
    first = _strip_accents(line).casefold()
    channels = load_aliases().channels
    marks = sorted(
        [(m.start(), m.end(), "P", ("month" if m["month"] else "quarter", int(m["n"])))
         for m in _PERIOD.finditer(first)]
        + [(m.start(), m.end(), "C", channels.get(m.group(0), m.group(0))) for m in _channel_pattern().finditer(first)]
    )
    pairs, used = [], set()
    for i in range(len(marks) - 1):
        a, b = marks[i], marks[i + 1]
        if a[2] == b[2] or i in used or len(first[a[1]:b[0]].split()) > _MAX_GAP_WORDS:
            continue
        period, channel = (a[3], b[3]) if a[2] == "P" else (b[3], a[3])
        pairs.append((period, channel, cut(line, a[0], b[1])))
        used.update({i, i + 1})
    clash = next(
        ([w1, w2] for k, (p1, c1, w1) in enumerate(pairs) for p2, c2, w2 in pairs[k + 1:] if p1 != p2 and c1 != c2), None
    )
    if clash is None:
        return None
    logger.info("planner_split_period_channel")
    return refuse(SPLIT_CHANNELS, clash)
