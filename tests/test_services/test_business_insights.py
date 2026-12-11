import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from eval.gr06_insights import CASES, replay_case
from src.services.business_insights import BusinessInsightService


def _reply(messages):
    claim_refs = list(json.loads(messages[1].content)["verified_claims"])
    return AIMessage(content=json.dumps({"insights": [{"text": "Cần đối chiếu thêm.", "claim_refs": claim_refs[:1]}]}))


@pytest.mark.parametrize(("intent", "metrics", "question"), CASES)
async def test_generate_for_each_intent(intent, metrics, question):
    plan, draft = replay_case(intent, metrics)
    llm = Mock(ainvoke=AsyncMock(side_effect=_reply))
    result = await BusinessInsightService(timeout=1, llm=llm).generate(question, plan, draft.evidence)

    llm.ainvoke.assert_awaited_once()
    payload = json.loads(llm.ainvoke.call_args.args[0][1].content)
    assert payload["scope"]["intent"] == intent.value
    assert payload["approved_plan"]["status"] == "approved"
    assert result.evidence_id
    assert result.insights[0].claim_refs[0] in payload["verified_claims"]
    assert result.insights[0].verdict == "uncertain"


@pytest.mark.parametrize("field", ["text", "next_analysis"])
async def test_known_wrong_share_is_not_marked_supported(field):
    plan, draft = replay_case(CASES[0][0], CASES[0][1])

    def wrong_share(messages):
        claims = json.loads(messages[1].content)["verified_claims"]
        ref, claim = next((ref, claim) for ref, claim in claims.items()
                          if claim["operation"] == "contribution_share" and claim["result_metric"] == "ad_spend")
        subject = claim["operands"][0]["subject"]
        result = {"text": "Một phát hiện cần xác minh.", "claim_refs": [ref]}
        result[field] = f"{subject} chiếm 999% chi phí trong tập báo cáo."
        return AIMessage(content=json.dumps({"insights": [result]}))

    llm = Mock(ainvoke=AsyncMock(side_effect=wrong_share))
    result = await BusinessInsightService(timeout=1, llm=llm).generate(CASES[0][2], plan, draft.evidence)
    assert result.insights[0].verdict == "unsupported"
