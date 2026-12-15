"""Guard: question asks for an ad metric the catalog does not have (CPM, CTR, click, reach, …) → unsupported.

Word list: ``catalog/guard_lexicon.yaml`` key ``unsupported_metric``. A word that later appears in
``catalog/knowledge/metrics.yaml`` (title / alias / metric id) is dropped automatically, so adding CTR to the
catalog switches this guard off for CTR without touching the lexicon. Runs on accent-stripped text (HO1 L10).
"""

import logging
import re
from functools import cache
from pathlib import Path

import yaml

from src.agents.planner_guards.lexicon import _lexicon, compile_words
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

METRICS_PATH = Path(__file__).resolve().parents[3] / "catalog" / "knowledge" / "metrics.yaml"


def _fold(text: str) -> str:
    return " ".join(_strip_accents(text).casefold().replace("_", " ").split())


@cache
def catalog_metric_text() -> str:
    """Folded titles, aliases and ids of every catalog metric, one per line."""
    documents = yaml.safe_load(METRICS_PATH.read_text(encoding="utf-8"))["documents"]
    texts = []
    for document in documents:
        texts.append(document.get("title", ""))
        texts.extend(alias["text"] for alias in document.get("aliases", []))
        texts.extend(document.get("related_metrics", []))
    return "\n".join(_fold(text) for text in texts)


def unsupported_words(catalog_text: str | None = None) -> list[str]:
    """Lexicon words that no catalog metric covers (whole-word match against the catalog text)."""
    catalog_text = catalog_metric_text() if catalog_text is None else catalog_text
    return [
        word for word in _lexicon()["unsupported_metric"]
        if not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", catalog_text)
    ]


@cache
def _pattern() -> re.Pattern[str] | None:
    words = unsupported_words()
    return compile_words(words) if words else None


def unsupported_metric_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse "CPM và CTR của gg tháng 10/2026", "luot click fb t10"; pass "chi phí quảng cáo tháng 10"."""
    pattern = _pattern()
    if pattern is None:
        return None
    hit = pattern.search(_strip_accents(question.split("\n", 1)[0]))
    if hit is None:
        return None
    logger.info("planner_unsupported_metric term=%s", hit.group(0).casefold())
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
