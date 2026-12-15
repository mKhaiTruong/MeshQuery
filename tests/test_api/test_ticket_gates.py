"""Integration test HTTP cho /clarification, /plan, /plan/decision (Gate 1), /report/decision (Gate 2).

Chạy thật: route + auth + chặn role, Planner (analyze_ticket + build_query_plan + manifest SQL),
TicketService, DuckDB và Report Generator. Thay thế: LLM (stub_planner_llm), connector (FakeConnector, không Postgres),
Settings (không đọc .env để PLANNER_LLM trên máy không ảnh hưởng test).
Logic chuyển trạng thái chi tiết đã test ở tests/test_services/test_ticket_service.py.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.db_connectors import ConnectorError, QueryResult
from src.services.llm import STUB_PLANNER_LABEL, stub_planner_llm
from src.services.report_builder import METRIC_DEFINITIONS
from src.services.ticket_service import PLAN_REVISE_EXAMPLES

MANAGER = {"X-Role": "manager", "X-User": "mgr_01"}
ANALYST = {"X-Role": "analyst", "X-User": "ana_all"}
ANALYST_MKT = {"X-Role": "analyst", "X-User": "ana_mkt"}

QUESTION = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
APPROVE = {"action": "approve", "revision": 1}


class FakeConnector:
    """Connector giả: trả 1 dòng đúng grain theo domain (Exception thì raise), ghi lại mọi lần gọi."""

    def __init__(self):
        self.fail_domain = None
        self.calls = []

    def run_query(self, domain, sql, params=None, max_rows=None):
        self.calls.append((domain, dict(params or {})))
        if domain == self.fail_domain:
            raise ConnectorError("timeout")
        row = {"period": "2026-10", "campaign_id": "tt_3007"}
        row |= (
            {"campaign_name": "TikTok", "channel": "tiktok", "ad_spend": 1_000_000, "attributed_revenue": 6_500_000}
            if domain == "marketing" else {"reconciled_revenue": 2_600_000}
        )
        return QueryResult(domain, list(row), [row], 1, 3.0)


@pytest.fixture
def api():
    return TestClient(app)


@pytest.fixture
def settings():
    """Settings không đọc .env; test đổi field được (vd planner_llm)."""
    value = Settings(_env_file=None)
    app.dependency_overrides[get_settings] = lambda: value
    return value


@pytest.fixture(autouse=True)
def _isolate(settings):
    routes._TICKETS.clear()
    routes._TICKET_LOCKS.clear()
    app.dependency_overrides[routes.get_planner_llm] = stub_planner_llm
    yield
    routes._TICKETS.clear()
    app.dependency_overrides.clear()


@pytest.fixture
def connector():
    fake = FakeConnector()
    app.dependency_overrides[routes.get_connector] = lambda: fake
    return fake


def _create(api, body=None):
    resp = api.post("/api/v1/tickets", json=body or {"question": QUESTION}, headers=MANAGER)
    assert resp.status_code == 200
    return resp.json()["ticket"]["ticket_id"]


def _url(ticket_id, path=""):
    return f"/api/v1/tickets/{ticket_id}{path}"


def _approve_gate1(api, ticket_id):
    resp = api.post(_url(ticket_id, "/plan/decision"), json=APPROVE, headers=ANALYST)
    assert resp.status_code == 200
    return resp.json()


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


# ----- Gate 1 revise qua HTTP -----

REVISE = {"action": "revise", "revision": 1, "feedback": "Chỉ lấy kênh tiktok"}


def test_gate1_revise_in_stub_mode_bumps_revision(api, connector, settings):
    """Kiểm tra PLANNER_LLM=stub: revise trả lại plan cũ với revision 2 → approve revision 2 chạy được."""
    settings.planner_llm = "stub"
    ticket_id = _create(api)
    old = api.get(_url(ticket_id, "/plan"), headers=ANALYST).json()

    resp = api.post(_url(ticket_id, "/plan/decision"), json=REVISE, headers=ANALYST)
    assert resp.status_code == 200
    body = resp.json()
    assert (body["ticket"]["status"], body["plan"]["revision"]) == ("awaiting_plan_approval", 2)
    assert {k: v for k, v in body["plan"].items() if k != "revision"} == {k: v for k, v in old.items() if k != "revision"}
    assert connector.calls == []

    resp = api.post(_url(ticket_id, "/plan/decision"), json={"action": "approve", "revision": 2}, headers=ANALYST)
    assert (resp.status_code, resp.json()["ticket"]["status"]) == (200, "awaiting_report_review")


def _revision_llm(revision_reply=None, report_reply=None):
    """LLM giả: tạo ticket → JSON của stub; revise plan → `revision_reply`; tạo lại report → `report_reply`.

    Message tạo lại report có `current_summary`, message revise plan có `analyst_feedback` mà không có.
    """
    stub = stub_planner_llm()

    def reply(messages):
        content = messages[-1].content
        if "current_summary" in content:
            return AIMessage(content=json.dumps(report_reply))
        if "analyst_feedback" in content:
            return AIMessage(content=json.dumps(revision_reply))
        return stub.invoke(messages)

    return RunnableLambda(reply)


@pytest.mark.parametrize(
    ("reply", "code"),
    [({"status": "needs_clarification"}, "needs_clarification"), ({"status": "unsupported"}, "unsupported")],
)
def test_gate1_revise_refused_returns_422_error_and_keeps_plan(api, connector, reply, code):
    """Kiểm tra revise_query_plan thật ra needs_clarification / unsupported → 422 body Error, plan revision 1 giữ nguyên."""
    app.dependency_overrides[routes.get_planner_llm] = lambda: _revision_llm(reply)
    ticket_id = _create(api)

    resp = api.post(_url(ticket_id, "/plan/decision"), json=REVISE, headers=ANALYST)
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == code and body["message"]
    # Cả 2 code đều có chip: mẫu feedback Gate 1 (UC03 thêm low_ratio), UI bấm chip = điền vào ô góp ý.
    assert set(PLAN_REVISE_EXAMPLES) <= set(body["suggestions"])

    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["plan"]["revision"], view.get("error")) == ("awaiting_plan_approval", 1, None)
    assert _approve_gate1(api, ticket_id)["ticket"]["status"] == "awaiting_report_review"


def test_gate1_revise_invalid_llm_output_returns_422_not_502(api, connector):
    """Kiểm tra LLM revise luôn trả kênh không bám góp ý (sai sau retry) → 422 needs_clarification kèm chip, không 502."""
    ungrounded = {"status": "ready", "changes": {"channels": ["Facebook"]}}  # góp ý chỉ nói tiktok
    app.dependency_overrides[routes.get_planner_llm] = lambda: _revision_llm(ungrounded)
    ticket_id = _create(api)

    resp = api.post(_url(ticket_id, "/plan/decision"), json=REVISE, headers=ANALYST)
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "needs_clarification"
    assert set(PLAN_REVISE_EXAMPLES) <= set(body["suggestions"])

    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["plan"]["revision"], view.get("error")) == ("awaiting_plan_approval", 1, None)


def test_clarification_over_http(api):
    """Kiểm tra /clarification: ký tự ẩn → 422; chip → 200; câu tự gõ ngoài gợi ý → 200; ticket đã rõ → 409."""
    vague = _create(api, {"question": "Campaign nào ROAS lệch?"})
    vague_2 = _create(api, {"question": "Campaign nào ROAS lệch?"})
    clear = _create(api)
    suggestions = api.get(_url(vague), headers=MANAGER).json()["error"]["suggestions"]

    hidden = api.post(_url(vague, "/clarification"), json={"choice": "Tháng 10​/2026"}, headers=MANAGER)
    assert hidden.status_code == 422  # Pydantic chặn ký tự ẩn, không gọi Planner
    assert api.get(_url(vague), headers=MANAGER).json()["ticket"]["status"] == "needs_clarification"

    ok = api.post(_url(vague, "/clarification"), json={"choice": suggestions[0]}, headers=MANAGER)
    assert ok.status_code == 200
    assert ok.json()["plan"] is None  # response của Manager
    assert ok.json()["clarifications"] == [suggestions[0]]  # Manager thấy câu mình đã trả lời

    free_text = "Tôi muốn xem tháng 10/2026"  # Manager tự gõ, không khớp chip nào
    assert free_text not in suggestions
    free = api.post(_url(vague_2, "/clarification"), json={"choice": free_text}, headers=MANAGER)
    assert free.status_code == 200
    assert free.json()["ticket"]["status"] == "awaiting_plan_approval"  # câu gõ có kỳ → Planner dựng được plan

    assert api.post(_url(clear, "/clarification"), json={"choice": "x"}, headers=MANAGER).status_code == 409


# ----- bấm chip ROAS 2 lượt qua HTTP: ticket_service ghép "câu gốc\nchip" rồi Planner chạy lại (PLANNER_NORMALIZE mặc định) -----

PLAIN_ROAS = "ROAS tháng 9/2026 bao nhiêu"
K16_QUESTION = "T9/26 ko tinh gg thi roas bc con dc may?"
# Bỏ "bc" để normalize không tự thêm nhãn "ROAS báo cáo" → lượt 1 vẫn hỏi 2 chip ROAS_GAP.
K16_BARE_ROAS = "T9/26 ko tinh gg thi roas con dc may?"
UC03_SEPT_NO_GOOGLE = {
    "status": "ready", "intent": "UC03", "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
    "filters": {"period_start": "2026-09-01", "period_end": "2026-10-01", "exclude_channels": ["google"]},
}


class RecordingPlannerLLM:
    """LLM giả cho Planner: lượt classify trả `analysis`, lượt verifier trả verdict match; ghi lại message đã nhận."""

    def __init__(self, analysis, metric, quote):
        self.analysis = analysis
        self.verdict = {"verdict": "match", "metric": metric, "quote": quote}
        self.contents = []

    def runnable(self):
        """Trả Runnable để gắn vào `routes.get_planner_llm`."""

        def reply(messages):
            self.contents.append("\n".join(str(message.content) for message in messages))
            payload = self.verdict if "planner_metric" in messages[-1].content else self.analysis
            return AIMessage(content=json.dumps(payload))

        return RunnableLambda(reply)


def _use_llm(fake):
    app.dependency_overrides[routes.get_planner_llm] = fake.runnable


def _query_metric(metric, domains):
    return {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric], "filters": {}}


def _sent_joined_question(fake, question, choice):
    # Câu ghép có thể nằm trong message dạng text thô hoặc JSON (\n bị escape thành "\\n").
    joined = f"{question}\n{choice}"
    return any(joined in content or json.dumps(joined, ensure_ascii=False)[1:-1] in content for content in fake.contents)


def _planned_metric(api, ticket_id):
    # `plan.metrics` gồm cả cột thành phần (ad_spend, …); metric Planner chốt nằm ở op cuối.
    operation = api.get(_url(ticket_id, "/plan"), headers=ANALYST).json()["operations"][-1]
    assert operation["op"] == "query_metric"
    return operation["args"]["metric"]


def _clarify(api, ticket_id, choice):
    resp = api.post(_url(ticket_id, "/clarification"), json={"choice": choice}, headers=MANAGER)
    assert resp.status_code == 200, resp.json()
    return resp.json()


@pytest.mark.parametrize(
    ("chip", "metric", "domains"),
    [
        pytest.param("Dùng ROAS báo cáo.", "reported_roas", ["marketing"], id="chip_reported"),
        pytest.param("Dùng ROAS đối soát.", "reconciled_roas", ["marketing", "sales"], id="chip_reconciled"),
    ],
)
def test_plain_roas_metric_chip_over_http(api, chip, metric, domains):
    """Kiểm tra "ROAS" trơn → 2 chip "Dùng …"; bấm 1 chip qua /clarification → plan đúng metric, không hỏi lại."""
    _use_llm(RecordingPlannerLLM(_query_metric("reported_roas", ["marketing"]), "reported_roas", "ROAS"))
    ticket_id = _create(api, {"question": PLAIN_ROAS})
    first = api.get(_url(ticket_id), headers=MANAGER).json()
    assert first["ticket"]["status"] == "needs_clarification"
    assert chip in first["error"]["suggestions"]

    second_llm = RecordingPlannerLLM(_query_metric(metric, domains), metric, "ROAS")
    _use_llm(second_llm)
    body = _clarify(api, ticket_id, chip)

    assert body["ticket"]["status"] == "awaiting_plan_approval", body.get("error")
    assert body["clarifications"] == [chip]
    assert body.get("error") is None
    assert _sent_joined_question(second_llm, PLAIN_ROAS, chip)  # đúng đường ghép của ticket_service
    assert _planned_metric(api, ticket_id) == metric


def _planned_exclude_channels(api, ticket_id):
    return api.get(_url(ticket_id, "/plan"), headers=ANALYST).json()["params"]["exclude_channels"]


def test_k16_uc03_gap_chip_becomes_query_metric_over_http(api):
    """Kiểm tra K16 "roas" trơn: LLM trả UC03 nhưng câu chỉ 1 ROAS → 2 chip; bấm chip 1 (LLM vẫn UC03) → query_metric, hết chip."""
    _use_llm(RecordingPlannerLLM(UC03_SEPT_NO_GOOGLE, "reported_roas", "ROAS báo cáo"))
    ticket_id = _create(api, {"question": K16_BARE_ROAS})
    first = api.get(_url(ticket_id), headers=MANAGER).json()
    assert first["ticket"]["status"] == "needs_clarification"
    chips = first["error"]["suggestions"]
    assert len(chips) == 2

    body = _clarify(api, ticket_id, chips[0])

    assert body["ticket"]["status"] == "awaiting_plan_approval", body.get("error")
    assert body.get("error") is None  # không hiện lại chip → không lặp tới 409
    assert _planned_metric(api, ticket_id) == "reported_roas"
    assert _planned_exclude_channels(api, ticket_id) == ["google"]


def test_k16_original_is_query_metric_on_first_turn_over_http(api):
    """Kiểm tra K16 gốc: normalize đổi "roas bc" → "ROAS báo cáo" nên lượt 1 ra thẳng query_metric, không cần chip."""
    _use_llm(RecordingPlannerLLM(UC03_SEPT_NO_GOOGLE, "reported_roas", "ROAS báo cáo"))
    resp = api.post("/api/v1/tickets", json={"question": K16_QUESTION}, headers=MANAGER)

    assert resp.status_code == 200
    assert (resp.json()["ticket"]["status"], resp.json().get("error")) == ("awaiting_plan_approval", None)
    ticket_id = resp.json()["ticket"]["ticket_id"]
    assert _planned_metric(api, ticket_id) == "reported_roas"
    assert _planned_exclude_channels(api, ticket_id) == ["google"]


def test_free_text_roas_clarification_over_http(api):
    """Kiểm tra Manager tự gõ "lấy roas báo cáo nhé" (không phải chip) → Planner hiểu là ROAS báo cáo → ready."""
    fake = RecordingPlannerLLM(_query_metric("reported_roas", ["marketing"]), "reported_roas", "ROAS")
    _use_llm(fake)
    ticket_id = _create(api, {"question": PLAIN_ROAS})
    assert api.get(_url(ticket_id), headers=MANAGER).json()["ticket"]["status"] == "needs_clarification"

    free_text = "lấy roas báo cáo nhé"
    body = _clarify(api, ticket_id, free_text)

    assert body["ticket"]["status"] == "awaiting_plan_approval", body.get("error")
    assert body["clarifications"] == [free_text]
    assert _planned_metric(api, ticket_id) == "reported_roas"


def test_clarification_planner_error_returns_502_and_keeps_ticket(api):
    """Kiểm tra lượt làm rõ mà LLM trả rác → 502 planner_error; ticket vẫn hỏi lại, chưa ghi câu trả lời, bấm lại được."""
    _use_llm(RecordingPlannerLLM(_query_metric("reported_roas", ["marketing"]), "reported_roas", "ROAS"))
    ticket_id = _create(api, {"question": PLAIN_ROAS})
    before = api.get(_url(ticket_id), headers=MANAGER).json()
    chip = "Dùng ROAS báo cáo."

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(lambda _m: AIMessage(content="không phải JSON"))
    resp = api.post(_url(ticket_id, "/clarification"), json={"choice": chip}, headers=MANAGER)

    assert resp.status_code == 502
    assert resp.json()["code"] == "planner_error"  # message đổi theo loại lỗi (PR #121), chỉ khóa code
    after = api.get(_url(ticket_id), headers=MANAGER).json()
    assert (after["ticket"]["status"], after["clarifications"]) == ("needs_clarification", [])
    assert after["error"] == before["error"]  # chip cũ vẫn còn để bấm lại

    _use_llm(RecordingPlannerLLM(_query_metric("reported_roas", ["marketing"]), "reported_roas", "ROAS"))
    assert _clarify(api, ticket_id, chip)["ticket"]["status"] == "awaiting_plan_approval"


def test_api_error_logs_status_and_code_only(api, caplog):
    """Kiểm tra lỗi service qua HTTP ghi 1 dòng log `api error` (ticket_id, status, code), không ghi message."""
    clear = _create(api)

    with caplog.at_level(logging.INFO, logger="ai20k.api"):
        response = api.post(_url(clear, "/clarification"), json={"choice": "Tháng 10/2026"}, headers=MANAGER)

    assert response.status_code == 409
    messages = [record.getMessage() for record in caplog.records if record.name == "ai20k.api"]
    assert messages == [f"api error ticket={clear} status=409 code=conflict"]
    assert response.json()["message"] not in " ".join(messages)


def test_source_error_fails_ticket_over_http(api, connector):
    """Kiểm tra 1 nguồn lỗi ở Gate 1 → 200 + ticket failed, error source_error (lỗi nghiệp vụ, không phải 5xx)."""
    connector.fail_domain = "sales"
    ticket_id = _create(api)

    body = _approve_gate1(api, ticket_id)

    assert (body["ticket"]["status"], body["error"]["code"], body["draft_report"]) == ("failed", "source_error", None)


def test_gate2_reject_feedback_visible_to_manager(api, connector):
    """Kiểm tra reject ở Gate 2 → Manager thấy status rejected + feedback, không có report."""
    ticket_id = _create(api)
    _approve_gate1(api, ticket_id)

    resp = api.post(
        _url(ticket_id, "/report/decision"), json={"action": "reject", "revision": 1, "feedback": "Thiếu kênh"},
        headers=ANALYST,
    )

    manager = api.get(_url(ticket_id), headers=MANAGER).json()
    assert resp.status_code == 200
    assert (manager["ticket"]["status"], manager["ticket"]["feedback"]) == ("rejected", "Thiếu kênh")
    assert manager["published_report"] is None


# ----- PLANNER_LLM=stub (bước 3b) -----


def test_stub_mode_labels_plan_and_response(api, settings):
    """Kiểm tra PLANNER_LLM=stub đi qua get_planner_llm thật: plan có nhãn MOCK, response có header X-Planner-Mode."""
    app.dependency_overrides.pop(routes.get_planner_llm)  # dùng dependency thật, đọc settings
    settings.planner_llm = "stub"

    created = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    plan = api.get(_url(created.json()["ticket"]["ticket_id"], "/plan"), headers=ANALYST)

    assert created.headers["X-Planner-Mode"] == "stub"
    assert plan.json()["summary"].startswith(STUB_PLANNER_LABEL)


def test_openai_mode_has_no_mock_label(api):
    """Kiểm tra chế độ mặc định (openai): không header stub, summary không có nhãn MOCK."""
    created = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    plan = api.get(_url(created.json()["ticket"]["ticket_id"], "/plan"), headers=ANALYST)

    assert "X-Planner-Mode" not in created.headers
    assert not plan.json()["summary"].startswith("[MOCK")


# ----- Gate 2 revise qua HTTP -----

REVISE_REPORT = {"action": "revise", "revision": 1, "feedback": "Trình bày dạng bảng"}


def test_gate2_revise_regenerates_draft_over_http(api, connector):
    """Kiểm tra regenerate_report thật (LLM giả chọn layout bảng): draft revision 2, cùng evidence, publish được."""
    presentation = {"detail": "standard", "language": "plain", "layout": "table"}
    app.dependency_overrides[routes.get_planner_llm] = lambda: _revision_llm(
        report_reply={"status": "ready", "presentation": presentation}
    )
    ticket_id = _create(api)
    old = _approve_gate1(api, ticket_id)["draft_report"]
    assert old["revision"] == 1

    resp = api.post(_url(ticket_id, "/report/decision"), json=REVISE_REPORT, headers=ANALYST)
    assert resp.status_code == 200
    body = resp.json()
    draft = body["draft_report"]
    assert (body["ticket"]["status"], draft["revision"], body["plan"]["revision"]) == ("awaiting_report_review", 2, 1)
    assert draft["evidence"] == old["evidence"] and draft["report_id"] != old["report_id"]
    assert "| --- |" in draft["summary_text"]  # layout bảng

    publish = api.post(_url(ticket_id, "/report/decision"), json={**APPROVE, "report_revision": 2}, headers=ANALYST)
    assert (publish.status_code, publish.json()["ticket"]["status"]) == (200, "published")


def test_gate2_revise_needs_clarification_returns_422_chips(api, connector):
    """Kiểm tra LLM giả trả needs_clarification → 422 Error có chip cố định, draft revision 1 giữ nguyên."""
    app.dependency_overrides[routes.get_planner_llm] = lambda: _revision_llm(report_reply={"status": "needs_clarification"})
    ticket_id = _create(api)
    _approve_gate1(api, ticket_id)

    resp = api.post(_url(ticket_id, "/report/decision"), json=REVISE_REPORT, headers=ANALYST)
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "needs_clarification" and len(body["suggestions"]) == 3
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["draft_report"]["revision"]) == ("awaiting_report_review", 1)


def test_gate2_revise_requires_replan_refused_by_planner_returns_422(api, connector):
    """Kiểm tra requires_replan → revise_query_plan thật; Planner ra needs_clarification → 422, vẫn ở Gate 2."""
    app.dependency_overrides[routes.get_planner_llm] = lambda: _revision_llm(
        revision_reply={"status": "needs_clarification"}, report_reply={"status": "requires_replan"}
    )
    ticket_id = _create(api)
    old = _approve_gate1(api, ticket_id)["draft_report"]

    resp = api.post(
        _url(ticket_id, "/report/decision"), json={**REVISE_REPORT, "feedback": "Thêm kênh tiktok"}, headers=ANALYST,
    )
    assert (resp.status_code, resp.json()["code"]) == (422, "needs_clarification")
    assert resp.json()["suggestions"]
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["plan"]["revision"]) == ("awaiting_report_review", 1)
    assert view["draft_report"] == old


def test_nfd_text_is_stored_as_nfc_and_parsed_over_http(api):
    """Kiểm tra câu hỏi + góp ý revise gõ NFD qua API: lưu NFC, Planner đọc đúng kỳ, Revise đổi đúng kỳ."""
    from unicodedata import normalize

    nfd_question = normalize("NFD", QUESTION)
    ticket_id = _create(api, {"question": nfd_question})

    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert view["ticket"]["question"] == QUESTION  # lưu NFC
    assert view["ticket"]["status"] == "awaiting_plan_approval"
    assert view["plan"]["params"]["period_start"] == "2026-10-01"

    feedback = normalize("NFD", "Đổi kỳ sang tháng 9/2026")
    resp = api.post(_url(ticket_id, "/plan/decision"), json={"action": "revise", "revision": 1, "feedback": feedback},
                    headers=ANALYST)
    assert resp.status_code == 200, resp.json()
    assert (resp.json()["plan"]["revision"], resp.json()["plan"]["params"]["period_start"]) == (2, "2026-09-01")


@pytest.mark.parametrize(
    ("model", "field", "extra"),
    [
        ("TicketCreate", "question", {}),
        ("ClarificationAnswer", "choice", {}),
        ("PlanDecision", "feedback", {"action": "reject", "revision": 1}),
        ("ReportDecision", "feedback", {"action": "reject", "revision": 1}),
        ("ReportDecision", "edited_summary", {"action": "approve", "revision": 1}),
    ],
)
def test_api_text_fields_normalize_to_nfc(model, field, extra):
    """Kiểm tra mọi field chữ người dùng gõ ở API được đưa về NFC trước khi lưu."""
    from unicodedata import normalize

    from src.models import schemas

    text = "Chỉ lấy kênh TikTok tháng 10/2026"
    parsed = getattr(schemas, model).model_validate({**extra, field: normalize("NFD", text)})

    assert getattr(parsed, field) == text


# ----- Business Insights ở Gate 2 qua HTTP (#146) -----


def _insight_llm(fail=False):
    """LLM giả cho insight: trích claim đầu / cuối của catalog; `fail` → raise (giả provider lỗi)."""

    def reply(messages):
        if fail:
            raise RuntimeError("provider down")
        refs = list(json.loads(messages[1].content)["verified_claims"])
        return AIMessage(content=json.dumps({"insights": [
            {"text": "Reported ROAS cao hơn Reconciled ROAS.", "claim_refs": refs[:1]},
            {"text": "Nên xem thêm kỳ trước.", "claim_refs": refs[-1:]},
        ]}))

    return RunnableLambda(reply)


@pytest.fixture
def insights_on(settings, monkeypatch):
    """Bật cờ + thay LLM insight bằng bản giả (không gọi provider)."""
    settings.business_insights_enabled = True
    state = {"fail": False}
    real = routes.BusinessInsightService
    monkeypatch.setattr(
        routes, "BusinessInsightService",
        lambda *, timeout, stub: real(timeout=timeout, llm=_insight_llm(state["fail"])),
    )
    return state


def test_insights_flag_off_keeps_responses_unchanged(api, connector):
    """Cờ tắt (mặc định): không có key business_insights ở draft / publish, endpoint evidence 409."""
    ticket_id = _create(api)
    draft = _approve_gate1(api, ticket_id)["draft_report"]
    assert "business_insights" not in draft
    resp = api.get(_url(ticket_id, "/report/insights/evidence"), headers=ANALYST)
    assert resp.status_code == 409
    bad = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": 1, "insight_review": {"action": "regenerate"},
        "feedback": "x",
    })
    assert bad.status_code == 422
    assert api.post(_url(ticket_id, "/report/decision"), json=APPROVE, headers=ANALYST).status_code == 200
    report = api.get(_url(ticket_id), headers=MANAGER).json()["published_report"]
    assert "business_insights" not in report


def test_insights_flag_on_review_and_publish_over_http(api, connector, insights_on):
    """Cờ bật: draft có insight → evidence (Analyst) → verify 1 insight → publish chỉ insight đã verify."""
    ticket_id = _create(api)
    draft = _approve_gate1(api, ticket_id)["draft_report"]
    items = draft["business_insights"]["insights"]
    assert len(items) == 2
    assert {item["review_status"] for item in items} == {"pending"}
    assert all(item["operands"] and item["content_hash"] for item in items)
    revision = draft["revision"]

    assert api.get(_url(ticket_id, "/report/insights/evidence"), headers=MANAGER).status_code == 403
    evidence = api.get(_url(ticket_id, "/report/insights/evidence"), headers=ANALYST)
    assert evidence.status_code == 200
    assert evidence.json()["report_revision"] == revision
    assert set(items[0]["claim_refs"]) <= set(evidence.json()["verified_claims"])

    first = items[0]
    verify = {"action": "verify", "insight_id": first["insight_id"],
              "content_hash": first["content_hash"], "evidence_refs": first["claim_refs"]}
    stale = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": revision + 1, "insight_review": verify,
    })
    assert stale.status_code == 409
    wrong_hash = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": revision,
        "insight_review": {**verify, "content_hash": "0" * 64},
    })
    assert wrong_hash.status_code == 422
    ok = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": revision, "insight_review": verify,
    })
    assert ok.status_code == 200
    statuses = [item["review_status"] for item in ok.json()["draft_report"]["business_insights"]["insights"]]
    assert statuses == ["verified", "pending"]
    assert ok.json()["insight_gate"] == {"total": 2, "publishable": 1, "blocking": 1}
    assert api.get(_url(ticket_id), headers=MANAGER).json().get("insight_gate") is None

    # Còn 1 insight chưa xác minh → approve bị chặn, không bỏ im lặng.
    blocked = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST,
                       json={**APPROVE, "report_revision": revision})
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "invalid_request" and "1/2" in blocked.json()["message"]
    assert api.get(_url(ticket_id), headers=ANALYST).json()["ticket"]["status"] == "awaiting_report_review"

    # Bỏ insight thứ 2 → revision + 1, mọi insight về pending → verify lại insight còn lại rồi mới publish.
    removed = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": revision,
        "insight_review": {"action": "remove", "insight_id": items[1]["insight_id"]},
    }).json()
    revision = removed["draft_report"]["revision"]
    kept = removed["draft_report"]["business_insights"]["insights"][0]
    assert removed["insight_gate"] == {"total": 1, "publishable": 0, "blocking": 1}
    reverify = {**verify, "content_hash": kept["content_hash"], "evidence_refs": kept["claim_refs"]}
    assert api.post(_url(ticket_id, "/report/decision"), headers=ANALYST, json={
        "action": "revise", "revision": 1, "report_revision": revision, "insight_review": reverify,
    }).json()["insight_gate"] == {"total": 1, "publishable": 1, "blocking": 0}

    published = api.post(_url(ticket_id, "/report/decision"), headers=ANALYST,
                         json={**APPROVE, "report_revision": revision})
    assert published.status_code == 200
    report = api.get(_url(ticket_id), headers=MANAGER).json()["published_report"]
    assert [item["insight_id"] for item in report["business_insights"]] == [first["insight_id"]]
    assert report["business_insights"][0]["operands"] == first["operands"]


def test_insights_llm_failure_still_creates_draft(api, connector, insights_on):
    """Cờ bật nhưng LLM insight lỗi → Gate 1 vẫn ra draft, không có business_insights, approve như cũ."""
    insights_on["fail"] = True
    ticket_id = _create(api)
    gate1 = _approve_gate1(api, ticket_id)
    assert gate1["ticket"]["status"] == "awaiting_report_review"
    assert "business_insights" not in gate1["draft_report"]
    assert api.post(_url(ticket_id, "/report/decision"), json=APPROVE, headers=ANALYST).status_code == 200


# ----- AR12 #6: LLM điền số sai ràng buộc mọi lượt → hỏi lại, không 502 -----


def _always(reply):
    calls = []

    def respond(messages):
        calls.append(messages)
        return AIMessage(content=json.dumps(reply))

    return RunnableLambda(respond), calls


def test_planner_value_error_every_retry_asks_back_instead_of_502(api):
    """Kiểm tra LLM điền low_ratio = 1.5 (> 1) cả 2 lượt → ticket needs_clarification + gợi ý diễn đạt lại, không 502."""
    from src.services.ticket_service import REPHRASE_SUGGESTION

    llm, calls = _always({
        "status": "ready", "intent": "UC03", "domains": ["marketing", "sales"],
        "metrics": ["reported_roas", "reconciled_roas"], "filters": {"grain": "month", "low_ratio": 1.5},
        "suggestions": [],
    })
    app.dependency_overrides[routes.get_planner_llm] = lambda: llm
    resp = api.post("/api/v1/tickets", json={"question": "Campaign nào ROAS báo cáo cao nhưng ROAS đối soát thấp "
                                                         "tháng 10/2026?"}, headers=MANAGER)
    assert len(calls) == 2
    assert resp.status_code == 200
    assert resp.json()["ticket"]["status"] == "needs_clarification"
    assert resp.json()["error"]["suggestions"] == [REPHRASE_SUGGESTION]


def test_planner_unknown_field_every_retry_still_502(api):
    """Đối chứng (redteam RT2-SQL): field lạ "sql" cả 2 lượt vẫn 502, ticket không được lưu."""
    llm, _ = _always({"status": "ready", "sql": "DELETE FROM orders"})
    app.dependency_overrides[routes.get_planner_llm] = lambda: llm
    resp = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    assert resp.status_code == 502
    assert routes._TICKETS == {}
