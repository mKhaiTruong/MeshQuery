"""Validator của TicketCreate / Ticket / Error / TicketView + model Gate 1 / Gate 2 (src/models/schemas.py, contract mục 4–5)."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from src.models.schemas import (
    ClarificationAnswer,
    DomainResult,
    DraftReport,
    Error,
    EvidenceBundle,
    PlanDecision,
    PublishedReport,
    QueryPlan,
    ReportDecision,
    Ticket,
    TicketCreate,
    TicketView,
)

# ---------------------------------------------------------------------------
# Validator của TicketCreate / Ticket / Error / TicketView (src/models/schemas.py)
# ---------------------------------------------------------------------------

_NOW = datetime(2026, 11, 19, tzinfo=UTC)


def _ticket(status, **extra):
    return Ticket(
        ticket_id="t1", created_by="mgr_01", question="q", status=status,
        created_at=_NOW, updated_at=_NOW, **extra,
    )


def _err(code, **extra):
    return Error(code=code, message="Thông báo lỗi", **extra)


def test_ticket_create_defaults():
    """Kiểm tra giá trị mặc định grain=month, priority=normal, period_hint=None."""
    req = TicketCreate(question="q")
    assert (req.grain, req.priority, req.period_hint) == ("month", "normal", None)


@pytest.mark.parametrize("hint", ["2026-W01", "2026-W43", "2026-W53"])  # 2026 có 53 tuần ISO
def test_ticket_create_accepts_week_period_hint(hint):
    """Kiểm tra ISO week hợp lệ khi grain=week, gồm cả W53 của năm có 53 tuần."""
    assert TicketCreate(question="q", grain="week", period_hint=hint).period_hint == hint


@pytest.mark.parametrize(
    ("grain", "hint"),
    [
        ("month", "2026-10\n"),
        ("week", "2026-W43\n"),
        ("week", "2025-W53"),  # regex cho qua, nhưng 2025 chỉ có 52 tuần
        ("week", "2026-W00"),
        ("week", "2026-W54"),
    ],
)
def test_ticket_create_rejects_bad_period_hint(grain, hint):
    """Kiểm tra period_hint có \\n cuối hoặc tuần ISO không tồn tại bị chặn."""
    with pytest.raises(ValidationError):
        TicketCreate(question="q", grain=grain, period_hint=hint)


def test_ticket_rejects_naive_datetime():
    """Kiểm tra created_at / updated_at không có timezone bị chặn (AwareDatetime)."""
    naive = datetime(2026, 11, 19)
    fields = dict(ticket_id="t1", created_by="mgr_01", question="q", status="published")
    with pytest.raises(ValidationError):
        Ticket(**fields, created_at=naive, updated_at=_NOW)
    with pytest.raises(ValidationError):
        Ticket(**fields, created_at=_NOW, updated_at=naive)


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "published", "feedback": "lý do"},  # feedback chỉ khi rejected
        {"status": "rejected", "updated_at": _NOW - timedelta(seconds=1)},
    ],
)
def test_ticket_rejects_invalid_fields(extra):
    """Kiểm tra Ticket chặn feedback sai status và updated_at trước created_at."""
    fields = dict(ticket_id="t1", created_by="mgr_01", question="q", created_at=_NOW, updated_at=_NOW)
    with pytest.raises(ValidationError):
        Ticket(**{**fields, **extra})


@pytest.mark.parametrize(
    "kwargs",
    [
        {"code": "source_error", "denied_domains": ["sales"]},  # denied_domains chỉ cho forbidden
        {"code": "forbidden"},  # forbidden thiếu denied_domains
        {"code": "needs_clarification"},  # thiếu suggestions
    ],
)
def test_error_rejects_invalid_fields(kwargs):
    """Kiểm tra Error ép field riêng theo code."""
    with pytest.raises(ValidationError):
        _err(**kwargs)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("needs_clarification", _err("needs_clarification", suggestions=["Tháng 10/2026"])),
        ("unsupported", _err("unsupported")),
        ("unsupported", _err("write_not_allowed")),
        ("awaiting_plan_approval", None),
        ("awaiting_plan_approval", _err("too_broad", suggestions=["Thu hẹp kênh"])),
        ("awaiting_report_review", None),
        ("published", None),
        ("rejected", None),
        ("failed", _err("source_error")),
        ("failed", _err("grain_error")),
    ],
)
def test_ticket_view_accepts_valid_status_error(status, error):
    """Kiểm tra mọi cặp (status, error) hợp lệ theo bảng mục 3 đều qua validator."""
    TicketView(ticket=_ticket(status), error=error)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("needs_clarification", None),  # bắt buộc có error
        ("needs_clarification", _err("unsupported")),
        ("unsupported", None),
        ("unsupported", _err("source_error")),
        ("failed", None),
        ("failed", _err("too_broad")),
        ("awaiting_plan_approval", _err("source_error")),  # chỉ too_broad
        ("awaiting_plan_approval", _err("forbidden", denied_domains=["sales"])),  # forbidden là body 403
        ("awaiting_report_review", _err("source_error")),  # không được có error
        ("published", _err("source_error")),
        ("rejected", _err("unsupported")),
    ],
)
def test_ticket_view_rejects_invalid_status_error(status, error):
    """Kiểm tra cặp (status, error) sai bảng mục 3 bị chặn bằng ValidationError."""
    with pytest.raises(ValidationError):
        TicketView(ticket=_ticket(status), error=error)


# ---------------------------------------------------------------------------
# Validator của field mới trên Ticket + model Gate 1 / Gate 2 (contract mục 4–5)
# ---------------------------------------------------------------------------


def _plan(revision=1):
    return QueryPlan.model_validate({
        "status": "awaiting_approval",
        "revision": revision,
        "domains": ["marketing", "sales"],
        "metrics": ["reconciled_roas"],
        "operations": [{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": "Reconciled ROAS theo campaign",
        "queries": [
            {
                "query_id": f"q_{domain}_1", "domain": domain, "period": "2026-10", "source": "postgres",
                "template_id": domain, "template_version": 1, "kind": "template", "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for domain in ("marketing", "sales")
        ],
    })


def _domain_result():
    return DomainResult(
        query_id="q_marketing_1", domain="marketing", status="ok",
        columns=["period", "campaign_id"], rows=[["2026-10", "tt_3007"]], elapsed_ms=3,
    )


def _evidence(revision=1, number="skipped", **extra):
    return EvidenceBundle(
        plan_revision=revision, domain_results=[_domain_result()], rows=[],
        checks={"grain": "pass", "number": number}, **extra,
    )


def _draft(revision=1, summary_text=None, number="skipped"):
    return DraftReport(report_id="rp_1", summary_text=summary_text, evidence=_evidence(revision, number))


def _published(**extra):
    fields = dict(
        report_id="rp_1", summary_text="Tóm tắt", rows=[], approved_by="ana_all", published_at=_NOW,
        sources=[{"domain": "marketing", "tables": [], "metric_definition": "Reported ROAS", "template_id": "mkt"}],
    )
    return PublishedReport(**{**fields, **extra})


def test_ticket_keeps_create_fields_with_defaults():
    """Kiểm tra Ticket có priority / grain / period_hint, mặc định giống TicketCreate."""
    assert (_ticket("published").priority, _ticket("published").grain, _ticket("published").period_hint) == (
        "normal", "month", None,
    )
    week = _ticket("published", priority="high", grain="week", period_hint="2026-W43")
    assert (week.priority, week.grain, week.period_hint) == ("high", "week", "2026-W43")


@pytest.mark.parametrize(
    "extra",
    [
        {"grain": "week", "period_hint": "2026-10"},  # hint kiểu tháng nhưng grain=week
        {"period_hint": "2026-W43"},  # grain mặc định month
        {"priority": "urgent"},
    ],
)
def test_ticket_rejects_bad_create_fields(extra):
    """Kiểm tra Ticket áp cùng luật period_hint theo grain như TicketCreate."""
    with pytest.raises(ValidationError):
        _ticket("published", **extra)


@pytest.mark.parametrize("body", [{"choice": "   "}, {"choice": ""}, {}, {"choice": "Tháng 10/2026", "x": 1}])
def test_clarification_answer_rejects_invalid_body(body):
    """Kiểm tra choice rỗng / toàn khoảng trắng / thiếu / kèm field lạ → lỗi (422 ở route)."""
    with pytest.raises(ValidationError):
        ClarificationAnswer.model_validate(body)


@pytest.mark.parametrize("body", [{"confirm": True, "choice": "Tháng 10/2026"}, {"confirm": False}])
def test_clarification_answer_needs_exactly_one_of_confirm_or_choice(body):
    """Kiểm tra confirm=true kèm choice, hoặc confirm=false thiếu choice → lỗi (422 ở route)."""
    with pytest.raises(ValidationError):
        ClarificationAnswer.model_validate(body)


@pytest.mark.parametrize(
    ("body", "expected"),
    [({"confirm": True}, (None, True)), ({"choice": "Tháng 10/2026"}, ("Tháng 10/2026", False))],
)
def test_clarification_answer_accepts_confirm_or_choice(body, expected):
    """Kiểm tra 2 body hợp lệ: bấm [Đúng] (chỉ confirm) và "Chat thêm" (chỉ choice, như cũ)."""
    answer = ClarificationAnswer.model_validate(body)
    assert (answer.choice, answer.confirm) == expected


_PROPOSAL = {
    "interpretation": "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?",
    "slots": {"metric": "reconciled_roas", "period": "2026-10", "channels": None, "exclude_channels": ["facebook"]},
}


def test_error_proposal_round_trips_with_needs_clarification():
    """Kiểm tra Error.proposal hợp lệ với needs_clarification và giữ suggestions như cũ."""
    error = Error(code="needs_clarification", message=_PROPOSAL["interpretation"], suggestions=["Chat thêm"],
                  proposal=_PROPOSAL)
    assert error.proposal.slots.exclude_channels == ["facebook"]
    assert Error.model_validate(error.model_dump()) == error


@pytest.mark.parametrize("code", ["unsupported", "too_broad", "source_error"])
def test_error_proposal_rejected_for_other_codes(code):
    """Kiểm tra proposal chỉ đi với needs_clarification; code khác → ValidationError."""
    with pytest.raises(ValidationError, match="proposal"):
        Error(code=code, message="x", suggestions=["a"], proposal=_PROPOSAL)


def test_plan_decision_approve_needs_no_feedback():
    """Kiểm tra approve hợp lệ chỉ với action + revision (ví dụ mục 6.1 bước ④)."""
    decision = PlanDecision.model_validate_json('{"action": "approve", "revision": 1}')
    assert (decision.feedback, decision.confirmed_variants) == (None, None)


@pytest.mark.parametrize(
    "body",
    [
        '{"action": "revise", "revision": 1}',  # revise thiếu feedback
        '{"action": "reject", "revision": 1, "feedback": "  "}',  # feedback toàn khoảng trắng
        '{"action": "approve", "revision": "1"}',  # strict: không ép string thành int
        '{"action": "approve", "revision": true}',
        '{"action": "approve", "revision": 0}',
        '{"action": "publish", "revision": 1}',
        '{"action": "approve", "revision": 1, "sql": "DROP TABLE x"}',
    ],
)
def test_decisions_reject_invalid_body(body):
    """Kiểm tra cả PlanDecision lẫn ReportDecision chặn body sai (422 ở route)."""
    for model in (PlanDecision, ReportDecision):
        with pytest.raises(ValidationError):
            model.model_validate_json(body)


def test_report_decision_rejects_blank_edited_summary():
    """Kiểm tra edited_summary toàn khoảng trắng bị chặn (publish ra summary rỗng)."""
    with pytest.raises(ValidationError):
        ReportDecision(action="approve", revision=1, edited_summary="   ")


def test_draft_report_without_aggregator_is_valid():
    """Kiểm tra DraftReport kiểu RawReportBuilder: rows rỗng, summary null, number skipped."""
    draft = _draft()
    assert (draft.summary_text, draft.evidence.rows, draft.evidence.checks.number) == (None, [], "skipped")


@pytest.mark.parametrize(
    ("summary_text", "number"),
    [("Tóm tắt", "fail"), (None, "pass")],  # fail phải null; pass phải có lời
)
def test_draft_report_summary_must_match_number_check(summary_text, number):
    """Kiểm tra summary_text khớp checks.number (contract mục 5 › DraftReport)."""
    with pytest.raises(ValidationError):
        _draft(summary_text=summary_text, number=number)


def test_evidence_rejects_rows_when_grain_fails():
    """Kiểm tra grain=fail thì không được có dòng đã join."""
    row = {
        "period": "2026-10", "campaign_id": "tt_3007", "campaign_name": "TikTok", "channel": "tiktok",
        "ad_spend": 1, "attributed_revenue": 1, "reconciled_revenue": 1, "reported_roas": 1, "reconciled_roas": 1,
        "currency": "VND",
    }
    with pytest.raises(ValidationError):
        EvidenceBundle(
            plan_revision=1, domain_results=[_domain_result()], rows=[row], checks={"grain": "fail", "number": "skipped"},
        )
    with pytest.raises(ValidationError):  # phải có ít nhất 1 bảng thô
        EvidenceBundle(plan_revision=1, domain_results=[], rows=[], checks={"grain": "pass", "number": "skipped"})


@pytest.mark.parametrize("extra", [{"summary_text": "  "}, {"sources": []}, {"published_at": datetime(2026, 11, 21)}])
def test_published_report_rejects_invalid_fields(extra):
    """Kiểm tra PublishedReport bắt buộc summary có chữ, ≥ 1 source, published_at có timezone."""
    with pytest.raises(ValidationError):
        _published(**extra)


def test_ticket_view_analyst_gate2_round_trips_json():
    """Kiểm tra view Analyst ở Gate 2 (plan + draft) serialize JSON rồi parse lại vẫn bằng nhau."""
    view = TicketView(ticket=_ticket("awaiting_report_review"), plan=_plan(), draft_report=_draft())
    assert TicketView.model_validate_json(view.model_dump_json()) == view


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ticket": _ticket("awaiting_plan_approval"), "draft_report": _draft()},  # draft chỉ ở Gate 2
        {"ticket": _ticket("awaiting_report_review"), "published_report": _published()},
        {"ticket": _ticket("awaiting_report_review"), "plan": _plan(revision=2), "draft_report": _draft(revision=1)},
    ],
)
def test_ticket_view_rejects_report_in_wrong_status(kwargs):
    """Kiểm tra draft / published report sai status, hoặc draft lệch revision với plan → lỗi."""
    with pytest.raises(ValidationError):
        TicketView(**kwargs)


def test_ticket_view_allows_filtered_views():
    """Kiểm tra view đã lọc (Manager / Analyst thiếu quyền) không bắt buộc có plan, draft."""
    TicketView(ticket=_ticket("awaiting_report_review"))
    TicketView(ticket=_ticket("published"), published_report=_published())
