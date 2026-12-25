"""Góp ý gõ như Khuê gõ thật (2026-12-25: "góp ý: đổi sang tháng 10.2026" bị đẩy sang AI) được đọc như câu hỏi của Manager."""

import json
from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest

from src.models.schemas import PlannerStatus
from tests.test_agents.plan_revision.support import classifier, initial_plan, revise

NOVEMBER = (date(2026, 11, 1), date(2026, 12, 1))


@pytest.mark.parametrize("feedback", [
    "góp ý: đổi sang tháng 11.2026", "Góp ý đổi sang 11/2026", "gop y: doi sang thang 11.2026", "feedback - t11.26",
    "đổi sang 11/2026", "đổi sang t11.26", "đổi sang t11-2026", "đổi sang tháng 11/26", "doi sang thang 11/2026",
    "chuyển qua tháng 11/2026 nhé", "cho mình tháng 11/2026 đi", "lấy tháng 11/2026 ạ", "change to 11/2026",
])
async def test_period_only_requests_never_need_the_ai(guard, feedback):
    llm = Mock(ainvoke=AsyncMock())
    built = await revise(guard, initial_plan(guard), feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    assert (built.plan.params.period_start, built.plan.params.period_end) == NOVEMBER
    assert built.plan.params.channels == ["Meta"]  # chỉ đổi kỳ


async def test_a_bare_period_follows_the_open_plan(guard):
    """ "37/2026" trên plan đang xem theo tuần là tuần 37; Manager thì phải bấm chọn, Analyst thấy ngay trên plan."""
    llm = Mock(ainvoke=AsyncMock())
    plan = initial_plan(guard)
    week = plan.model_copy(update={"params": plan.params.model_copy(update={
        "grain": "week", "period_start": date(2026, 8, 31), "period_end": date(2026, 9, 7)})})
    built = await revise(guard, week, "đổi sang 37/2026", llm)
    llm.ainvoke.assert_not_awaited()
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 9, 7), date(2026, 9, 14))


@pytest.mark.parametrize("feedback", ["góp ý: bỏ gg", "k tính gg", "ko tinh gg ads", "Loại thêm Google", "bỏ thêm gg"])
async def test_excluding_a_channel_reads_shorthand(guard, feedback):
    llm = Mock(ainvoke=AsyncMock())
    built = await revise(guard, initial_plan(guard), feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.plan.params.exclude_channels == ["google"]


@pytest.mark.parametrize("feedback", [
    "từ tháng 10/2026 sang tháng 11/2026", "lấy tháng 11/2026 thay vì tháng 10/2026", "đổi kỳ gốc sang t11.26",
    "đổi sang t11.26 và chỉ lấy tiktok", "đổi sang tháng 11/2026, thêm email", "không loại thêm Google", "thêm Google",
])
async def test_requests_with_more_than_a_period_still_go_to_the_ai(guard, feedback):
    llm = classifier("needs_clarification")
    await revise(guard, initial_plan(guard), feedback, llm)
    assert llm.ainvoke.await_count == 1


async def test_the_ai_reads_the_period_and_not_the_label(guard):
    llm = classifier(period="tháng 11/2026", channels=["TikTok"])
    built = await revise(guard, initial_plan(guard), "góp ý: đổi sang t11.26 và chỉ lấy tiktok", llm)
    sent = json.loads(llm.ainvoke.await_args.args[0][1].content)["analyst_feedback"]
    assert sent == "đổi sang tháng 11/2026 và chỉ lấy tiktok"
    assert built.status == PlannerStatus.READY and built.plan.params.period_start == NOVEMBER[0]
    assert built.plan.params.channels == ["tiktok"]


async def test_a_label_alone_asks_back(guard):
    llm = Mock(ainvoke=AsyncMock())
    built = await revise(guard, initial_plan(guard), "góp ý:", llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION
