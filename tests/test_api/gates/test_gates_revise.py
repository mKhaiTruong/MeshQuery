"""HTTP: Gate 1 revise plan, PLANNER_LLM=stub, Gate 2 revise report."""


import pytest

from src.api import routes
from src.main import app
from src.models.schemas import QueryPlan
from src.services.llm import STUB_PLANNER_LABEL
from src.services.revise_examples import revise_examples
from tests.test_api.http_support import (
    ANALYST,
    APPROVE,
    MANAGER,
    QUESTION,
    _approve_gate1,
    _create,
    _revision_llm,
    _url,
)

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
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    # Cả 2 code đều có chip: mẫu góp ý tính từ plan đang xem, UI bấm chip = điền vào ô góp ý.
    examples = revise_examples(QueryPlan.model_validate(view["plan"]))
    assert examples and body["suggestions"][-len(examples):] == examples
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
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert set(revise_examples(QueryPlan.model_validate(view["plan"]))) <= set(body["suggestions"])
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
