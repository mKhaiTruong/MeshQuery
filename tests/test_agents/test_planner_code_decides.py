"""PLANNER_CODE_DECIDES: LLM extracts slots, code decides READY vs ask-back.

Questions are written like HO1 K02 K04 K36 (not verbatim). The LLM fixture asks back while
filling the slots it read; code must overrule only when every READY check passes.
"""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerTicket, analyze_ticket
from src.models.schemas import PlannerStatus

ROAS_DOMAINS = ["marketing", "sales"]


def provider(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(value)) for value in outputs]))


def _ask(intent, metrics, domains, start, end, chips=("Dùng ROAS đối soát.", "Dùng ROAS báo cáo."), **extra):
    filters = {"grain": "month", "period_start": start, "period_end": end, **extra.pop("filters", {})}
    return {"status": "needs_clarification", "intent": intent, "domains": domains, "metrics": metrics,
            "filters": filters, "suggestions": list(chips), **extra}


VERIFY_OK = {"verdict": "match", "metric": "reconciled_roas", "quote": "roas đối sát"}


async def _analyze(question, *outputs):
    return (await analyze_ticket(PlannerTicket(question=question), llm=provider(*outputs))).analysis


@pytest.fixture
def code_decides(monkeypatch):
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "1")


@pytest.mark.usefixtures("code_decides")
async def test_reconciled_roas_threshold_is_ready():  # K36-like
    out = _ask("filter_metric", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               threshold={"operator": "lt", "value": "1.2", "unit": "ratio"})
    result = await _analyze("roas ds dưới 1.2 t9 năm nay", out)
    assert result.status == PlannerStatus.READY
    assert result.intent == "filter_metric" and result.metrics == ["reconciled_roas"]


@pytest.mark.usefixtures("code_decides")
async def test_two_roas_kinds_is_uc03_ready():  # K04-like
    out = _ask("UC03", ["reported_roas", "reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               filters={"channels": ["tiktok"]})
    result = await _analyze("so 2 loại roas của tiktok t9.2026", out)
    assert result.status == PlannerStatus.READY
    assert result.intent == "UC03"


@pytest.mark.usefixtures("code_decides")
async def test_misspelled_reconciled_roas_is_ready():  # K02-like ("đối sát")
    out = _ask("query_metric", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01", metric_scope="total")
    result = await _analyze("xem roas đối sát t9 năm nay", out, VERIFY_OK)
    assert result.status == PlannerStatus.READY
    assert result.metrics == ["reconciled_roas"]


@pytest.mark.usefixtures("code_decides")
async def test_bare_roas_keeps_ask_back():
    out = _ask("query_metric", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01", metric_scope="total")
    result = await _analyze("roas t9 năm 2026", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION


@pytest.mark.usefixtures("code_decides")
async def test_missing_year_keeps_ask_back():
    out = _ask("filter_metric", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               chips=("Tháng 9 năm nào?",), threshold={"operator": "lt", "value": "1", "unit": "ratio"})
    result = await _analyze("roas đối soát dưới 1 tháng 9", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION


@pytest.mark.usefixtures("code_decides")
async def test_ask_back_without_slots_is_kept():
    out = {"status": "needs_clarification", "intent": None, "domains": [], "metrics": [], "filters": None,
           "suggestions": ["Bạn muốn xem kỳ nào?"]}
    result = await _analyze("roas đối soát", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION


async def test_flag_off_keeps_llm_ask_back(monkeypatch):
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "0")
    out = _ask("filter_metric", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               threshold={"operator": "lt", "value": "1.2", "unit": "ratio"})
    result = await _analyze("roas ds dưới 1.2 t9 năm nay", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION


async def test_slot_instruction_only_with_flag(monkeypatch):
    from src.agents.planner_code_decides import SLOT_INSTRUCTION

    for flag, expected in (("0", False), ("1", True)):
        monkeypatch.setenv("PLANNER_CODE_DECIDES", flag)
        llm = provider({"status": "unsupported", "intent": None, "domains": [], "metrics": [], "filters": None,
                        "suggestions": []})
        await analyze_ticket(PlannerTicket(question="viết thơ về mèo"), llm=llm)
        system = llm.ainvoke.call_args.args[0][0].content
        assert (SLOT_INSTRUCTION in system) is expected


# Replay of real live outputs (@d58cfc4 smoke): LLM fills slots but picks the wrong intent.
@pytest.mark.usefixtures("code_decides")
async def test_compare_two_roas_one_period_becomes_uc03():  # K04-like: "compare" → compare_period
    out = _ask("compare_period", ["reported_roas", "reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               chips=("Vui lòng cung cấp kỳ đối chiếu.",), filters={"channels": ["tiktok"]})
    result = await _analyze("compare 2 loại roas của tiktok vào t9.2026", out)
    assert result.status == PlannerStatus.READY
    assert result.intent == "UC03"


@pytest.mark.usefixtures("code_decides")
async def test_compare_one_roas_without_base_keeps_ask_back():
    out = _ask("compare_period", ["reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               chips=("Vui lòng cung cấp kỳ đối chiếu.",))
    result = await _analyze("so sánh roas đối soát t9.2026", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION


@pytest.mark.usefixtures("code_decides")
async def test_misspelled_single_roas_uc03_becomes_query_metric():  # K02-like: "đối sát" + LLM picks UC03
    out = _ask("UC03", ["reported_roas", "reconciled_roas"], ROAS_DOMAINS, "2026-09-01", "2026-10-01",
               chips=("Vui lòng xác nhận ngưỡng low_ratio.",), filters={"channels": ["email"]})
    result = await _analyze("check roas đối sát của email t9 năm nay", out, VERIFY_OK)
    assert result.status == PlannerStatus.READY
    assert result.intent == "query_metric" and result.metrics == ["reconciled_roas"]


@pytest.mark.usefixtures("code_decides")
async def test_broken_slots_on_ask_back_keep_ask_back_not_502():  # live K84 K85: 502 after slots were filled
    out = _ask("query_metric", ["roas"], ["marketing"], "2026-11-01", "2026-12-01",
               chips=("ROAS báo cáo hay ROAS đối soát?",))
    result = await _analyze("need roas tik-tok t11.2026", out)
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION
    assert result.suggestions


async def test_broken_slots_without_flag_still_rejected(monkeypatch):
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "0")
    from src.agents.planner import PlannerError

    bad = _ask("query_metric", ["roas"], ["marketing"], "2026-11-01", "2026-12-01", chips=("ROAS nào?",))
    with pytest.raises(PlannerError):
        await _analyze("need roas tik-tok t11.2026", bad, bad)
