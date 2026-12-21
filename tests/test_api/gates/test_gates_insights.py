"""HTTP: Business Insights ở Gate 2 (#146) + LLM điền số sai mọi lượt → hỏi lại, không 502 (AR12 #6)."""

import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.api import routes
from src.main import app
from tests.test_api.http_support import (
    ANALYST,
    APPROVE,
    MANAGER,
    QUESTION,
    _approve_gate1,
    _create,
    _url,
)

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
    monkeypatch.setenv("BUSINESS_INSIGHTS_ENABLED", "1")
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
