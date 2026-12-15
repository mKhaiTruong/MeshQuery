"""Layers 5 (RAG-SQL) and 6 (output guard + monitor): skeleton wiring, no behaviour change by default."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.agents.planner_guards import run_pre_llm_guards
from src.agents.query_registry import Domain
from src.agents.rag_sql import (
    RagSqlDrafter,
    load_sql_examples,
    rag_sql_enabled,
    retrieve_sql_examples,
)
from src.api.routes import _rag_sql_drafter
from src.main import app
from src.services.executor import DevQueryValidator
from src.services.pipeline_monitor import MONITOR, inspect_output
from tests.test_api.http_support import ANALYST, MANAGER


@pytest.fixture(autouse=True)
def _clean_monitor():
    MONITOR.reset()
    yield
    MONITOR.reset()


# --- tầng 6 ---

def test_monitor_counts_by_stage_and_outcome():
    MONITOR.record("planner", "ready")
    MONITOR.record("planner", "ready")
    MONITOR.record("guard", "ask:money_m_unit")
    assert MONITOR.snapshot() == {"guard": {"ask:money_m_unit": 1}, "planner": {"ready": 2}}


def test_guard_fire_is_counted_by_kind():
    run_pre_llm_guards("chi phí trên 5m tháng 10/2026")
    assert MONITOR.snapshot()["guard"] == {"ask:money_m_unit": 1}


def test_output_guard_logs_but_never_raises():
    assert inspect_output("Chi phí tháng 10 là 5 triệu.", source="report_summary") == []
    assert inspect_output("key sk-" + "a" * 24, source="report_summary") == ["api_key_leak"]
    assert inspect_output(None, source="report_summary") == []
    assert MONITOR.snapshot()["output_guard"] == {"report_summary:api_key_leak": 1, "report_summary:clean": 1}


def test_monitor_endpoint_is_for_analysts():
    api = TestClient(app)
    assert api.get("/api/v1/monitor/pipeline", headers=MANAGER).status_code == 403
    MONITOR.record("planner", "unsupported")
    response = api.get("/api/v1/monitor/pipeline", headers=ANALYST)
    assert response.status_code == 200 and response.json() == {"planner": {"unsupported": 1}}


# --- tầng 5 ---

class FakeSqlLLM:
    def __init__(self, sql: str):
        self.sql, self.calls = sql, []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        return SimpleNamespace(content=self.sql)


def test_rag_sql_off_by_default(monkeypatch):
    monkeypatch.delenv("PLANNER_RAG_SQL", raising=False)
    assert not rag_sql_enabled()
    assert _rag_sql_drafter(object(), stub=False) is None


def test_examples_come_from_golden_sql_with_domain():
    examples = load_sql_examples()
    assert {ex.domain for ex in examples} == {Domain.MARKETING, Domain.SALES}
    best = retrieve_sql_examples("ad_spend theo campaign_name", examples, k=1)[0]
    assert best.name == "mkt_spend_by_campaign"


async def test_draft_passes_sql_guard_and_waits_for_analyst():
    llm = FakeSqlLLM("```sql\nSELECT c.channel, SUM(s.spend) FROM ad_spend s JOIN campaigns c USING (campaign_id) "
                     "GROUP BY 1 LIMIT 100\n```")
    drafter = RagSqlDrafter(llm, DevQueryValidator())
    draft = await drafter.draft("ad_spend theo channel cả năm")
    assert draft is not None and draft.status == "awaiting_analyst_review"
    assert draft.sql.startswith("SELECT") and "```" not in draft.sql
    assert drafter.queue == [draft]
    assert "mkt_spend_by_campaign" in llm.calls[0][0].content  # RAG: SQL mẫu nằm trong prompt
    assert MONITOR.snapshot()["rag_sql"] == {"drafted": 1}


async def test_write_sql_is_rejected_by_sql_guard():
    drafter = RagSqlDrafter(FakeSqlLLM("DELETE FROM ad_spend"), DevQueryValidator())
    assert await drafter.draft("xoá chi phí") is None
    assert drafter.queue == []
    assert MONITOR.snapshot()["rag_sql"] == {"rejected_by_sql_guard": 1}


async def test_draft_respects_kill_switch_without_calling_llm(monkeypatch):
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")
    llm = FakeSqlLLM("SELECT 1")
    assert await RagSqlDrafter(llm, DevQueryValidator()).draft("ad_spend theo channel") is None
    assert llm.calls == []
    assert MONITOR.snapshot()["rag_sql"] == {"skipped_llm_disabled": 1}


async def test_draft_llm_error_is_counted_not_raised():
    class BrokenLLM:
        async def ainvoke(self, messages):
            raise TimeoutError("provider down")

    assert await RagSqlDrafter(BrokenLLM(), DevQueryValidator()).draft("ad_spend theo channel") is None
    assert MONITOR.snapshot()["rag_sql"] == {"llm_error": 1}


def test_ticket_flow_drafts_sql_for_unsupported_when_wired(monkeypatch):
    """Cờ bật: ticket unsupported vẫn unsupported với Manager, nháp SQL vào hàng đợi Analyst."""
    from src.api import routes

    drafter = RagSqlDrafter(FakeSqlLLM("SELECT 1 LIMIT 1"), DevQueryValidator())
    monkeypatch.setattr(routes, "_rag_sql_drafter", lambda llm, stub: drafter)
    api = TestClient(app)
    response = api.post("/api/v1/tickets", json={"question": "dự báo chi phí tháng 12/2026"}, headers=MANAGER)
    assert response.status_code in (200, 201) and response.json()["ticket"]["status"] == "unsupported"
    assert [d.question for d in drafter.queue] == ["dự báo chi phí tháng 12/2026"]
    assert MONITOR.snapshot()["planner"] == {"unsupported": 1}
