"""Second opinions on the Planner, given by the one-pass decision model (``src/services/decisions.py``).

Each returns None when the decision model is off or failed: the Planner then asks its LLM verifier as before.
"""

import logging

from src.services.decisions import decide, read_prompt

logger = logging.getLogger("src.agents.planner")

METRIC_PROMPT, REFUSAL_PROMPT = "metric_decision.md", "refusal_decision.md"
MATCH, UNLISTED = "match", "unlisted"
SURE = 0.9  # gật nhầm = ra số sai: "tiền thuê KOL" được gật là chi phí quảng cáo với 0.76 (2026-12-27); dưới mức này LLM chấm lại


def metric_question(question: str, metric: str, others: list[str], definitions: dict[str, str]) -> tuple[str, dict, dict[str, str]]:
    """Instructions, state and options for "does the question ask for ``metric``?"."""
    instructions, told = read_prompt(METRIC_PROMPT)
    options = {MATCH: told[MATCH].format(metric=metric, definition=definitions[metric])}
    options |= {name: told["other"].format(metric=name, definition=definitions[name]) for name in others}
    options |= {name: told[name] for name in (UNLISTED, "unclear")}
    return instructions, {"question": question.strip(), "planner_metric": metric}, options


async def metric_opinion(question: str, metric: str, others: list[str], definitions: dict[str, str]) -> str | None:
    """Return ``match``, the metric really asked for, ``unlisted`` (a measure not in ``others``) or ``unclear``; None for an unsure ``match``."""
    decision = await decide(*metric_question(question, metric, others, definitions))
    if decision is None:
        return None
    logger.info("planner_metric_decision choice=%s p=%.2f planner_metric=%s", decision.choice, decision.probability, metric)
    return None if decision.choice == MATCH and decision.probability < SURE else decision.choice


async def refusal_opinion(question: str) -> str | None:
    """Return ``out_of_scope`` (the refusal stands) or ``needs_info`` (plan again)."""
    instructions, options = read_prompt(REFUSAL_PROMPT)
    decision = await decide(instructions, {"question": question.strip()}, options)
    if decision is None:
        return None
    logger.info("planner_refusal_decision choice=%s p=%.2f", decision.choice, decision.probability)
    return decision.choice
