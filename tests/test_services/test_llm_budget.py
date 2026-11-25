"""Test trần gọi LLM theo ngày (LLM10) ở tầng service — LLM giả, không gọi OpenAI.

Kiểm tra: `LLMDailyBudget` đếm / chặn / reset qua nửa đêm VN; Planner (analyze_ticket) và
regenerate (_interpret_feedback) hết lượt thì raise `LLMBudgetExceededError` mà KHÔNG gọi LLM;
`max_tokens` từ env tới được `ChatOpenAI`.
"""

import json
from datetime import date, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerTicket, analyze_ticket
from src.config import get_settings
from src.services import report_regeneration
from src.services.llm import (
    _VN_TZ,
    LLMBudgetExceededError,
    LLMDailyBudget,
    get_llm,
    stub_planner_llm,
)

QUESTION = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
READY = {"status": "ready", "intent": "UC03", "domains": ["marketing", "sales"],
         "metrics": ["reported_roas", "reconciled_roas"]}


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch):
    """Đọc Settings từ env giả (có key giả), không dính cache / .env của máy."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("LLM_MAX_TOKENS", raising=False)
    monkeypatch.delenv("LLM_DAILY_CAP", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _provider(*outputs):
    """LLM giả trả lần lượt `outputs`; đếm số lần gọi qua `ainvoke.await_count`."""
    return Mock(
        ainvoke=AsyncMock(
            side_effect=[AIMessage(content=v if isinstance(v, str) else json.dumps(v)) for v in outputs]
        )
    )


def _patch_provider(monkeypatch, module: str, client) -> None:
    """Thay `get_llm` của module bằng factory trả `client` (đi đường LLM thật → bị đếm quota)."""
    monkeypatch.setattr(f"{module}.get_llm", Mock(return_value=Mock(bind=Mock(return_value=client))))


def _patch_budget(monkeypatch, cap: int) -> LLMDailyBudget:
    budget = LLMDailyBudget(cap)
    monkeypatch.setattr("src.agents.planner.llm_budget", budget)
    monkeypatch.setattr("src.services.report_regeneration.llm_budget", budget)
    return budget


# ----- LLMDailyBudget -----


def test_budget_blocks_at_cap_without_counting_more():
    """Kiểm tra đủ `cap` lượt thì lượt sau raise, bộ đếm đứng yên ở cap."""
    budget = LLMDailyBudget(2)
    budget.consume()
    budget.consume()

    with pytest.raises(LLMBudgetExceededError):
        budget.consume()
    assert budget.used == 2


def test_cap_zero_blocks_everything():
    """Kiểm tra LLM_DAILY_CAP=0 khóa hẳn LLM ngay lượt đầu."""
    with pytest.raises(LLMBudgetExceededError):
        LLMDailyBudget(0).consume()


def test_budget_resets_after_vn_midnight():
    """Kiểm tra sang ngày mới (theo hàm `today` inject) thì bộ đếm về 0, gọi lại được."""
    day = [date(2026, 11, 25)]
    budget = LLMDailyBudget(1, today=lambda: day[0])
    budget.consume()
    with pytest.raises(LLMBudgetExceededError):
        budget.consume()

    day[0] += timedelta(days=1)  # qua 00:00 giờ VN

    assert budget.used == 0
    budget.consume()
    assert budget.used == 1


def test_day_boundary_is_vietnam_time():
    """Kiểm tra mốc ngày là UTC+7 (nửa đêm VN), không phải UTC của server Railway."""
    assert _VN_TZ.utcoffset(None) == timedelta(hours=7)


def test_cap_none_reads_env(monkeypatch):
    """Kiểm tra cap=None đọc `LLM_DAILY_CAP`; mặc định 150."""
    assert LLMDailyBudget().cap == 150
    monkeypatch.setenv("LLM_DAILY_CAP", "1")
    get_settings.cache_clear()

    budget = LLMDailyBudget()
    budget.consume()
    with pytest.raises(LLMBudgetExceededError):
        budget.consume()


# ----- max_tokens -----


def test_max_tokens_default_reaches_chat_openai():
    """Kiểm tra ChatOpenAI nhận max_tokens mặc định 1024 (không để output dài vô hạn)."""
    assert get_llm("classify").max_tokens == 1024


def test_max_tokens_read_from_env(monkeypatch):
    """Kiểm tra LLM_MAX_TOKENS trên env (vd Railway) đổi được giới hạn mà không sửa code."""
    monkeypatch.setenv("LLM_MAX_TOKENS", "321")
    get_settings.cache_clear()
    assert get_llm("classify").max_tokens == 321
    assert get_llm("generate").max_tokens == 321


# ----- Planner (dùng chung cho Gate 1 revise qua _run_classifier) -----


async def test_planner_over_cap_raises_and_never_calls_llm(monkeypatch):
    """Kiểm tra hết lượt → LLMBudgetExceededError (không bọc thành PlannerError), LLM giả không bị gọi."""
    client = _provider(READY)
    _patch_provider(monkeypatch, "src.agents.planner", client)
    _patch_budget(monkeypatch, 0)

    with pytest.raises(LLMBudgetExceededError):
        await analyze_ticket(PlannerTicket(question=QUESTION))
    assert client.ainvoke.await_count == 0


async def test_planner_retry_counts_and_is_blocked(monkeypatch):
    """Kiểm tra lần retry cũng tốn 1 lượt: còn 1 lượt, JSON lần 1 sai → lần 2 bị chặn, LLM chỉ gọi 1 lần."""
    client = _provider("not json", READY)
    _patch_provider(monkeypatch, "src.agents.planner", client)
    budget = _patch_budget(monkeypatch, 1)

    with pytest.raises(LLMBudgetExceededError):
        await analyze_ticket(PlannerTicket(question=QUESTION))
    assert client.ainvoke.await_count == 1
    assert budget.used == 1


async def test_planner_within_cap_counts_each_call(monkeypatch):
    """Kiểm tra còn lượt thì chạy bình thường và mỗi lần gọi LLM trừ đúng 1 lượt."""
    client = _provider(READY)
    _patch_provider(monkeypatch, "src.agents.planner", client)
    budget = _patch_budget(monkeypatch, 5)

    run = await analyze_ticket(PlannerTicket(question=QUESTION))

    assert run.analysis.status == "ready"
    assert budget.used == client.ainvoke.await_count == 1


async def test_stub_llm_is_not_metered(monkeypatch):
    """Kiểm tra stub (PLANNER_LLM=stub, inject qua `llm=`) không tốn quota, chạy được cả khi cap=0."""
    budget = _patch_budget(monkeypatch, 0)

    run = await analyze_ticket(PlannerTicket(question=QUESTION), llm=stub_planner_llm())

    assert run.analysis.status == "ready"
    assert budget.used == 0


# ----- regenerate (Gate 2) -----


def _draft():
    """DraftReport tối giản: _interpret_feedback chỉ đọc summary_text."""
    return Mock(summary_text="Kỳ 2026-10: ...")


async def test_regenerate_over_cap_raises_and_never_calls_llm(monkeypatch):
    """Kiểm tra regenerate hết lượt → LLMBudgetExceededError (không phải ReportRegenerationError), LLM không bị gọi."""
    client = _provider({"status": "needs_clarification"})
    _patch_provider(monkeypatch, "src.services.report_regeneration", client)
    _patch_budget(monkeypatch, 0)

    with pytest.raises(LLMBudgetExceededError):
        await report_regeneration._interpret_feedback(_draft(), "Trình bày dạng bảng", None)
    assert client.ainvoke.await_count == 0


async def test_regenerate_retry_over_cap_is_not_wrapped(monkeypatch):
    """Kiểm tra nhánh retry nằm trong try của B: hết lượt vẫn ra LLMBudgetExceededError (→ 429), không bị bọc 502."""
    client = _provider("not json", {"status": "needs_clarification"})
    _patch_provider(monkeypatch, "src.services.report_regeneration", client)
    _patch_budget(monkeypatch, 1)

    with pytest.raises(LLMBudgetExceededError):
        await report_regeneration._interpret_feedback(_draft(), "Trình bày dạng bảng", None)
    assert client.ainvoke.await_count == 1


async def test_regenerate_other_errors_still_wrapped(monkeypatch):
    """Kiểm tra lỗi provider khác vẫn giữ hành vi cũ: ReportRegenerationError (→ 502)."""
    client = Mock(ainvoke=AsyncMock(side_effect=RuntimeError("boom")))
    _patch_provider(monkeypatch, "src.services.report_regeneration", client)
    _patch_budget(monkeypatch, 5)

    with pytest.raises(report_regeneration.ReportRegenerationError):
        await report_regeneration._interpret_feedback(_draft(), "Trình bày dạng bảng", None)
