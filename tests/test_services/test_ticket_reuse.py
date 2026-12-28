"""Câu đã được duyệt thì hỏi lại không bắt Analyst làm lại (ticket_reuse.py): trúng khi nào, số đổi thì đi đâu.

Câu còn đang ở Analyst mà gửi lại: test_ticket_join.py.
"""

from datetime import date
from types import SimpleNamespace

import pytest

from src.agents.query_registry import as_of_date
from src.models.report_context import AskedRange
from src.models.schemas import ClarificationAnswer, Operation, PlanDecision, ReportDecision, TicketCreate
from src.services.db_connectors import ConnectorError, QueryResult
from src.services.metric_evidence import build_metric_table
from src.services.pipeline_monitor import MONITOR
from src.services.report_builder import metric_definition
from src.services.ticket_repository import record_from_json, record_to_json
from src.services.ticket_reuse import report_context, same_numbers
from tests.test_services.test_metric_evidence import MKT_ROWS, make_plan, marketing_result
from tests.test_services.ticket_support import (
    ANA,
    ANA_MKT,
    APPROVE,
    MGR,
    MGR_2,
    PUBLISH,
    QUESTION,
    FakeConnector,
    FakePlanner,
    _service,
    needs_clarification,
    ready,
    sales_result,
)

ASK = TicketCreate(question=QUESTION)


def _new_sales(value=300):
    rows = [{"period": "2026-10", "campaign_id": "tt_3007", "reconciled_revenue": value}]
    return QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], rows, 1, 6.8)


async def _sent(service, request=ASK, answers=(), viewer=MGR):
    """Hỏi → (trả lời) → Gate 1 → Gate 2 → đã gửi."""
    record = await service.create(request, viewer, FakeConnector())
    for answer in answers:
        await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=answer), viewer, FakeConnector())
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, FakeConnector())
    return await service.decide_report(record.ticket.ticket_id, PUBLISH, ANA)


async def test_same_question_same_numbers_is_ready_at_once():
    service = _service(ready())
    first = await _sent(service)
    again = await service.create(TicketCreate(question=f"  {QUESTION.upper()} "), MGR, FakeConnector())

    assert again.ticket.status == "published"
    assert len(service._planner.tickets) == 1  # không gọi Planner / LLM lần 2
    assert again.published_report.approved_by == "ana_all"
    assert again.published_report.published_at == first.published_report.published_at
    assert again.published_report.summary_text == first.published_report.summary_text
    view = service.view(again, MGR)
    assert view.report_context.rechecked_at == again.rechecked_at is not None
    assert service.view(first, MGR).report_context.rechecked_at is None
    # Lần 3 lấy từ lần 2 vẫn được.
    assert (await service.create(ASK, MGR, FakeConnector())).ticket.status == "published"


async def test_reused_report_gets_the_sources_written_by_todays_rules():
    service = _service(ready())
    first = await _sent(service)
    right = first.published_report.sources
    first.published_report = first.published_report.model_copy(update={"sources": []})  # báo cáo cũ, chân ghi sai
    service.store.save(first)
    again = await service.create(ASK, MGR, FakeConnector())
    assert again.published_report.sources == right != []


async def test_new_numbers_go_to_gate_2_and_the_manager_sees_none_of_them():
    service = _service(ready())
    first = await _sent(service)
    connector = FakeConnector({"marketing": FakeConnector().results["marketing"], "sales": _new_sales()})
    again = await service.create(ASK, MGR, connector)

    assert again.ticket.status == "awaiting_report_review"
    manager, analyst = service.view(again, MGR), service.view(again, ANA)
    assert (manager.published_report, manager.draft_report, manager.previous_report, manager.report_context) == (None,) * 4
    assert analyst.previous_report == first.published_report
    assert analyst.draft_report.evidence.domain_results[1].rows == [["2026-10", "tt_3007", 300]]
    assert service.view(again, ANA_MKT).previous_report is None  # thiếu quyền Sales

    sent = await service.decide_report(again.ticket.ticket_id, PUBLISH, ANA)
    assert sent.ticket.status == "published" and sent.rechecked_at is None
    # Bản mới thành bản đã duyệt: hỏi nữa thì so với nó.
    assert (await service.create(ASK, MGR, connector)).rechecked_at is not None


async def test_recheck_uses_todays_as_of_date_so_late_refunds_count():
    service = _service(ready())
    await _sent(service)
    connector = FakeConnector()
    again = await service.create(ASK, MGR, connector)
    assert dict(connector.calls)["sales"]["as_of_date"] == as_of_date() == again.bindings["q_sales_1"]["as_of_date"]
    assert isinstance(as_of_date(), date)


@pytest.mark.parametrize("request_", [
    TicketCreate(question=QUESTION + " Chỉ TikTok"),
    TicketCreate(question=QUESTION, grain="week"),
    TicketCreate(question=QUESTION, period_hint="2026-10"),
])
async def test_a_different_question_is_asked_as_usual(request_):
    service = _service(ready(), ready())
    await _sent(service)
    again = await service.create(request_, MGR, FakeConnector())
    assert again.ticket.status == "awaiting_plan_approval" and len(service._planner.tickets) == 2


@pytest.mark.parametrize("typed", [
    "cp ads t10 so voi t11.26, tru kenh gg",
    "cp ads T10 so với T11-2026, trừ kênh Google",
    "chi phí quảng cáo tháng 10 so với tháng 11/2026, trừ kênh gg",
])
async def test_the_same_question_typed_another_way_is_reused(typed):
    service = _service(ready())
    await _sent(service, TicketCreate(question="cp ads t10 so voi t11/26, tru kenh gg"))
    again = await service.create(TicketCreate(question=typed), MGR, FakeConnector())
    assert again.ticket.status == "published" and len(service._planner.tickets) == 1
    assert again.ticket.question == typed  # Manager vẫn thấy đúng chữ mình gõ


@pytest.mark.parametrize("other", [
    "cp ads t10 so voi t11.25, tru kenh gg",  # năm khác
    "cp ads t10 so voi t12.26, tru kenh gg",  # tháng khác
    "cp ads t10 so voi t11.26, tru kenh fb",  # kênh khác
    "cp ads t10 so voi t11.26, chi kenh gg",  # chỉ ↔ trừ
    "dt qg t10 so voi t11.26, tru kenh gg",  # chỉ số khác
])
async def test_one_different_detail_is_another_question(other):
    service = _service(ready(), ready())
    await _sent(service, TicketCreate(question="cp ads t10 so voi t11/26, tru kenh gg"))
    again = await service.create(TicketCreate(question=other), MGR, FakeConnector())
    assert again.ticket.status == "awaiting_plan_approval" and len(service._planner.tickets) == 2


async def test_without_the_normalizer_only_the_same_letters_match(monkeypatch):
    monkeypatch.setenv("PLANNER_NORMALIZE", "0")
    service = _service(ready(), ready())
    await _sent(service, TicketCreate(question="chi phí T10/26"))
    assert (await service.create(TicketCreate(question="chi phí T10.26"), MGR, FakeConnector())).ticket.status == "awaiting_plan_approval"


async def test_another_manager_does_not_get_it():
    service = _service(ready(), ready())
    await _sent(service)
    assert (await service.create(ASK, MGR_2, FakeConnector())).ticket.status == "awaiting_plan_approval"


@pytest.mark.parametrize("question", [
    "Chi phí tháng này", "chi phi thang nay", "ROAS tuần rồi", "doanh thu 12 tuần gần nhất", "cp ads so voi thang truoc",
    "chi phí hôm qua", "doanh thu từ đầu năm", "spend last month", "cp ads thang trc", "roas tuan r",
])
async def test_dates_that_move_are_never_reused(question):
    service = _service(ready(), ready())
    await _sent(service, TicketCreate(question=question))
    assert (await service.create(TicketCreate(question=question), MGR, FakeConnector())).ticket.status == "awaiting_plan_approval"


async def test_words_that_only_look_like_moving_dates_are_reused():
    service = _service(ready())
    question = TicketCreate(question="Kết quả quảng cáo tháng 10/2026")
    await _sent(service, question)
    assert (await service.create(question, MGR, FakeConnector())).ticket.status == "published"


async def test_the_answers_are_part_of_the_question():
    service = _service(needs_clarification(), ready(), needs_clarification(), needs_clarification(), ready())
    await _sent(service, answers=["Tháng 10/2026"])
    assert len(service._planner.tickets) == 2

    same = await service.create(ASK, MGR, FakeConnector())  # chưa trả lời: chưa trúng, app hỏi lại như cũ
    assert same.ticket.status == "needs_clarification"
    same = await service.clarify(same.ticket.ticket_id, ClarificationAnswer(choice="tháng 10/2026"), MGR, FakeConnector())
    assert same.ticket.status == "published" and same.clarifications == ["Tháng 10/2026"]  # gõ tay đúng ý nút = nút
    assert len(service._planner.tickets) == 3

    other = await service.create(ASK, MGR, FakeConnector())
    other = await service.clarify(other.ticket.ticket_id, ClarificationAnswer(choice="Tháng 9/2026"), MGR, FakeConnector())
    assert other.ticket.status == "awaiting_plan_approval"


async def test_a_period_without_its_unit_is_asked_before_reuse():
    """ "10/2026" chưa rõ tháng hay tuần: hỏi đã. Bấm "Tháng 10/2026" xong = câu "tháng 10/2026" đã duyệt → trả ngay."""
    bare = TicketCreate(question="cp ads 10/2026, tru kenh gg")
    service = _service(ready(), needs_clarification())
    await _sent(service, TicketCreate(question="chi phí quảng cáo tháng 10/2026, trừ kênh Google"))
    again = await service.create(bare, MGR, FakeConnector())
    assert again.ticket.status == "needs_clarification"
    again = await service.clarify(again.ticket.ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR, FakeConnector())
    assert again.ticket.status == "published" and len(service._planner.tickets) == 2


async def test_a_bare_period_approved_under_the_old_rule_is_asked_now():
    bare = TicketCreate(question="chi phí quảng cáo 10/2026")
    service = _service(ready(), needs_clarification())
    await _sent(service, bare)
    assert (await service.create(bare, MGR, FakeConnector())).ticket.status == "needs_clarification"


async def test_rejected_tickets_do_not_count():
    service = _service(ready(), ready())
    record = await service.create(ASK, MGR, FakeConnector())
    await service.decide_plan(record.ticket.ticket_id, PlanDecision(action="reject", revision=1, feedback="Trùng"), ANA, FakeConnector())
    assert (await service.create(ASK, MGR, FakeConnector())).ticket.status == "awaiting_plan_approval"


async def test_a_deleted_ticket_does_not_count():
    service = _service(ready(), ready())
    first = await _sent(service)
    await service.delete(first.ticket.ticket_id, MGR)
    assert (await service.create(ASK, MGR, FakeConnector())).ticket.status == "awaiting_plan_approval"


async def test_failed_recheck_falls_back_to_the_normal_path():
    MONITOR.reset()
    service = _service(ready(), ready())
    await _sent(service)
    broken = FakeConnector({"marketing": ConnectorError("timeout"), "sales": sales_result()})
    again = await service.create(ASK, MGR, broken)
    assert again.ticket.status == "awaiting_plan_approval" and again.published_report is None
    assert MONITOR.snapshot()["reuse"] == {"recheck_failed": 1}


async def test_flag_off_and_no_connector_mean_no_reuse(monkeypatch):
    service = _service(ready(), ready(), ready())
    await _sent(service)
    assert (await service.create(ASK, MGR)).ticket.status == "awaiting_plan_approval"
    monkeypatch.setenv("REUSE_APPROVED", "0")
    assert (await service.create(ASK, MGR, FakeConnector())).ticket.status == "awaiting_plan_approval"


async def test_what_the_analyst_changed_is_told_to_the_manager_and_kept_on_reuse():
    narrowed = ready(revision=2)
    narrowed.plan.params.channels = ["tiktok"]
    service = _service(ready(), narrowed)
    record = await service.create(ASK, MGR, FakeConnector())
    ticket_id = record.ticket.ticket_id
    await service.decide_plan(ticket_id, PlanDecision(action="revise", revision=1, feedback="Chỉ lấy TikTok"), ANA, FakeConnector())
    await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=2), ANA, FakeConnector())
    await service.decide_report(ticket_id, ReportDecision(action="approve", revision=2), ANA)

    for one in (service.get(ticket_id, MGR), await service.create(ASK, MGR, FakeConnector())):
        context = service.view(one, MGR).report_context
        assert (context.channels, context.exclude_channels, context.changed_by_analyst) == (["tiktok"], None, ["channels"])
        assert (context.asked_channels, context.asked_exclude_channels) == (None, None)  # Manager hỏi mọi kênh


TOP_5 = {"metric": "ad_spend", "limit": 5, "direction": "desc"}
OVER_100M = {"metric": "ad_spend", "operator": "gt", "value": "100000000", "unit": "VND"}


@pytest.mark.parametrize(("op", "args", "change", "told"), [
    ("rank_metric", TOP_5, {}, []),
    ("rank_metric", TOP_5, {"limit": 3}, ["ranking"]),
    ("rank_metric", TOP_5, {"direction": "asc"}, ["ranking"]),  # hỏi tốn nhất, nhận ít nhất
    ("filter_metric", OVER_100M, {"value": "100000000.0"}, []),
    ("filter_metric", OVER_100M, {"value": "50000000"}, ["threshold"]),
    ("filter_metric", OVER_100M, {"operator": "lt"}, ["threshold"]),
])
def test_the_manager_hears_about_a_new_ranking_or_filter(op, args, change, told):
    first, now = (ready().plan.model_copy(update={"operations": [Operation(op=op, args=one)]}) for one in (args, args | change))
    assert report_context(SimpleNamespace(plan=now, plan_history=[first], rechecked_at=None)).changed_by_analyst == told


def test_the_same_channels_in_another_order_are_no_change():
    first, now = ready().plan, ready().plan
    first.params.channels, now.params.channels = ["facebook", "tiktok"], ["tiktok", "facebook"]
    assert report_context(SimpleNamespace(plan=now, plan_history=[first], rechecked_at=None)).changed_by_analyst == []


@pytest.mark.parametrize("moved", [False, True])
async def test_the_manager_hears_that_the_asked_range_was_cut_until_the_analyst_moves_the_period(moved):
    asked = AskedRange(start="2026-08-01", end="2026-12-01", grain="month", periods=17, kept=12)
    first, second = ready(), ready(revision=2)
    first.plan.asked_range = asked
    second.plan.params.channels = ["tiktok"]
    if moved:
        second.plan.params.period_start = second.plan.params.period_start.replace(day=2)
    service = _service(first, second)
    ticket_id = (await service.create(ASK, MGR, FakeConnector())).ticket.ticket_id
    await service.decide_plan(ticket_id, PlanDecision(action="revise", revision=1, feedback="Chỉ lấy TikTok"), ANA, FakeConnector())
    assert report_context(service.get(ticket_id, ANA)).asked_range == (None if moved else asked)
    assert record_from_json(record_to_json(service.get(ticket_id, ANA))).plan_history[0].asked_range == asked


def test_a_report_saved_before_totals_existed_is_reused_only_when_the_raw_numbers_match():
    """Bảng cũ chưa lưu số ROAS chung: các dòng làm tròn 2 số lẻ có thể giống mà số chung khác → so thêm số thô."""
    now = [marketing_result(MKT_ROWS)]
    moved = [marketing_result([[*MKT_ROWS[0][:5], 450.1], MKT_ROWS[1]])]  # ROAS vẫn 4,50, doanh thu đã khác
    table = build_metric_table(make_plan("reported_roas"), now)

    def same(saved, results):
        nothing = {"rows": [], "comparisons": None, "thresholds": None, "trend_table": None}
        source = SimpleNamespace(published_report=SimpleNamespace(**nothing, metric_table=saved), domain_results=now)
        fresh = build_metric_table(make_plan("reported_roas"), results)
        return same_numbers(source, SimpleNamespace(evidence=SimpleNamespace(**nothing, metric_table=fresh)), results)

    old = table.model_copy(update={"total": None})
    assert build_metric_table(make_plan("reported_roas"), moved).rows == table.rows
    assert same(table, now) and same(old, now) and not same(old, moved)


async def test_a_new_plan_drops_the_old_numbers_and_the_record_survives_the_database():
    service = _service(ready(), ready(revision=2))
    await _sent(service)
    connector = FakeConnector({"marketing": FakeConnector().results["marketing"], "sales": _new_sales()})
    again = await service.create(ASK, MGR, connector)
    assert record_from_json(record_to_json(again)) == again
    service._planner = FakePlanner(ready(revision=2))
    await service._revise(again, again.plan, "Chỉ lấy TikTok")
    assert again.previous_report is None


@pytest.mark.parametrize(("domain", "metrics", "starts"), [
    ("marketing", ["ad_spend"], "Chi phí quảng cáo = "),
    ("marketing", ["attributed_revenue"], "Doanh thu nền tảng = "),
    ("marketing", ["ad_spend", "attributed_revenue", "reported_roas"], "Reported ROAS = "),
    ("marketing", ["ad_spend", "reconciled_revenue", "reconciled_roas"], "Chi phí quảng cáo = "),
    ("sales", ["ad_spend", "reconciled_revenue", "reconciled_roas"], "Reconciled ROAS = "),
    ("sales", ["reconciled_revenue"], "Doanh thu đối soát = "),
])
def test_sources_define_the_metric_that_was_asked(domain, metrics, starts):
    assert metric_definition(domain, metrics).startswith(starts)
