"""Junk-input gate (layer 1, before the Planner LLM): a message with no data request → plain ``unsupported``.

Hybrid from POC ``poc/2026-12-14-junk-input-filter`` (round 3b, GO): 0 false blocks / 252 valid questions,
85% of medium + hard junk caught on held-out, 24% of valid questions routed to the agent.

1. Lexicon: no business signal word (``catalog/guard_lexicon.yaml`` › ``junk_signal``) and no period
   ("t10", "q3", "9/2026", "năm ngoái"…) → junk, $0.
2. Signal density (signals / words) < ``DENSITY_THRESHOLD`` → ask the agent (``prompts/junk_gate.md``,
   gpt-4o-mini by default) for one word. Guarded both ends (memory llm-guard-both-ends): the message is wrapped
   in ``<message>`` as data with the tags stripped from it; only ``junk`` / ``data_request`` is accepted and any
   other answer or any error lets the question through to the Planner (fail open: the Planner has its own guards).
3. Dense questions go straight to the Planner.

On by default since live smoke round 4 (POC README): ``PLANNER_JUNK_FILTER=0`` turns it off. ``PLANNER_JUNK_MODEL`` overrides the agent model.
Without an API key the agent step is skipped (mock mode), so only the lexicon step runs.
"""

import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable

from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.agents.prompts import load_prompt
from src.agents.refusals import NOT_A_DATA_QUESTION, refuse
from src.flags import flag, registry
from src.services.pipeline_monitor import MONITOR

logger = logging.getLogger("ai20k.planner")

DENSITY_THRESHOLD = 0.25  # chọn trên dev ở POC vòng 3b (recall kém agent-mọi-câu ≤ 5pp)
DEFAULT_JUNK_MODEL = registry()["junk_model"].default  # nguồn: catalog/flags.yaml
_VERDICTS = ("junk", "data_request")

_B, _E = r"(?<![a-z0-9])", r"(?![a-z0-9])"
_TIME_AFTER = r"(?:\d|nay|ngoai|truoc|roi|sau|toi|qua)"
# Kỳ viết bằng số / tháng tiếng Anh / "năm ngoái", "tuần trước" (không có "năm", "tuần" trần: trùng tên Nam, "cả tuần").
_PERIOD = re.compile(
    _B + r"(?:t\d{1,2}|q[1-4]|\d{1,2}/\d{2,4}|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)" + _E
    + r"|" + _B + r"may\s*\d|\d\s*may" + _E
    + r"|" + _B + r"nam\s*" + _TIME_AFTER
    + r"|" + _B + r"tuan\s*" + _TIME_AFTER + r"|" + _B + r"(?:theo|tung|moi|hang|cac)\s+tuan" + _E
    + r"|(?:nam|thang|t\d{1,2}|quy|q[1-4])[\s./-]*20\d\d|[/.-]20\d\d"
)
_SIGNAL = word_pattern("junk_signal", ascii_boundary=True)


def junk_filter_enabled() -> bool:
    return flag("junk_filter")


def _fold(question: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(question).lower()).strip()


def lexicon_junk(question: str) -> bool:
    """True when the question has no business signal word and no period ("alo, xin chào", "asdkjh")."""
    text = _fold(question)
    return not (_SIGNAL.search(text) or _PERIOD.search(text))


def has_period(question: str) -> bool:
    """True for "t10", "q3", "9/2026", "tuần trước"."""
    return bool(_PERIOD.search(_fold(question)))


def signal_density(question: str) -> float:
    """Signal words + periods per word ("cp fb t10" → 1.0; "hôm nay kẹt xe, fb chán quá" → 1/7)."""
    text = _fold(question)
    words = re.findall(r"[a-z0-9]+", text) or ["x"]
    return (len(_SIGNAL.findall(text)) + len(_PERIOD.findall(text))) / len(words)


def wrap_message(question: str) -> str:
    """Guard in: the message is data inside ``<message>``; tags typed by the user are removed so it cannot close it."""
    body = re.sub(r"</?\s*message\s*>", "", question, flags=re.IGNORECASE)
    return f"<message>\n{body}\n</message>"


def parse_verdict(answer: object) -> str | None:
    """Guard out: exactly ``junk`` or ``data_request`` (quotes / dot tolerated); anything else → None."""
    if not isinstance(answer, str):
        return None
    word = answer.strip().strip(".\"'`").strip().lower()
    return word if word in _VERDICTS else None


def _agent_llm() -> Runnable | None:
    from src.config import get_settings, llm_api_key
    from src.services.llm import get_llm

    if not llm_api_key(get_settings()):
        return None  # mock mode: không gọi API, chỉ lexicon
    model = flag("junk_model")
    return get_llm("classify", max_retries=0, model=model).bind(max_tokens=4)


async def ask_agent(question: str, llm: Runnable | None = None) -> str | None:
    """One-word verdict from the agent, or None (no LLM, budget out, provider error, malformed answer)."""
    from src.services.llm import llm_budget

    metered = llm is None
    try:
        if llm is None and (llm := _agent_llm()) is None:
            return None
        if metered:
            llm_budget.consume()
        response = await llm.ainvoke(
            [SystemMessage(content=load_prompt("junk_gate.md")), HumanMessage(content=wrap_message(question))]
        )
    except Exception as exc:  # gate chỉ là bộ lọc: lỗi gì cũng cho qua planner
        logger.warning("planner_junk_gate_failed reason=%s", type(exc).__name__)
        MONITOR.record("junk_gate", "error")
        return None
    verdict = parse_verdict(getattr(response, "content", None))
    if verdict is None:
        logger.warning("planner_junk_gate_malformed")
        MONITOR.record("junk_gate", "malformed")
    return verdict


async def junk_input_issue(question: str, llm: Runnable | None = None) -> PlannerAnalysis | None:
    """``unsupported`` when the raw question is junk, else None (Planner runs). Caller checks the flag."""
    if lexicon_junk(question):
        stage = "lexicon"
    elif signal_density(question) < DENSITY_THRESHOLD and await ask_agent(question, llm) == "junk":
        stage = "agent"
    else:
        return None
    logger.info("planner_junk_input stage=%s", stage)
    MONITOR.record("guard", f"junk:{stage}")
    return refuse(NOT_A_DATA_QUESTION)
