"""Planner guard: every named period lies wholly outside the data → say what data exists (HO1 K20).

"qc năm 2027 của gg có kết quả chưa, nếu chưa thì đưa tôi available data cx đc": the subject is in scope
(a channel / metric), only the period is missing from the data. gpt-4o-mini refused it; the contract answers
with the coverage ask-back ("Dữ liệu hiện có từ 08/2026 đến 11/2026 …"), no year chip. A period only partly
outside (Q3/2026) stays with the post-LLM ``period_coverage_issue``, which knows the metric's domains.
Like ``_unsupported_period_coverage_issue``: once periods, channels and metric labels are removed, only
request / scope words and "is the data there yet" words may remain; any other word ("cập nhật vào hệ thống",
"SELECT … FROM", "từng nhân viên") leaves the question to the LLM.
"""

import logging
import re
from datetime import date

from src.agents import planner_periods  # gọi qua module: test vá planner_periods.data_coverage
from src.agents.planner_metrics import _metric_label_matches, _metric_text, _metric_vocabulary, named_metrics
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_periods import _COVERAGE_ONLY_WORDS, PERIOD_TOKEN, period_coverage_issue, ticket_periods
from src.agents.question_aliases import load_aliases

logger = logging.getLogger("ai20k.planner")

# "có kết quả chưa, nếu chưa thì đưa tôi available data cx đc" — hỏi dữ liệu đã có chưa, không phải yêu cầu khác.
_AVAILABILITY_WORDS = frozenset(
    "có kết quả chưa nếu thì đưa cho tôi mình em available data dữ liệu hiện cx cũng đc được ok qc quảng cáo ads"
    " chi phí doanh thu thế nào ra sao"
    .split()
)


def _names_channel(question: str) -> bool:
    channels = load_aliases().channels
    names = {*channels.keys(), *channels.values()}
    body = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.search(rf"(?<!\w)(?:{body})(?!\w)", question, re.IGNORECASE) is not None


def _only_request_words(question: str) -> bool:
    text = _metric_text(question)
    _, covered = _metric_label_matches(text, _metric_vocabulary(None))
    rest = "".join(" " if any(start <= i < end for start, end in covered) else char for i, char in enumerate(text))
    words = {word.strip("!?;:") for word in PERIOD_TOKEN.sub(" ", rest).replace(",", " ").replace(".", " ").split()}
    return words <= _COVERAGE_ONLY_WORDS | _AVAILABILITY_WORDS


def _outside(window: tuple[date, date], first: date, end: date) -> bool:
    start, stop = window
    return stop <= first or start >= end


def period_outside_coverage_issue(question: str) -> "PlannerAnalysis | None":
    """Return the coverage ask-back when all periods miss the data entirely and a channel / metric is named.

    Example: "chi phí Google năm 2027" → suggestion "Dữ liệu hiện có từ 08/2026 đến 11/2026 — …".
    Skipped after a clarification line, with no explicit period, or when any period overlaps the data.
    """
    if "\n" in question:
        return None
    try:
        periods, _, date_range, _ = ticket_periods(PlannerTicket(question=question), comparing=False)
    except (ValueError, OverflowError):
        return None
    windows = [*periods, *([date_range] if date_range else [])]
    if not windows:
        return None
    coverage = planner_periods.data_coverage()
    first = min(item.first_month for item in coverage.values())
    last = max(item.last_month for item in coverage.values())
    end = date(last.year + last.month // 12, last.month % 12 + 1, 1)
    if not all(_outside(window, first, end) for window in windows):
        return None
    if not (named_metrics(question) or _names_channel(question)) or not _only_request_words(question):
        return None
    logger.info("planner_period_outside_coverage")
    return period_coverage_issue([str(domain) for domain in coverage], windows)
