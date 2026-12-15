"""HTTP 2 cổng duyệt: luồng UC03, query_metric cộng dồn tháng, chặn role, RBAC domain, mã lỗi service.

Chạy thật: route + auth + chặn role, Planner (analyze_ticket + build_query_plan + manifest SQL),
TicketService, DuckDB và Report Generator. Thay thế: LLM (stub_planner_llm), connector (FakeConnector, không Postgres),
Settings (không đọc .env để PLANNER_LLM trên máy không ảnh hưởng test).
Logic chuyển trạng thái chi tiết đã test ở tests/test_services/test_ticket_service*.py.
"""

import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.api import routes
from src.main import app
from src.services.db_connectors import QueryResult
from src.services.report_builder import METRIC_DEFINITIONS
from tests.test_api.http_support import (
    ANALYST,
    ANALYST_MKT,
    APPROVE,
    MANAGER,
    QUESTION,
    FakeConnector,
    _approve_gate1,
    _create,
    _url,
)

# ----- luồng chính UC03 qua HTTP -----


def test_uc03_flow_over_http(api, connector):
    """Kiểm tra trọn UC03: Manager tạo → Analyst mở plan → Gate 1 chạy query → Gate 2 → Manager đọc report."""
    ticket_id = _create(api)

    plan = api.get(_url(ticket_id, "/plan"), headers=ANALYST)
    assert plan.status_code == 200
    assert {q["domain"] for q in plan.json()["queries"]} == {"marketing", "sales"}

    gate1 = _approve_gate1(api, ticket_id)
    assert gate1["ticket"]["status"] == "awaiting_report_review"
    assert gate1["plan"]["status"] == "approved"
    evidence = gate1["draft_report"]["evidence"]
    assert [r["rows"] for r in evidence["domain_results"]] == [
        [["2026-10", "tt_3007", "TikTok", "tiktok", 1_000_000, 6_500_000]],
        [["2026-10", "tt_3007", 2_600_000]],
    ]
    assert evidence["rows"][0]["reported_roas"] == 6.5
    assert evidence["rows"][0]["reconciled_roas"] == 2.6
    assert evidence["rows"][0]["flagged"] is True
    assert evidence["checks"] == {"grain": "pass", "number": "pass"}
    summary = gate1["draft_report"]["summary_text"]
    assert "Kỳ 2026-10:" in summary
    assert "TikTok (tt_3007): Reported ROAS 6.5, Reconciled ROAS 2.6." in summary
    assert {domain for domain, _ in connector.calls} == {"marketing", "sales"}

    manager_mid = api.get(_url(ticket_id), headers=MANAGER).json()
    assert (manager_mid["plan"], manager_mid["draft_report"]) == (None, None)

    assert manager_mid["published_report"] is None
    gate2 = api.post(_url(ticket_id, "/report/decision"), json=APPROVE, headers=ANALYST)
    assert gate2.status_code == 200
    assert gate2.json()["ticket"]["status"] == "published"

    manager = api.get(_url(ticket_id), headers=MANAGER).json()
    report = manager["published_report"]
    assert manager["ticket"]["status"] == "published"
    assert report["summary_text"] == summary
    assert report["rows"] == evidence["rows"]
    assert [source["tables"] for source in report["sources"]] == [
        ["campaigns", "ad_spend"], ["orders", "refunds", "order_attribution"],
    ]
    assert report["approved_by"] == "ana_all"
    assert [s["metric_definition"] for s in report["sources"]] == [
        METRIC_DEFINITIONS["marketing"], METRIC_DEFINITIONS["sales"],
    ]
    assert "sql" not in str(report).lower()  # Manager không thấy SQL
    assert (manager["plan"], manager["draft_report"]) == (None, None)


# ----- query_metric cộng dồn nhiều tháng (#109) -----

Q3_SPEND = {"2026-07": 100, "2026-08": 200, "2026-09": 300}


class MonthlyConnector(FakeConnector):
    """Connector giả trả 1 dòng Marketing đúng tháng của query (đọc `period_start` trong params)."""

    def run_query(self, domain, sql, params=None, max_rows=None):
        self.calls.append((domain, dict(params or {})))
        period = str(params["period_start"])[:7]
        row = {
            "period": period, "campaign_id": "fb_1", "campaign_name": "FB", "channel": "facebook",
            "ad_spend": Q3_SPEND[period], "attributed_revenue": 0,
        }
        return QueryResult(domain, list(row), [row], 1, 3.0)


def _query_metric_llm(analysis, quote):
    """LLM giả: lượt Planner trả `analysis`, lượt verifier (message có `planner_metric`) trả verdict match."""
    verdict = {"verdict": "match", "metric": analysis["metrics"][0], "quote": quote}

    def reply(messages):
        payload = verdict if "planner_metric" in messages[-1].content else analysis
        return AIMessage(content=json.dumps(payload))

    return RunnableLambda(reply)


def test_quarter_query_metric_flow_over_http(api):
    """Kiểm tra Q3/2026 qua HTTP: Gate 1 summary "Q3/2026 (cộng dồn 3 tháng)" → duyệt → Gate 2 nhãn khoảng + số khớp evidence."""
    from src.models.schemas import DomainResult, QueryPlan
    from src.services.metric_evidence import build_metric_evidence
    from src.services.metric_report import render_metric_summary

    analysis = {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"]}
    app.dependency_overrides[routes.get_planner_llm] = lambda: _query_metric_llm(analysis, "chi phí quảng cáo")
    connector = MonthlyConnector()
    app.dependency_overrides[routes.get_connector] = lambda: connector
    ticket_id = _create(api, {"question": "Tổng chi phí quảng cáo Q3/2026"})

    plan_body = api.get(_url(ticket_id, "/plan"), headers=ANALYST)
    assert plan_body.status_code == 200, plan_body.json()
    plan_json = plan_body.json()
    assert "Q3/2026 (cộng dồn 3 tháng)" in plan_json["summary"]
    assert plan_json["operations"][-1]["args"]["period"] == "Q3/2026"
    assert [query["period"] for query in plan_json["queries"]] == ["2026-07", "2026-08", "2026-09"]

    gate1 = _approve_gate1(api, ticket_id)
    assert gate1["ticket"]["status"] == "awaiting_report_review"
    assert sorted(str(params["period_start"])[:7] for _, params in connector.calls) == list(Q3_SPEND)
    draft = gate1["draft_report"]
    summary = draft["summary_text"]
    assert "Q3/2026" in summary and "600 VND" in summary  # 100 + 200 + 300
    assert "2026-07" not in summary  # nhãn cả khoảng, không phải tháng đầu
    assert draft["evidence"]["checks"]["number"] == "pass"
    plan = QueryPlan.model_validate(plan_json)
    results = [DomainResult.model_validate(result) for result in draft["evidence"]["domain_results"]]
    assert summary == render_metric_summary(build_metric_evidence(plan, results))

    # edited_summary = lời render → Gate 2 chạy grounding (validate_metric_summary) và phải pass để publish.
    gate2 = api.post(
        _url(ticket_id, "/report/decision"), json=APPROVE | {"edited_summary": summary}, headers=ANALYST
    )
    assert gate2.status_code == 200, gate2.json()
    assert gate2.json()["ticket"]["status"] == "published"
    report = api.get(_url(ticket_id), headers=MANAGER).json()["published_report"]
    assert report["summary_text"] == summary


def test_excluded_channel_reaches_connector_only_after_gate1(api, connector):
    analysis = {
        "status": "ready",
        "intent": "UC03",
        "domains": ["marketing", "sales"],
        "metrics": ["reported_roas", "reconciled_roas"],
        "filters": {"exclude_channels": ["Facebook"]},
    }
    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(
        lambda _: AIMessage(content=json.dumps(analysis))
    )
    ticket_id = _create(api, {"question": QUESTION + " Không tính Facebook."})
    plan = api.get(_url(ticket_id, "/plan"), headers=ANALYST).json()
    assert plan["params"]["exclude_channels"] == ["facebook"]
    assert connector.calls == []

    response = _approve_gate1(api, ticket_id)
    assert response["ticket"]["status"] == "awaiting_report_review"
    binds = dict(connector.calls)
    assert binds["marketing"]["exclude_channels"] == ["facebook"]
    assert "exclude_channels" not in binds["sales"]


def test_invalid_uc03_grain_cannot_reach_gate2(api, connector, monkeypatch):
    def wrong_period(domain, sql, params=None, max_rows=None):
        result = run_query(domain, sql, params=params, max_rows=max_rows)
        if domain == "sales":
            result.rows[0]["period"] = "2026-09"
        return result

    run_query = connector.run_query
    monkeypatch.setattr(connector, "run_query", wrong_period)
    ticket_id = _create(api)
    view = _approve_gate1(api, ticket_id)
    assert (view["ticket"]["status"], view["error"]["code"], view["draft_report"]) == ("failed", "grain_error", None)
    assert api.post(_url(ticket_id, "/report/decision"), json=APPROVE, headers=ANALYST).status_code == 409


# ----- chặn role ở mọi endpoint mới (service không tự check role) -----


@pytest.mark.parametrize(
    ("method", "path", "body", "headers"),
    [
        ("post", "/clarification", {"choice": "Tháng 10/2026"}, ANALYST),  # chỉ Manager
        ("get", "/plan", None, MANAGER),  # chỉ Analyst
        ("post", "/plan/decision", APPROVE, MANAGER),
        ("post", "/report/decision", APPROVE, MANAGER),
    ],
)
def test_wrong_role_gets_403_and_ticket_unchanged(api, connector, method, path, body, headers):
    """Kiểm tra sai role cho endpoint → 403, ticket không đổi, không query DB."""
    ticket_id = _create(api)
    before = api.get(_url(ticket_id), headers=ANALYST).json()

    resp = getattr(api, method)(_url(ticket_id, path), headers=headers, **({"json": body} if body else {}))

    assert resp.status_code == 403
    expected_role = "Manager" if headers is ANALYST else "Analyst"
    assert resp.json() == {"code": "wrong_role", "message": f"Chỉ {expected_role} được thực hiện thao tác này"}
    assert api.get(_url(ticket_id), headers=ANALYST).json() == before
    assert connector.calls == []


def test_wrong_role_body_on_create(api):
    """Kiểm tra POST /tickets (Analyst) cũng trả {code: wrong_role, message}, không có detail."""
    resp = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=ANALYST)

    assert resp.status_code == 403
    assert resp.json()["code"] == "wrong_role" and "detail" not in resp.json()
    assert routes._TICKETS == {}


def test_no_route_executes_before_gate1(api, connector):
    """Kiểm tra route dev cũ đã gỡ: không còn đường chạy query khi ticket chưa qua Gate 1 (yêu cầu của B)."""
    ticket_id = _create(api)

    resp = api.post(f"/api/v1/dev/tickets/{ticket_id}/run", headers=ANALYST)

    assert resp.status_code == 404
    assert connector.calls == []
    assert not any("/dev/" in path for path in app.openapi()["paths"])


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/clarification", {"choice": "x"}),
        ("get", "/plan", None),
        ("post", "/plan/decision", APPROVE),
        ("post", "/report/decision", APPROVE),
    ],
)
def test_missing_auth_headers_get_401(api, method, path, body):
    """Kiểm tra thiếu X-Role / X-User → 401 ở mọi endpoint mới."""
    resp = getattr(api, method)(_url("any", path), **({"json": body} if body else {}))
    assert resp.status_code == 401


# ----- RBAC theo domain (mục 1 #15) -----


def test_rbac_forbidden_body_and_queue_visibility(api, connector):
    """Kiểm tra ana_mkt: 403 Error{forbidden, denied_domains} ở /plan và Gate 1; vẫn thấy ticket nhưng plan = null."""
    ticket_id = _create(api)

    for resp in (
        api.get(_url(ticket_id, "/plan"), headers=ANALYST_MKT),
        api.post(_url(ticket_id, "/plan/decision"), json=APPROVE, headers=ANALYST_MKT),
    ):
        assert resp.status_code == 403
        body = resp.json()
        assert (body["code"], body["denied_domains"]) == ("forbidden", ["sales"])
        assert "Sales" in body["message"]

    queue = api.get("/api/v1/tickets", headers=ANALYST_MKT).json()
    assert [(v["ticket"]["status"], v["plan"]) for v in queue] == [("awaiting_plan_approval", None)]
    assert connector.calls == []


# ----- HTTP code của lỗi service -----


def test_error_codes_over_http(api, connector):
    """Kiểm tra map lỗi: 404 id lạ, 409 lệch revision / sai thứ tự cổng, 422 body sai, 501 revise Gate 2."""
    ticket_id = _create(api)

    assert api.get(_url("nope", "/plan"), headers=ANALYST).status_code == 404

    stale = api.post(_url(ticket_id, "/plan/decision"), json={"action": "approve", "revision": 2}, headers=ANALYST)
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    early_gate2 = api.post(_url(ticket_id, "/report/decision"), json=APPROVE, headers=ANALYST)
    assert early_gate2.status_code == 409

    no_feedback = api.post(_url(ticket_id, "/plan/decision"), json={"action": "reject", "revision": 1}, headers=ANALYST)
    assert no_feedback.status_code == 422  # Pydantic: reject bắt buộc feedback

    assert connector.calls == []
    assert api.get(_url(ticket_id), headers=MANAGER).json()["ticket"]["status"] == "awaiting_plan_approval"

    _approve_gate1(api, ticket_id)
    stale_report = api.post(
        _url(ticket_id, "/report/decision"), json={**APPROVE, "report_revision": 2}, headers=ANALYST,
    )
    assert (stale_report.status_code, stale_report.json()["code"]) == (409, "conflict")
    assert api.get(_url(ticket_id), headers=MANAGER).json()["ticket"]["status"] == "awaiting_report_review"
