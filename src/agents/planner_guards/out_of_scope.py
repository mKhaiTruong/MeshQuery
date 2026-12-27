"""Guard: the question is about something the app has no number for → say so instead of offering buttons that answer another question.

"sản phẩm nào bán chạy nhất", "tỉ lệ huỷ đơn", "ngày nào chi nhiều nhất" used to get "chỉ số nào?" with five buttons; the first one led to a
plan for a different question 21 times out of 34 (poc/2026-12-27-ladder-live, real LLM). Khuê, 2026-12-27: what we do not have, we say.

Three answers, because they are three different truths (``db/*/init/00_schema.sql``): the data does not exist (products, regions, profit),
the data exists but no approved metric reads it (single days, cancelled orders, refunds, discounts), or the question asks why.
Words: ``catalog/guard_lexicon.yaml``. Runs on accent-stripped text, first line only, like ``unsupported_metric``.
"""

import logging
import re

from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_metrics import named_metrics
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.agents.refusals import NO_CAUSE, NO_DATA, NO_FORMULA, cut, refuse

logger = logging.getLogger("ai20k.planner")

_NO_DATA = word_pattern("no_data")
_NO_FORMULA = word_pattern("no_formula")
_CAUSE = word_pattern("cause")
_MEASURE = word_pattern("measure")
# "top 5 ngày doanh thu cao nhất", "peak spend day", "đơn từ fb huỷ nhiều hơn": có chữ xen giữa nên không viết thành từ vựng được.
_NO_FORMULA_SPREAD = re.compile(
    r"(?<!\w)(?:top\s*\d*\s+(?:\S+\s+){0,2}(?:ngay|days?)|(?:peak|best|worst|highest|lowest)\s+(?:\S+\s+){1,4}day|don\s+(?:\S+\s+){1,3}huy)(?!\w)", re.IGNORECASE,
)
_NET_OF = re.compile(word_pattern("net_of").pattern + r"\s+(?:\S+\s+){0,4}$", re.IGNORECASE)
_PURPOSE = re.compile(r"(?<!\w)(?:để|de)(?!\w)", re.IGNORECASE)
# "sao t11 tụt vậy", "sao chi phí cao thế"; không phải "ra sao", "làm sao", "thế nào". Chữ "sao" đứng đầu câu, hoặc sau một chữ đệm.
_WHY = re.compile(r"^\W*(?:(?:u|ua|oi|e|ma|the|nhung|a)\s+)?(sao)(?!\w)(?!\s+(?:cung|cho|ke|luu))", re.IGNORECASE)
# Tên chiến dịch là chữ của khách: "chiến dịch Giảm giá 11.11", "campaign Sản phẩm mới". "chiến dịch nào bán chạy" thì không phải tên.
_CAMPAIGN_NAME = re.compile(
    r"(?<!\w)(?:chien\s+dich|campaigns?|camp)\s+(?!(?:nao|co|bi|dang|duoc|theo|max|min|top|which|with|has|have|by|per)(?!\w))[\"“'‘]?(?:\S+\s+){0,2}$", re.IGNORECASE,
)


def _asked(pattern: re.Pattern[str], line: str, folded: str, *, unless_after: re.Pattern[str] = _CAMPAIGN_NAME) -> list[str]:
    """What ``pattern`` matches in ``line``, as typed, each once; words that only name a campaign are left out."""
    found: dict[str, str] = {}
    for hit in pattern.finditer(folded):
        before = folded[:hit.start()]
        if not _CAMPAIGN_NAME.search(before) and not unless_after.search(before):
            words = cut(line, *hit.span())
            found.setdefault(words.casefold(), words)
    return list(found.values())


def out_of_scope_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse "sp bán chạy nhất t10", "chi phí từng ngày t10", "sao doanh thu tụt"; pass "doanh thu sau khi trừ hoàn tiền tháng 10"."""
    line = question.split("\n", 1)[0]
    # "doanh thu đối soát từng tuần … để đối chiếu với lịch hoàn tiền": phần sau "để" là mục đích, khi phần trước đã nêu chỉ số.
    if (purpose := _PURPOSE.search(line)) and _MEASURE.search(_strip_accents(line[:purpose.start()])):
        line = line[:purpose.start()]
    folded = _strip_accents(line)
    if words := _asked(_NO_DATA, line, folded):
        return _refuse(NO_DATA, words)
    # "doanh thu gốc trừ giảm giá và hoàn tiền" là định nghĩa của doanh thu đối soát, không phải hỏi tiền hoàn.
    if words := _asked(_NO_FORMULA, line, folded, unless_after=_NET_OF) or _asked(_NO_FORMULA_SPREAD, line, folded, unless_after=_NET_OF):
        return _refuse(NO_FORMULA, words)
    why = _asked(_CAUSE, line, folded) or ([cut(line, *hit.span(1))] if (hit := _WHY.search(folded)) else [])
    # "vì sao ROAS báo cáo khác ROAS đối soát": báo cáo so 2 loại ROAS trả lời đúng câu này.
    if why and not {"reported_roas", "reconciled_roas"} <= set(named_metrics(line)):
        return _refuse(NO_CAUSE, why)
    return None


def _refuse(template: str, words: list[str]) -> PlannerAnalysis:
    logger.info("planner_out_of_scope kind=%s words=%d", {NO_DATA: "no_data", NO_FORMULA: "no_formula"}.get(template, "cause"), len(words))
    return refuse(template, words)
