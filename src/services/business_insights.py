"""Optional Business Insights for a draft backed by an approved evidence snapshot."""

import asyncio
import json
import logging
import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, ConfigDict, Field

from src.agents.prompts import load_prompt
from src.models.schemas import (
    BusinessInsight,
    BusinessInsights,
    EvidenceBundle,
    InsightContent,
    InsightOperand,
    InsightVerdict,
    QueryPlan,
    QueryPlanStatus,
)
from src.services.insight_numbers import unverified_numbers
from src.services.llm import LLMBudgetExceededError, get_llm, llm_budget
from src.services.verified_claim_catalog import VerifiedClaimCatalog, build_verified_claim_catalog

logger = logging.getLogger(__name__)

SYNTHESIS_EXAMPLES = Path(__file__).resolve().parents[2] / "prompts" / "verified_claim_synthesis_examples.json"

DEFINITIONS = {
    "ad_spend": "Chi phí quảng cáo, đơn vị VND.",
    "attributed_revenue": "Doanh thu ghi nhận theo Marketing, đơn vị VND.",
    "reconciled_revenue": "Doanh thu từ Sales theo quy tắc đối soát, đơn vị VND.",
    "reported_roas": "Doanh thu Marketing trên chi phí quảng cáo.",
    "reconciled_roas": "Doanh thu Sales trên chi phí quảng cáo.",
}
LIMITS = (
    "Chỉ dùng các kỳ, đối tượng, tập kết quả và nguồn trong plan đã duyệt.",
    "Catalog là tập claim chọn lọc, không đại diện cho toàn bộ quan sát hoặc thứ hạng.",
    "Evidence không xác lập nguyên nhân, lợi nhuận hoặc hiệu quả phân bổ ngân sách.",
)


class Synthesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    insights: tuple[InsightContent, ...] = Field(max_length=16)


def parse_synthesis(content: str, claim_ids: set[str]) -> Synthesis:
    """Validate the output contract and references, independently of prose entailment."""
    parsed = Synthesis.model_validate_json(content)
    if any(ref not in claim_ids for item in parsed.insights for ref in item.claim_refs):
        raise ValueError("unknown_claim_reference")
    return parsed


def build_messages(payload: dict) -> list[SystemMessage | HumanMessage]:
    # Substitute only trusted static assets here. Manager and catalog data stay in the human message.
    examples = json.loads(SYNTHESIS_EXAMPLES.read_text(encoding="utf-8"))
    prompt = load_prompt("verified_claim_synthesis.md").replace(
        "{{schema}}", json.dumps(Synthesis.model_json_schema(), ensure_ascii=False, separators=(",", ":")),
    ).replace("{{examples}}", json.dumps(examples, ensure_ascii=False, separators=(",", ":")))
    return [
        SystemMessage(content=prompt),
        HumanMessage(content=json.dumps(payload, ensure_ascii=False, separators=(",", ":"))),
    ]


def build_payload(question: str, plan: QueryPlan, catalog: VerifiedClaimCatalog) -> dict:
    """Keep verified values and limitations while avoiding repeated raw evidence."""
    facts = {
        fact.fact_id: fact.model_dump(mode="json", exclude={"fact_id", "scope", "provenance"}, exclude_none=True)
        for fact in catalog.facts
    }
    claims = {}
    for claim in catalog.claims:
        claims[claim.claim_id] = claim.model_dump(
            mode="json", exclude={"claim_id", "fact_ids", "evidence_id", "operands"}, exclude_none=True,
        ) | {"operands": [facts[ref] for ref in claim.fact_ids]}
    used_metrics = set(plan.metrics) | {fact.metric for fact in catalog.facts}
    return {
        "question": question,
        "approved_plan": plan.model_dump(mode="json", include={"status", "revision", "metrics", "params"}),
        "scope": catalog.scope.model_dump(mode="json", exclude={"plan_key"}, exclude_none=True),
        "verified_claims": claims,
        "business_definitions": {metric: definition for metric, definition in DEFINITIONS.items() if metric in used_metrics},
        "evidence_limits": LIMITS,
    }


_SHARE = re.compile(
    r"([a-z0-9][a-z0-9_-]*) chiếm (\d+(?:[,.]\d+)?)% "
    r"(chi phí|doanh thu marketing) (?:của|trong) tập báo cáo[.]?",
    re.IGNORECASE,
)


def _contradicts_verified_share(text: str, refs: tuple[str, ...], catalog: VerifiedClaimCatalog) -> bool:
    """Recognize a closed form only when the cited operands bind unambiguously."""
    match = _SHARE.fullmatch(text.strip())
    if match is None or len(catalog.scope.periods) != 1:
        return False
    subject, amount, label = match.groups()
    metric = {"chi phí": "ad_spend", "doanh thu marketing": "attributed_revenue"}[label.casefold()]
    expected = set()
    for claim in catalog.claims:
        if (claim.claim_id not in refs or claim.operation != "contribution_share" or len(claim.operands) != 2
                or claim.expected is None or claim.expected.state != "observed" or claim.expected.value is None):
            continue
        member, total = claim.operands
        if (member.subject.casefold() == subject.casefold() and member.metric == total.metric == metric
                and member.periods == total.periods == catalog.scope.periods
                and total.subject == "all_campaigns"):
            expected.add(claim.expected.value * 100)
    # Allow for displayed rounding and the catalog's six-place ratio rounding.
    shown = Decimal(amount.replace(",", "."))
    tolerance = Decimal("0.5").scaleb(shown.as_tuple().exponent) + Decimal("0.00005")
    return len(expected) == 1 and all(abs(value - shown) > tolerance for value in expected)


def insight_verdict(insight: InsightContent, catalog: VerifiedClaimCatalog) -> InsightVerdict:
    refs = tuple(claim.claim_id for claim in catalog.claims)
    fields = [field for field in (insight.text, insight.next_analysis) if field is not None]
    if any(_contradicts_verified_share(field, refs, catalog) for field in fields):
        return "unsupported"
    # Không bịa số: mọi con số trong văn xuôi phải là (làm tròn của) 1 giá trị catalog (src/services/insight_numbers.py).
    if any(unverified_numbers(field, catalog) for field in fields):
        return "unsupported"
    # Valid references verify structured claims. Analyst review will assess the prose.
    return "uncertain"


def insight_content_hash(insight: InsightContent) -> str:
    """Hash nội dung DA thấy (text, next_analysis, claim_refs); verify phải gửi đúng hash này."""
    payload = json.dumps(
        insight.model_dump(mode="json", include={"text", "next_analysis", "claim_refs"}),
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def insight_operands(refs: tuple[str, ...], catalog: VerifiedClaimCatalog) -> tuple[InsightOperand, ...]:
    claims = {claim.claim_id: claim for claim in catalog.claims}
    return tuple(
        InsightOperand(claim_ref=ref, subject=operand.subject, metric=operand.metric, periods=operand.periods)
        for ref in refs if ref in claims for operand in claims[ref].operands
    )


def bind_insights(
    insights: BusinessInsights, *, report_id: str, revision: int, catalog: VerifiedClaimCatalog,
) -> BusinessInsights:
    """Gắn insight vào 1 revision của draft; mọi xác minh cũ mất hiệu lực (review_status=pending)."""
    return insights.model_copy(update={"insights": tuple(
        item.model_copy(update={
            "insight_id": item.insight_id or uuid5(NAMESPACE_URL, f"{report_id}/{revision}/{index}").hex,
            "report_revision": revision,
            "content_hash": insight_content_hash(item),
            "review_status": "pending",
            "verification": None,
            "operands": insight_operands(item.claim_refs, catalog),
        }) for index, item in enumerate(insights.insights)
    )})


class BusinessInsightService:
    """Generate at most one optional draft supplement from verified claims."""

    def __init__(self, *, timeout: float, llm: Runnable | None = None, stub: bool = False):
        self._timeout = timeout
        self._llm = RunnableLambda(lambda _: AIMessage(content='{"insights":[]}')) if stub else llm

    async def generate(
        self, question: str, plan: QueryPlan, evidence: EvidenceBundle, *,
        feedback: str | None = None, current_insights: tuple[InsightContent, ...] = (),
    ) -> BusinessInsights | None:
        if plan.status != QueryPlanStatus.APPROVED:
            return None
        try:
            catalog = build_verified_claim_catalog(plan, evidence)
            if not catalog.claims:
                return None
            payload = build_payload(question, plan, catalog)
            if feedback is not None:
                payload["analyst_feedback"] = feedback
                payload["current_insights"] = [
                    item.model_dump(include={"text", "next_analysis", "claim_refs"})
                    for item in current_insights
                ]
            messages = build_messages(payload)
            llm = self._llm
            if llm is None:
                llm = get_llm("generate", max_retries=0).bind(response_format={"type": "json_object"})
                await asyncio.to_thread(llm_budget.consume)
            reply = await asyncio.wait_for(llm.ainvoke(messages), timeout=self._timeout)
            if reply.response_metadata.get("finish_reason") in {"length", "content_filter"}:
                return None
            synthesis = parse_synthesis(reply.content, {claim.claim_id for claim in catalog.claims})
            if not synthesis.insights:
                return None
            return BusinessInsights(
                evidence_id=catalog.evidence_id,
                insights=tuple(
                    BusinessInsight(**item.model_dump(), verdict=insight_verdict(item, catalog))
                    for item in synthesis.insights
                ),
            )
        except LLMBudgetExceededError:
            if feedback is not None:
                raise
            logger.info("Business Insights skipped because the daily LLM budget was reached")
        except Exception as exc:
            # The optional supplement must not prevent Gate 2 review of a verified baseline.
            logger.warning("Business Insights unavailable (%s)", type(exc).__name__)
        return None
