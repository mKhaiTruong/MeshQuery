"""Dùng chung cho test HTTP ticket: header từng vai, câu UC03 mẫu, FakeConnector, tạo ticket / duyệt Gate 1."""



import json

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.services.db_connectors import ConnectorError, QueryResult
from src.services.llm import stub_planner_llm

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
