"""Layer 5 (skeleton): RAG-SQL — adapt a verified SQL example for questions the templates cannot express.

Flow: question → retrieve the closest SQL examples (``golden/sql``) → LLM drafts one SELECT →
SQL Guard (``rag_sql_guard.check_rag_sql``: sqlglot AST, domain tables / columns, function allowlist,
LIMIT; then the same ``QueryValidator.validate_sql`` the template plans pass) → queue for Analyst review.
A draft is NEVER executed here; running it needs the Analyst approval screen (TODO, UI not built).

Off by default: ``PLANNER_RAG_SQL=1`` wires it into ``TicketService`` for ``unsupported`` tickets,
where it only drafts + queues + counts (``pipeline_monitor``); the ticket the Manager sees is unchanged.
The retriever is keyword overlap for now; swap in embeddings once there are enough approved drafts.
Not free text-to-SQL: the LLM only adapts a retrieved, already-verified example; the main path stays the SQL templates.
"""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable

from src.agents.plan_builder import PlanBuildError, QueryValidator
from src.agents.prompts import load_prompt
from src.agents.query_registry import Domain
from src.agents.rag_sql_guard import RagSqlRejectedError, check_rag_sql
from src.flags import flag
from src.services.llm import LLMBudgetExceededError, LLMKillSwitchError, llm_budget
from src.services.pipeline_monitor import MONITOR

logger = logging.getLogger("ai20k.rag_sql")

SQL_EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "golden" / "sql"
_DOMAIN_PREFIX = {"mkt": Domain.MARKETING, "marketing": Domain.MARKETING, "sales": Domain.SALES}
_WORD = re.compile(r"[a-z_]+")
_FENCE = re.compile(r"^```(?:sql)?\s*|\s*```$", re.IGNORECASE)


def rag_sql_enabled() -> bool:
    """Return True only when flag ``rag_sql`` is on (``PLANNER_RAG_SQL``, default off)."""
    return flag("rag_sql")


@dataclass(frozen=True)
class SqlExample:
    name: str
    domain: Domain
    sql: str


@dataclass(frozen=True)
class SqlDraft:
    question: str
    domain: Domain
    sql: str
    example_names: tuple[str, ...]
    status: str = "awaiting_analyst_review"


def load_sql_examples(directory: Path = SQL_EXAMPLES_DIR) -> list[SqlExample]:
    """Read ``<domain prefix>_*.sql`` files, e.g. ``mkt_spend_by_campaign.sql`` → marketing."""
    examples = []
    for path in sorted(directory.glob("*.sql")):
        domain = _DOMAIN_PREFIX.get(path.stem.split("_", 1)[0])
        if domain is not None:
            examples.append(SqlExample(path.stem, domain, path.read_text(encoding="utf-8").strip()))
    return examples


def retrieve_sql_examples(question: str, examples: list[SqlExample], k: int = 2) -> list[SqlExample]:
    """Rank examples by words shared between the question and the SQL (stub retriever), best first."""
    words = set(_WORD.findall(question.casefold()))
    scored = sorted(examples, key=lambda ex: -len(words & set(_WORD.findall(ex.sql.casefold()))))
    return scored[:k]


@dataclass
class RagSqlDrafter:
    """Draft SQL for a question, check it with the SQL Guard, queue it for an Analyst."""

    llm: Runnable
    validator: QueryValidator
    examples: list[SqlExample] = field(default_factory=load_sql_examples)
    queue: list[SqlDraft] = field(default_factory=list)

    async def draft(self, question: str) -> SqlDraft | None:
        """Return the queued draft, or None when there is no example or the SQL Guard rejects the SQL."""
        nearest = retrieve_sql_examples(question, self.examples)
        if not nearest:
            MONITOR.record("rag_sql", "no_example")
            return None
        domain = nearest[0].domain
        same_domain = [ex for ex in nearest if ex.domain == domain]
        system = load_prompt("rag_sql.md").replace("{{domain}}", domain.value).replace(
            "{{examples}}", "\n\n".join(f"-- {ex.name}\n{ex.sql}" for ex in same_domain),
        )
        # Best effort: the ticket is already saved as ``unsupported``; a draft failure must not turn it into an error.
        try:
            # Same daily budget + kill switch as every other LLM call (LLMKillSwitchError is a budget error).
            await asyncio.to_thread(llm_budget.consume)
        except LLMBudgetExceededError as exc:
            MONITOR.record("rag_sql", "skipped_llm_disabled" if isinstance(exc, LLMKillSwitchError) else "skipped_budget")
            return None
        try:
            response = await self.llm.ainvoke([SystemMessage(content=system), HumanMessage(content=question)])
        except Exception as exc:  # noqa: BLE001 — counted + logged; the Manager's ticket is unaffected
            MONITOR.record("rag_sql", "llm_error")
            logger.warning("rag_sql_llm_error type=%s", type(exc).__name__)
            return None
        sql = _FENCE.sub("", str(response.content).strip())
        try:
            check_rag_sql(domain, sql)
            self.validator.validate_sql(domain, sql)
        except PlanBuildError as exc:
            MONITOR.record("rag_sql", "rejected_by_sql_guard")
            reason = exc.reason if isinstance(exc, RagSqlRejectedError) else type(exc).__name__
            logger.info("rag_sql_rejected domain=%s reason=%s", domain.value, reason)
            return None
        draft = SqlDraft(question, domain, sql, tuple(ex.name for ex in same_domain))
        self.queue.append(draft)
        MONITOR.record("rag_sql", "drafted")
        logger.info("rag_sql_drafted domain=%s examples=%s", domain.value, ",".join(draft.example_names))
        return draft
