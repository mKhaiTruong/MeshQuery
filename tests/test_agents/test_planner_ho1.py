"""HO1 "Yellow": câu dễ nhưng code deterministic hỏi lại / đọc sai sau khi LLM đã đọc đúng.

Câu viết TƯƠNG TỰ các mẫu HO1 (K02 K04 K21 K36 K45), không chép nguyên văn. LLM là fixture trả đúng nhãn.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.planner_patterns import resolve_this_year
from src.agents.planner_periods import resolve_periods
from src.agents.query_registry import as_of_date


def provider(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(value)) for value in outputs]))


def _ready(intent, metrics, domains, start, end, **extra):
    filters = {"grain": "month", "period_start": start, "period_end": end, **extra.pop("filters", {})}
    return {"status": "ready", "intent": intent, "domains": domains, "metrics": metrics, "filters": filters,
            "suggestions": [], **extra}


async def _analyze(question, *outputs):
    return (await analyze_ticket(PlannerTicket(question=question), llm=provider(*outputs))).analysis


def test_as_of_year_comes_from_catalog():
    assert as_of_date() == date(2026, 12, 5)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("chi phí t9 năm nay", "chi phí t9 năm 2026", id="nam_nay"),
        pytest.param("chi phi t9 nam nay", "chi phi t9 năm 2026", id="nam_nay_ascii"),
        pytest.param("doanh thu tháng 9 này", "doanh thu tháng 9 năm 2026", id="thang_n_nay"),
        pytest.param("roas t8 này", "roas t8 năm 2026", id="t_n_nay"),
        pytest.param("chi phí tháng này", "chi phí tháng này", id="thang_nay_tuong_doi_giu_nguyen"),
        pytest.param("chi phí năm ngoái", "chi phí năm ngoái", id="nam_ngoai_giu_nguyen"),
    ],
)
def test_resolve_this_year(question, expected):
    assert resolve_this_year(question, 2026) == expected


@pytest.mark.parametrize(
    ("question", "period"),
    [
        pytest.param("roas t9 năm 2026", (date(2026, 9, 1), date(2026, 10, 1)), id="t_nam_yyyy"),
        pytest.param("doanh thu từ t8 đến t9 năm 2026", (date(2026, 8, 1), date(2026, 10, 1)), id="tu_t_den_t"),
    ],
)
def test_t_month_with_nam_year(question, period):
    assert resolve_periods(PlannerTicket(question=question), comparing=False) == (period, None)


async def test_this_year_month_is_ready():
    expected = _ready("query_metric", ["ad_spend"], ["marketing"], "2026-09-01", "2026-10-01", metric_scope="total")
    analysis = await _analyze("tổng chi phí quảng cáo tháng 9 này là bao nhiêu", expected,
                              {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"})
    assert analysis.status == "ready"
    assert str(analysis.filters.period_start) == "2026-09-01"


async def test_cumulative_t_range_this_year_is_ready():
    expected = _ready("query_metric", ["reconciled_revenue"], ["sales"], "2026-08-01", "2026-10-01",
                      metric_scope="total")
    analysis = await _analyze("doanh thu đối soát cộng dồn từ t8 đến t9 năm nay", expected,
                              {"verdict": "match", "metric": "reconciled_revenue", "quote": "doanh thu đối soát"})
    assert analysis.status == "ready"
    assert (str(analysis.filters.period_start), str(analysis.filters.period_end)) == ("2026-08-01", "2026-10-01")


@pytest.mark.parametrize("question", ["so sánh 2 loại roas của gg t9/2026", "cả hai roas của Google tháng 9/2026"])
async def test_both_roas_one_channel_is_roas_gap(question):
    expected = _ready("UC03", ["reported_roas", "reconciled_roas"], ["marketing", "sales"], "2026-09-01",
                      "2026-10-01", filters={"channels": ["google"]})
    analysis = await _analyze(question, expected)
    assert analysis.status == "ready"
    assert analysis.filters.channels == ["google"]


async def test_loai_verb_still_excludes():
    # "loại Google" (động từ) vẫn là loại trừ: LLM trả channels=["google"] thì không được tin là "chỉ lấy".
    expected = _ready("query_metric", ["ad_spend"], ["marketing"], "2026-09-01", "2026-10-01",
                      metric_scope="total", filters={"channels": ["google"]})
    analysis = await _analyze("chi phí quảng cáo tháng 9/2026, loại Google ra", expected)
    assert analysis.status != "ready" or analysis.filters.channels != ["google"]


def _single(metric, channel, domains):
    return _ready("query_metric", [metric], domains, "2026-09-01", "2026-10-01", metric_scope="total",
                  filters={"channels": [channel]})


@pytest.mark.parametrize(
    ("question", "metric", "domains"),
    [
        pytest.param("cho a doanh thu facebook tháng 9/2026", "attributed_revenue", ["marketing"], id="doanh_thu_tron"),
        pytest.param("đưa roas facebook tháng 9/2026 nhé", "reported_roas", ["marketing"], id="roas_tron"),
        pytest.param("roas fb t9 năm 2026", "reconciled_roas", ["marketing", "sales"], id="roas_tron_ds"),
    ],
)
async def test_bare_family_term_asks_metric(question, metric, domains):
    analysis = await _analyze(question, _single(metric, "facebook", domains),
                              {"verdict": "match", "metric": metric, "quote": question})
    assert analysis.status == "needs_clarification"
    assert any(chip.startswith("Dùng ") for chip in analysis.suggestions)


@pytest.mark.parametrize(
    ("question", "metric", "domains"),
    [
        pytest.param("roas đối sát của fb t9 năm 2026", "reconciled_roas", ["marketing", "sales"], id="doi_sat_typo"),
        pytest.param("doanh thu dio691 soát fb tháng 9/2026", "reconciled_revenue", ["sales"], id="vni_soat"),
    ],
)
async def test_typo_qualifier_trusts_llm(question, metric, domains):
    analysis = await _analyze(question, _single(metric, "facebook", domains),
                              {"verdict": "match", "metric": metric, "quote": question})
    assert analysis.status == "ready"
