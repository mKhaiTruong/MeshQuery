"""Integration test A03: POST /tickets → POST /dev/tickets/{id}/run → Planner → B03 → RBAC → Executor.

Chạy thật: route + auth, Planner validation, build_query_plan + manifest/golden SQL, RBAC, Executor.
Thay thế: LLM (provider giả), connector (FakeConnector, không cần Postgres), Settings (giả production).
"""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from src.agents import plan_builder
from src.agents.query_registry import Domain
from src.agents.template_selector import TemplateSelector
from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.db_connectors import QueryResult
from src.services.llm import stub_planner_llm
from src.services.ticket_service import LlmPlanner, TicketService

MANAGER = {"X-Role": "manager", "X-User": "mgr_01"}
ANALYST = {"X-Role": "analyst", "X-User": "ana_all"}
ANALYST_MKT = {"X-Role": "analyst", "X-User": "ana_mkt"}

QUESTION = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
UC03_JSON = {
    "status": "ready",
    "intent": "UC03",
    "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
    "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
}


class FakeConnector:
    """Connector giả: trả 1 dòng cố định theo domain và ghi lại mọi lần gọi."""

    def __init__(self):
        self.calls: list[tuple[Domain, str, dict]] = []

    def run_query(self, domain, sql, params=None, max_rows=None) -> QueryResult:
        """Ghi lại lần gọi rồi trả kết quả 1 dòng của domain đó."""
        self.calls.append((domain, sql, dict(params or {})))
        metric = "ad_spend" if domain == Domain.MARKETING else "reconciled_revenue"
        columns = ["period", "campaign_id", metric]
        rows = [{metric: 1_000_000, "campaign_id": "C01", "period": "2026-10"}]
        return QueryResult(domain=Domain(domain), columns=columns, rows=rows, row_count=1, elapsed_ms=4.4)


def provider(*outputs):
    """Tạo LLM giả trả lần lượt các JSON cho sẵn."""
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(value)) for value in outputs]))


@pytest.fixture
def api():
    """Tạo TestClient cho app thật."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def _isolate():
    """Xóa store ticket + dependency override trước/sau mỗi test.

    POST /tickets cũng chạy Planner → cho nó planner stub riêng, để không ăn mất output
    của LLM giả (`llm` fixture) dành cho route dev.
    """
    routes._TICKETS.clear()
    app.dependency_overrides[routes.get_ticket_service] = lambda: TicketService(
        routes._TICKETS, LlmPlanner(stub_planner_llm()), locks=routes._TICKET_LOCKS
    )
    yield
    routes._TICKETS.clear()
    app.dependency_overrides.clear()


@pytest.fixture
def connector():
    """Thay ConnectorRegistry bằng FakeConnector cho route dev."""
    fake = FakeConnector()
    app.dependency_overrides[routes.get_connector] = lambda: fake
    return fake


@pytest.fixture
def llm():
    """Thay LLM của Planner bằng provider giả trả UC03 ready (đổi được qua `llm.set(...)`)."""
    holder = Mock()
    holder.client = provider(UC03_JSON)
    holder.set = lambda client: setattr(holder, "client", client)
    app.dependency_overrides[routes.get_planner_llm] = lambda: holder.client
    return holder


def _ticket_id(api, question: str = QUESTION) -> str:
    response = api.post("/api/v1/tickets", json={"question": question}, headers=MANAGER)
    assert response.status_code == 200
    return response.json()["ticket"]["ticket_id"]


def _run(api, ticket_id: str, headers=ANALYST, body=None):
    return api.post(f"/api/v1/dev/tickets/{ticket_id}/run", headers=headers, json=body)


# ---------------------------------------------------------------- normal


def test_ana_all_gets_two_real_domain_results(api, connector, llm):
    # Analyst đủ quyền → 200 ready, plan est_cost 0, 2 DomainResult rows dạng list; ticket không đổi trạng thái.
    ticket_id = _ticket_id(api)
    response = _run(api, ticket_id)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["error"] is None
    assert [q["query_id"] for q in data["plan"]["queries"]] == ["q_mkt_1", "q_sales_1"]
    assert [q["est_cost"]["rows_scanned"] for q in data["plan"]["queries"]] == [0, 0]
    assert data["domain_results"] == [
        {"query_id": "q_mkt_1", "domain": "marketing", "status": "ok",
         "columns": ["period", "campaign_id", "ad_spend"], "rows": [["2026-10", "C01", 1_000_000]], "elapsed_ms": 4},
        {"query_id": "q_sales_1", "domain": "sales", "status": "ok",
         "columns": ["period", "campaign_id", "reconciled_revenue"], "rows": [["2026-10", "C01", 1_000_000]],
         "elapsed_ms": 4},
    ]
    # SQL tới connector vẫn còn :param, giá trị bind đi riêng.
    assert [call[0] for call in connector.calls] == [Domain.MARKETING, Domain.SALES]
    assert all(":period_start" in call[1] for call in connector.calls)
    assert connector.calls[1][2]["as_of_date"].isoformat() == "2026-12-05"
    ticket = api.get(f"/api/v1/tickets/{ticket_id}", headers=ANALYST).json()["ticket"]
    assert ticket["status"] == "awaiting_plan_approval"


# ---------------------------------------------------------------- edge


def test_period_hint_in_body_resolves_month_without_year(api, connector, llm):
    # "Tháng 10" không có năm: thiếu body → needs_clarification; body period_hint=2026-10 → ready.
    ticket_id = _ticket_id(api, "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?")
    without = _run(api, ticket_id)
    assert without.status_code == 200
    assert without.json()["status"] == "needs_clarification"
    assert without.json()["error"]["code"] == "needs_clarification"
    assert connector.calls == []

    llm.set(provider(UC03_JSON))
    with_hint = _run(api, ticket_id, body={"grain": "month", "period_hint": "2026-10"})
    assert with_hint.status_code == 200
    assert with_hint.json()["status"] == "ready"
    assert with_hint.json()["plan"]["params"]["period_start"] == "2026-10-01"
    assert len(connector.calls) == 2


@pytest.mark.parametrize("body", [{"period_hint": "2026-13"}, {"grain": "week", "period_hint": "2026-10"},
                                  {"sql": "SELECT 1"}])
def test_invalid_body_returns_422(api, connector, llm, body):
    # period_hint sai format / lệch grain / field lạ → 422, Planner + connector không chạy.
    response = _run(api, _ticket_id(api), body=body)
    assert response.status_code == 422
    assert llm.client.ainvoke.await_count == 0
    assert connector.calls == []


def test_unknown_ticket_returns_404(api, connector, llm):
    # Ticket không tồn tại → 404, không gọi LLM.
    response = _run(api, "khong-co")
    assert response.status_code == 404
    assert llm.client.ainvoke.await_count == 0


# ---------------------------------------------------------------- failure / guard


@pytest.mark.parametrize("headers", [ANALYST, {}])
def test_production_hides_route_with_404(api, connector, llm, headers):
    # app_env=production → 404 kể cả trước bước auth, không chạy gì.
    ticket_id = _ticket_id(api)
    app.dependency_overrides[get_settings] = lambda: Settings(app_env="production")
    response = _run(api, ticket_id, headers=headers)
    assert response.status_code == 404
    assert llm.client.ainvoke.await_count == 0
    assert connector.calls == []


def test_manager_gets_403(api, connector, llm):
    # Manager không được chạy plan → 403 trước khi gọi Planner.
    response = _run(api, _ticket_id(api), headers=MANAGER)
    assert response.status_code == 403
    assert llm.client.ainvoke.await_count == 0
    assert connector.calls == []


def test_ana_mkt_gets_403_forbidden_before_any_query(api, connector, llm):
    # Thiếu domain sales → 403 + Error{forbidden, denied_domains=[sales]}; connector KHÔNG bị gọi.
    response = _run(api, _ticket_id(api), headers=ANALYST_MKT)
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "forbidden"
    assert body["denied_domains"] == ["sales"]
    assert body["message"]
    assert connector.calls == []


def test_delete_in_sql_bank_returns_200_write_not_allowed(api, connector, llm, monkeypatch):
    # Ngân hàng SQL bị sửa thành DELETE → guard chặn → 200 unsupported + write_not_allowed, không query.
    class DeleteSelector(TemplateSelector):
        def select(self, domain, columns):
            template, _ = super().select(domain, columns)
            return template, "DELETE FROM orders WHERE order_date >= :period_start"

    monkeypatch.setattr(plan_builder, "TemplateSelector", DeleteSelector)
    response = _run(api, _ticket_id(api))
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "unsupported"
    assert data["error"]["code"] == "write_not_allowed"
    assert (data["plan"], data["domain_results"]) == (None, [])
    assert connector.calls == []


def test_planner_error_returns_502(api, connector, llm):
    # Provider LLM lỗi → PlannerError → 502 {code: planner_error, reason}, không 500, không query.
    llm.set(Mock(ainvoke=AsyncMock(side_effect=RuntimeError("boom"))))
    response = _run(api, _ticket_id(api))
    assert response.status_code == 502
    assert response.json() == {
        "code": "planner_error",
        "message": "Planner (LLM) không trả được phân tích hợp lệ.",
        "reason": "provider_request_failed",
    }
    assert connector.calls == []


def test_broken_manifest_returns_500_plan_build_error(api, connector, llm, monkeypatch, tmp_path):
    # Manifest ngân hàng SQL hỏng (bug của nhóm, contract dòng 99) → TemplateError → 500 plan_build_error.
    class BrokenSelector(TemplateSelector):
        def __init__(self):
            super().__init__(tmp_path / "missing_manifest.yaml")

    ticket_id = _ticket_id(api)  # tạo trước khi làm hỏng manifest: POST /tickets cũng build plan
    monkeypatch.setattr(plan_builder, "TemplateSelector", BrokenSelector)
    response = _run(api, ticket_id)
    assert response.status_code == 500
    assert response.json() == {
        "code": "plan_build_error",
        "message": "Không dựng được kế hoạch truy vấn.",
        "reason": "invalid_template_manifest",
    }
    assert connector.calls == []
