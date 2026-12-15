"""HTTP: bấm chip 2 lượt (ticket_service ghép câu gốc + chip rồi Planner đọc lại)."""

import json
import logging

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.api import routes
from src.main import app
from tests.test_api.http_support import (
    ANALYST,
    MANAGER,
    _approve_gate1,
    _create,
    _url,
)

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
