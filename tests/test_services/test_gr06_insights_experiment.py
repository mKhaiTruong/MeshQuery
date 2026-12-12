"""GR06 stays offline and treats generated prose as unverified."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from eval.gr06_insights import CASES, _references, replay_case, run_case
from src.services.analytical_facts import build_analytical_facts


@pytest.mark.parametrize(("intent", "metrics", "question"), CASES)
async def test_synthesis_reuses_verified_facts_and_rejects_wrong_numbers(intent, metrics, question):
    plan, draft = replay_case(intent, metrics)
    snapshot = draft.model_dump()
    verified = build_analytical_facts(plan, draft.evidence)
    ref, fact = next(
        (ref, fact) for ref, fact in _references(verified).items()
        if fact.measure is not None and fact.measure.state == "observed"
    )
    claim = {"operation": "assertion", "relation": "asserts", "fact_ids": [ref]}
    content = {"insights": [
        {"text": "Văn xuôi có thể sai dù claim đúng.", "supporting_fact_ids": [fact.fact_id],
         "claims": [claim | {"expected": fact.measure.model_dump(mode="json")}]},
        {"text": "Sai số.", "supporting_fact_ids": [ref],
         "claims": [claim | {"expected": {"value": str(fact.measure.value + 1)}}]},
        {"text": "Sai tham chiếu.", "supporting_fact_ids": ["fake"],
         "claims": [claim | {"expected": fact.measure.model_dump(mode="json")}]},
    ]}
    llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content=json.dumps(content))))

    result = await run_case(question, plan, draft, llm)

    llm.ainvoke.assert_awaited_once()
    assert result["calls"] == 1
    assert [item["structured_pass"] for item in result["insights"]] == [True, False, False]
    assert result["insights"][2]["claim_checks"][0]["passed"]
    assert result["insights"][0]["supporting_fact_ids"] == [fact.fact_id]
    assert result["insights"][0]["claims"][0]["operands"][0]["provenance"]
    assert result["prose_grounding"] == "not_automatically_evaluated"
    assert draft.model_dump() == snapshot


async def test_invalid_json_has_no_retry_and_keeps_baseline():
    intent, metrics, question = CASES[0]
    plan, draft = replay_case(intent, metrics)
    llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content="{")))

    result = await run_case(question, plan, draft, llm)

    llm.ainvoke.assert_awaited_once()
    assert result["error"]["stage"] == "structured_output"
    assert result["insights"] == [] and result["baseline"] == draft.summary_text


async def test_valid_empty_result_and_offline_replay():
    intent, metrics, question = CASES[0]
    plan, draft = replay_case(intent, metrics)
    llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content='{"insights":[]}')))

    offline = await run_case(question, plan, draft)
    empty = await run_case(question, plan, draft, llm)

    assert offline["calls"] == 0
    assert empty["calls"] == 1 and "error" not in empty
    assert offline["insights"] == empty["insights"] == []
