"""Fixture chung cho test Planner (tách từ tests/test_agents/test_planner.py)."""

import pytest

from src.agents.planner import PlannerTicket


@pytest.fixture(autouse=True)
def _base_prompt_without_slot_instruction(monkeypatch):
    # Các test ở đây so system prompt nguyên văn với _prompt() (ghép RAG), không test code-decides.
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "0")


@pytest.fixture
def ticket():
    return PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?")


@pytest.fixture
def ready():
    return {
        "status": "ready",
        "intent": "UC03",
        "domains": ["marketing", "sales"],
        "metrics": ["reported_roas", "reconciled_roas"],
        "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
    }

