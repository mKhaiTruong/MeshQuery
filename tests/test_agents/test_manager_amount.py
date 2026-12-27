"""Số tiền Manager cộng / trừ vào kết quả (AR12 N83): code tách khỏi câu, LLM không thấy, plan giữ đúng số."""

import json
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.manager_amount import AMOUNT_NOT_SUPPORTED, split_manager_amount
from src.agents.plan_builder import PlanBuildError, build_query_plan
from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.planner_guards.arithmetic import arithmetic_adjustment_issue
from src.agents.question_aliases import normalize_question
from src.models.manager_amount import ManagerAmount
from tests.test_agents.plan_revision.support import classifier, revise

SPEND = "chi phí quảng cáo tháng 10/2026"
READY = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"], "metric_scope": "total",
    "filters": {"grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01"}, "suggestions": [],
}


@pytest.fixture
def guard():
    return Mock(estimate_rows=Mock(return_value=10))


@pytest.mark.parametrize(("question", "asked", "said", "note"), [
    (f"Tính {SPEND} trừ đi 20 triệu ngân sách dự phòng.", f"Tính {SPEND}.", "trừ 20.000.000đ", "ngân sách dự phòng"),
    ("chi phi ads t10/2026 tru di 5 trieu", SPEND, "trừ 5.000.000đ", None),
    (f"{SPEND} bớt 1 tỷ rưỡi", SPEND, "trừ 1.500.000.000đ", None),
    (f"{SPEND} trừ 20.000.000đ tiền phạt nhé", SPEND, "trừ 20.000.000đ", "tiền phạt"),
    (f"{SPEND} trừ 20.000.000", SPEND, "trừ 20.000.000đ", None),
    (f"{SPEND} trừ 20 triệu thì còn lại bao nhiêu?", f"{SPEND} là bao nhiêu?", "trừ 20.000.000đ", None),
    ("chi phí quảng cáo sau khi trừ 20 triệu tháng 10/2026, không tính Google", f"{SPEND}, không tính Google", "trừ 20.000.000đ", None),
    ("cộng thêm 5 triệu vào doanh thu quy gán Facebook tháng 9/2026", "doanh thu quy gán Facebook tháng 9/2026", "cộng 5.000.000đ", None),
    (f"{SPEND} cộng 20 triệu chi phí nhân sự", SPEND, "cộng 20.000.000đ", "chi phí nhân sự"),
    # Câu trả lời của các lượt hỏi lại giữ nguyên; "5m" chỉ thành tiền khi Manager đã bấm "Đúng, 5m là 5 triệu".
    ("doanh thu tháng 10 trừ 20 triệu\nDoanh thu đối soát", "doanh thu tháng 10\nDoanh thu đối soát", "trừ 20.000.000đ", None),
    (f"{SPEND} trừ 5m\nĐúng, 5m là 5 triệu", SPEND, "trừ 5.000.000đ", None),
])
def test_amount_is_taken_out_of_the_question(question, asked, said, note):
    base, amount = split_manager_amount(normalize_question(question))
    assert (base, amount.phrase, amount.note) == (asked, said, note)


@pytest.mark.parametrize("question", [
    "doanh thu tháng 9/2026 cộng thêm 10% thuế",
    "So sánh cp qc t8 và t9/2026, trừ 10tr của Facebook khỏi kết quả tháng 9.",
    "So sánh chi phí quảng cáo tháng 8 và tháng 9/2026, trừ 10 triệu",
    f"{SPEND} trừ 20 triệu của Facebook",
    f"{SPEND} trừ 20 triệu mỗi chiến dịch",
    f"{SPEND} trừ 20 triệu ngân sách tháng 9/2026",
    f"{SPEND} trừ 20-30 triệu",
    f"{SPEND} trừ 20 triệu cộng 5 triệu",
    f"{SPEND} trừ 1 tỷ 200 triệu",
    f"{SPEND} trừ 1.500 triệu",  # 1,5 triệu hay 1,5 tỷ?
    f"{SPEND} trừ 20 ngân sách dự phòng",  # "ngân" không phải "ngàn"
    f"{SPEND} tổng cộng 20 triệu đúng không",
    f"{SPEND} không trừ 20 triệu dự phòng",
    "roas đối soát tháng 10/2026 trừ 20 triệu",
])
def test_what_cannot_be_read_for_sure_is_refused_not_guessed(question):
    question = normalize_question(question)
    assert split_manager_amount(question) == (question, None)
    assert arithmetic_adjustment_issue(question).unsupported_message.endswith(AMOUNT_NOT_SUPPORTED[1:])  # chữ đầu câu viết thường sau phần trích


@pytest.mark.parametrize("question", ["cp ads t10 so voi t11/26, tru kenh gg", "Top 5 chiến dịch tháng 11/2026 trừ 2 chiến dịch Email"])
def test_excluding_channels_or_campaigns_is_not_an_amount(question):
    question = normalize_question(question)
    assert split_manager_amount(question) == (question, None) and arithmetic_adjustment_issue(question) is None


def llm(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(item)) for item in outputs]))


MATCH = {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}


async def analyze(question, *outputs):
    model = llm(*outputs)
    run = await analyze_ticket(PlannerTicket(question=question), llm=model)
    return run.analysis, " ".join(str(call.args[0][-1].content) for call in model.ainvoke.await_args_list)


async def test_llm_never_sees_the_amount_and_the_plan_carries_it(guard):
    # LLM để scope "campaign": trừ vào 1 con số thì vẫn là số tổng.
    analysis, sent = await analyze(f"Tính {SPEND} trừ đi 20 triệu dự phòng.", READY | {"metric_scope": "campaign"}, MATCH)
    assert "20 triệu" not in sent and "dự phòng" not in sent and "Tính chi phí quảng cáo tháng 10/2026." in sent
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100).plan
    assert plan.operations[-1].args == {
        "metric": "ad_spend", "scope": "total", "adjustment": {"op": "subtract", "amount": "20000000", "note": "dự phòng"},
    }
    assert plan.summary.endswith("kỳ 2026-10, trừ 20.000.000đ.")

    revised = await revise(guard, plan, "Chỉ lấy TikTok", classifier(channels=["TikTok"]), revision=plan.revision + 1)
    assert revised.plan.params.channels == ["tiktok"]
    assert revised.plan.operations[-1].args == plan.operations[-1].args  # Analyst đổi kênh, phép tính của Manager vẫn còn


async def test_a_question_without_an_amount_gets_none(guard):
    analysis, _ = await analyze(f"Tính {SPEND}.", READY, MATCH)
    assert analysis.amount is None
    assert "adjustment" not in build_query_plan(analysis, validator=guard, max_rows_scanned=100).plan.operations[-1].args


@pytest.mark.parametrize("question", [f"{SPEND} từng chiến dịch, trừ 20 triệu"])
async def test_amount_on_many_numbers_is_refused(question):
    analysis, _ = await analyze(question, READY | {"metric_scope": "campaign"}, MATCH)
    assert analysis.status == "unsupported" and analysis.unsupported_message == AMOUNT_NOT_SUPPORTED


async def test_plan_builder_rejects_an_amount_on_a_table(guard):
    analysis, _ = await analyze(f"Tính {SPEND}.", READY, MATCH)
    table = analysis.model_copy(update={"metric_scope": "campaign"}).with_amount(ManagerAmount(op="add", amount=Decimal(5)))
    with pytest.raises(PlanBuildError, match="invalid_capability_parameters"):
        build_query_plan(table, validator=guard, max_rows_scanned=100)
