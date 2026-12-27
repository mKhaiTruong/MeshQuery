"""Test TicketService Gate 2: publish, lời tóm tắt (UC03 / query / rank / filter / trend), edited_summary."""

import json
from unittest.mock import Mock

import pytest

from src.agents.plan_builder import PlanBuildResult
from src.models.schemas import (
    DraftReport,
    PlannerStatus,
    QueryPlan,
    ReportDecision,
    TicketCreate,
)
from src.services import ticket_adapters
from src.services.db_connectors import QueryResult
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.ticket_service import (
    InMemoryTicketRepository,
    InvalidTicketRequestError,
    TicketService,
)
from tests.test_services.ticket_support import (
    ANA,
    APPROVE,
    BINDINGS,
    MGR,
    PUBLISH,
    QUESTION,
    UC03_EDITED,
    FakeConnector,
    FakeReviser,
    Uc03ReportBuilder,
    _at_gate2,
    _clock,
    _plan,
    _query,
    _service,
    ready,
    uc03_ready,
)

# ----- Gate 2 -----


async def test_gate2_reject_stores_feedback():
    """Kiểm tra Gate 2 reject lưu feedback cho Manager xem."""
    service = _service(ready())
    rejected = await _at_gate2(service)

    record = await service.decide_report(rejected, ReportDecision(action="reject", revision=1, feedback="Thiếu kênh"), ANA)
    assert (record.ticket.status, record.ticket.feedback) == ("rejected", "Thiếu kênh")


async def test_gate2_edited_summary_with_grounded_numbers_publishes():
    """Kiểm tra Analyst sửa lời nhưng giữ đúng số evidence → publish đúng lời đã sửa."""
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)

    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == UC03_EDITED


async def test_gate2_edited_summary_with_wrong_number_is_422_and_ticket_unchanged():
    """Kiểm tra sửa Reconciled ROAS tt_awareness 2.6 → 5.0 bị chặn (422), ticket/draft/revision giữ nguyên."""
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)
    before = service.get(ticket_id, ANA)
    draft_before = before.draft_report.model_copy(deep=True)

    wrong = UC03_EDITED.replace("Reconciled ROAS 2.6", "Reconciled ROAS 5.0")
    with pytest.raises(InvalidTicketRequestError) as exc:
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)

    assert str(exc.value)  # mang grounding.detail cho UI
    after = service.get(ticket_id, ANA)
    assert after.ticket.status == "awaiting_report_review"
    assert after.published_report is None
    assert after.draft_report == draft_before
    assert after.draft_report.revision == draft_before.revision
    # vẫn approve lại được bằng lời đúng số
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"


class NoSummaryBuilder(Uc03ReportBuilder):
    """ReportBuilder cắm thay (như aggregator của B) trả draft không có lời: Number check fail."""

    def build(self, plan, domain_results):
        draft = super().build(plan, domain_results)
        evidence = {**draft.evidence.model_dump(), "checks": {"grain": "pass", "number": "fail"}}
        return DraftReport.model_validate({"report_id": draft.report_id, "summary_text": None, "evidence": evidence})


async def test_gate2_requires_edited_summary_when_draft_has_none():
    """Kiểm tra ReportBuilder khác cắm qua Protocol; draft summary null → approve thiếu edited_summary → 422."""
    service = _service(uc03_ready(), report_builder=NoSummaryBuilder(lambda: "rp_b"))
    ticket_id = await _at_gate2(service)

    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, PUBLISH, ANA)
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert (record.published_report.report_id, record.published_report.summary_text) == ("rp_b", UC03_EDITED)


def metric_ready():
    """Plan query_metric ad_spend/total chỉ Marketing; draft render tất định từ evidence."""
    data = _plan().model_dump() | {
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": "query_metric", "args": {"metric": "ad_spend", "scope": "total"}},
        ],
        "queries": [_query("marketing", "q_mkt_1")],
    }
    plan = QueryPlan.model_validate(data)
    return PlanBuildResult(status=PlannerStatus.READY, plan=plan, bindings={"q_mkt_1": BINDINGS["q_mkt_1"]})


METRIC_SUMMARY = "Chi phí quảng cáo kỳ 2026-10 trên tập chiến dịch Marketing theo kế hoạch. Giá trị tổng hợp là 100 VND."


def _metric_service():
    return _service(metric_ready(), report_builder=ReportBuilderAdapter(Mock()))


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (
            [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}] * 2,
            "campaign bị lặp trong cùng kỳ",
        ),
        (
            [{"period": "2026-09", "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}],
            "không thuộc kỳ của kế hoạch",
        ),
        (
            [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": -5, "attributed_revenue": 650}],
            "chi phí quảng cáo âm",
        ),
    ],
    ids=["duplicate_row", "period_mismatch", "negative_spend"],
)
async def test_query_metric_data_error_names_the_real_cause(rows, expected):
    """Kiểm tra lỗi dữ liệu INT-02 (1 domain): vẫn failed + grain_error, nhưng lời nhắn nêu đúng lý do."""
    service = _metric_service()
    columns = ["period", "campaign_id", "ad_spend", "attributed_revenue"]
    connector = FakeConnector({"marketing": QueryResult("marketing", columns, rows, len(rows), 4.2)})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)

    assert (record.ticket.status, record.error.code, record.draft_report) == ("failed", "grain_error", None)
    assert expected in record.error.message
    assert "2 domain" not in record.error.message


async def test_gate2_query_metric_large_vnd_total_uses_grouped_format():
    """Kiểm tra tổng 400 triệu: draft ghi "400.000.000 VND", Number check pass; Gate 2 nhận đúng bản đó, chặn format cũ."""
    service = _metric_service()
    rows = [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": "400000000.00", "attributed_revenue": 650}]
    columns = ["period", "campaign_id", "ad_spend", "attributed_revenue"]
    connector = FakeConnector({"marketing": QueryResult("marketing", columns, rows, 1, 4.2)})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    await service.decide_plan(ticket_id, APPROVE, ANA, connector)

    draft = service.get(ticket_id, ANA).draft_report
    assert draft.summary_text.endswith("Giá trị tổng hợp là 400.000.000 VND.")
    assert draft.evidence.checks.number == "pass"

    old_format = draft.summary_text.replace("400.000.000", "400000000.00")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=old_format), ANA)
    record = await service.decide_report(
        ticket_id, ReportDecision(action="approve", revision=1, edited_summary=draft.summary_text), ANA
    )
    assert record.ticket.status == "published"


async def test_gate2_query_metric_edited_summary_matching_render_publishes():
    """Kiểm tra query_metric: edited_summary đúng lời render (kể cả thừa khoảng trắng) → publish."""
    service = _metric_service()
    ticket_id = await _at_gate2(service)
    assert service.get(ticket_id, ANA).draft_report.summary_text == METRIC_SUMMARY

    edited = f"  {METRIC_SUMMARY}\n"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    # Bảng copy nguyên từ evidence của draft sang report đã publish.
    table = record.published_report.metric_table
    assert table is not None and table == record.draft_report.evidence.metric_table
    assert [(row.campaign_id, row.value) for row in table.rows] == [("tt_3007", 100)]


async def test_gate2_query_metric_edited_summary_wrong_number_is_422_and_ticket_unchanged():
    """Kiểm tra query_metric: sửa tổng 100 → 150 VND bị chặn (422), ticket/draft giữ nguyên."""
    service = _metric_service()
    ticket_id = await _at_gate2(service)
    draft_before = service.get(ticket_id, ANA).draft_report.model_copy(deep=True)

    wrong = METRIC_SUMMARY.replace("100 VND", "150 VND")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)

    after = service.get(ticket_id, ANA)
    assert after.ticket.status == "awaiting_report_review"
    assert after.published_report is None
    assert after.draft_report == draft_before


async def test_gate2_uc03_edited_summary_keeps_final_grounding(monkeypatch):
    """Kiểm tra plan UC03 vẫn đi validate_final_report_grounding, không chạm nhánh metric."""
    metric_check = Mock(side_effect=AssertionError("metric grounding"))
    monkeypatch.setattr(ticket_adapters, "validate_metric_summary", metric_check)
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)

    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"
    metric_check.assert_not_called()


def _classifier_llm(analysis: dict, *, metric_quote: str | None = None):
    """Trả fixture classifier và, khi có, fixture xác minh metric."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    if metric_quote is None:
        return RunnableLambda(lambda _: AIMessage(content=json.dumps(analysis)))
    mock_responses = iter([analysis, {"verdict": "match", "metric": analysis["metrics"][0], "quote": metric_quote}])
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(mock_responses))))


@pytest.mark.parametrize(
    ("question", "analysis", "summary"),
    [
        (
            "Chi phí quảng cáo tháng 10/2026",
            {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            "Chi phí quảng cáo kỳ 2026-10 trên tập chiến dịch Marketing theo kế hoạch. Giá trị tổng hợp là 100 VND.",
        ),
        (
            "Reconciled ROAS tháng 10/2026",
            {"status": "ready", "intent": "query_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            # 260 / 100 = 2.60 (tt_3007 có ở cả Marketing và Sales).
            "Reconciled ROAS kỳ 2026-10 trên tập chiến dịch Marketing đối soát với Sales. Giá trị tổng hợp là 2.60 lần.",
        ),
    ],
    ids=["ad_spend_marketing", "reconciled_roas_two_domains"],
)
async def test_query_metric_runtime_end_to_end_with_real_registry(question, analysis, summary):
    """Kiểm tra query_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định → Gate 2 → published."""
    from src.services.metric_evidence import build_metric_evidence
    from src.services.metric_report import render_metric_summary
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis, metric_quote=question)),
        report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "query_metric"
    assert plan.operations[-1].args == {"metric": analysis["metrics"][0], "scope": "total"}
    assert {query.domain for query in plan.queries} == set(analysis["domains"])
    assert {query.period for query in plan.queries} == {"2026-10"}

    record = await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    assert draft.summary_text == render_metric_summary(build_metric_evidence(plan, draft.evidence.domain_results))
    assert draft.summary_text == summary
    assert draft.evidence.checks.number == "pass"

    record = await service.decide_report(ticket_id, PUBLISH, ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == summary
    assert record.published_report.report_id == draft.report_id
    assert [source.domain for source in record.published_report.sources] == analysis["domains"]


def _rank_connector():
    """3 campaign Marketing + Sales cho xếp hạng: spend 300 / 100 / 200, Sales thiếu gg_1 (left join → 0)."""
    mkt_columns = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
    mkt = [
        {"period": "2026-10", "campaign_id": "fb_1", "campaign_name": "FB A", "channel": "facebook",
         "ad_spend": 300, "attributed_revenue": 900},
        {"period": "2026-10", "campaign_id": "gg_1", "campaign_name": "GG B", "channel": "google",
         "ad_spend": 100, "attributed_revenue": 300},
        {"period": "2026-10", "campaign_id": "tt_1", "campaign_name": "TT C", "channel": "tiktok",
         "ad_spend": 200, "attributed_revenue": 100},
    ]
    sales = [
        {"period": "2026-10", "campaign_id": "fb_1", "reconciled_revenue": 600},
        {"period": "2026-10", "campaign_id": "tt_1", "reconciled_revenue": 50},
    ]
    return FakeConnector({
        "marketing": QueryResult("marketing", mkt_columns, mkt, 3, 1.0),
        "sales": QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], sales, 2, 1.0),
    })


@pytest.mark.parametrize(
    ("question", "analysis", "args", "summary"),
    [
        (
            "Top 2 chiến dịch theo chi phí quảng cáo tháng 10/2026",
            {"status": "ready", "intent": "rank_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            {"metric": "ad_spend", "limit": 2, "direction": "desc"},
            "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch cao nhất:\n1. FB A: 300 VND\n2. TT C: 200 VND",
        ),
        (
            "Bottom 2 chiến dịch theo Reconciled ROAS tháng 10/2026",
            {"status": "ready", "intent": "rank_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            {"metric": "reconciled_roas", "limit": 2, "direction": "asc"},
            # gg_1 không có Sales → 0 / 100 = 0.00; tt_1 = 50 / 200 = 0.25; fb_1 = 600 / 300 = 2.00 bị cắt.
            "Reconciled ROAS kỳ 2026-10, 2 chiến dịch thấp nhất:\n1. GG B: 0.00 lần\n2. TT C: 0.25 lần",
        ),
    ],
    ids=["ad_spend_top2", "reconciled_roas_bottom2"],
)
async def test_rank_metric_runtime_end_to_end_with_real_registry(question, analysis, args, summary):
    """Kiểm tra rank_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định
    → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm bảng đã xếp hạng."""
    from src.services.metric_evidence import build_rank_table
    from src.services.rank_report import render_rank_summary
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "rank_metric"
    assert plan.operations[-1].args == args
    assert {query.domain for query in plan.queries} == set(analysis["domains"])

    # Gate 1
    record = await service.decide_plan(ticket_id, APPROVE, ANA, _rank_connector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    table = build_rank_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_rank_summary(table, limit=args["limit"], direction=args["direction"])
    assert draft.summary_text == summary
    assert draft.evidence.metric_table == table
    assert draft.evidence.checks.number == "pass"

    # Gate 2: sửa số → 422, ticket giữ nguyên
    wrong = summary.replace("200 VND", "250 VND").replace("0.25 lần", "0.30 lần")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render (thừa khoảng trắng) → publish, bảng copy sang report
    edited = f"{summary}\n"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    assert record.published_report.metric_table == table
    assert [row.campaign_id for row in record.published_report.metric_table.rows] == [
        {"FB A": "fb_1", "GG B": "gg_1", "TT C": "tt_1"}[line[3:].split(":")[0]] for line in summary.split("\n")[1:]
    ]


@pytest.mark.parametrize(
    ("question", "analysis", "args", "summary"),
    [
        (
            "Chiến dịch nào có chi phí quảng cáo từ 150 VND trong tháng 10/2026?",
            {"status": "ready", "intent": "filter_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            {"metric": "ad_spend", "operator": "gte", "value": "150", "unit": "VND"},
            "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch có giá trị từ 150 VND trở lên:\n"
            "- FB A: 300 VND\n- TT C: 200 VND",
        ),
        (
            "Chiến dịch nào có Reconciled ROAS < 2,5 lần tháng 10/2026?",
            {"status": "ready", "intent": "filter_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            {"metric": "reconciled_roas", "operator": "lt", "value": "2.5", "unit": "ratio"},
            # fb_1 = 600 / 300 = 2.00; tt_1 = 50 / 200 = 0.25; gg_1 không có Sales → 0.00. Sắp giảm dần.
            "Reconciled ROAS kỳ 2026-10, 3 chiến dịch có giá trị nhỏ hơn 2.5 lần:\n"
            "- FB A: 2.00 lần\n- TT C: 0.25 lần\n- GG B: 0.00 lần",
        ),
    ],
    ids=["ad_spend_gte_150", "reconciled_roas_lt_2_5"],
)
async def test_filter_metric_runtime_end_to_end_with_real_registry(question, analysis, args, summary):
    """Kiểm tra filter_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định
    → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm bảng đã lọc."""
    from src.services.filter_report import render_filter_summary
    from src.services.metric_evidence import build_filter_table, filter_threshold
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "filter_metric"
    assert plan.operations[-1].args == args

    # Gate 1
    record = await service.decide_plan(ticket_id, APPROVE, ANA, _rank_connector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    operator, threshold = filter_threshold(plan)
    table = build_filter_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_filter_summary(table, operator=operator, threshold=threshold)
    assert draft.summary_text == summary
    assert draft.evidence.metric_table == table
    assert draft.evidence.checks.number == "pass"

    # Gate 2: sửa số → 422, ticket giữ nguyên
    wrong = summary.replace("200 VND", "250 VND").replace("0.25 lần", "0.30 lần")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render (thừa khoảng trắng) → publish, bảng copy sang report
    edited = f"  {summary}"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    assert record.published_report.metric_table == table


class PeriodConnector:
    """Connector giả trả dữ liệu theo (domain, tháng của period_start): mỗi kỳ trend 1 kết quả riêng."""

    MKT_COLUMNS = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
    SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]

    def __init__(self, marketing, sales):
        # marketing: {period: [(campaign_id, name, spend)]}; sales: {period: [(campaign_id, revenue)]}
        self.marketing, self.sales = marketing, sales
        self.calls = []

    def run_query(self, domain, sql, params=None, max_rows=None):
        period = str((params or {})["period_start"])[:7]
        self.calls.append((domain, period))
        if domain == "marketing":
            rows = [
                {"period": period, "campaign_id": campaign_id, "campaign_name": name, "channel": "facebook",
                 "ad_spend": spend, "attributed_revenue": 0}
                for campaign_id, name, spend in self.marketing.get(period, [])
            ]
            return QueryResult("marketing", self.MKT_COLUMNS, rows, len(rows), 1.0)
        rows = [
            {"period": period, "campaign_id": campaign_id, "reconciled_revenue": revenue}
            for campaign_id, revenue in self.sales.get(period, [])
        ]
        return QueryResult("sales", self.SALES_COLUMNS, rows, len(rows), 1.0)


TREND_CONNECTOR_DATA = (
    # fb_1 chạy 08, 09; gg_1 chạy 09, 10. Sales thiếu gg_1 tháng 9 → doanh thu đối soát 0.
    {"2026-08": [("fb_1", "FB A", 100)], "2026-09": [("fb_1", "FB A", 120), ("gg_1", "GG B", 80)],
     "2026-10": [("gg_1", "GG B", 90)]},
    {"2026-08": [("fb_1", 250)], "2026-09": [("fb_1", 240)], "2026-10": [("gg_1", 45)]},
)


@pytest.mark.parametrize(
    ("question", "analysis", "summary"),
    [
        (
            "Cho tôi chuỗi chi phí quảng cáo từ tháng 8 đến tháng 10/2026.",
            {"status": "ready", "intent": "trend_analysis", "metrics": ["ad_spend"], "domains": ["marketing"]},
            "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\n"
            "- Tổng: 100 → 200 → 90 VND\n"
            "- Cộng 3 tháng: 390 VND\n"
            "- FB A: 100 → 120 VND → không chạy\n"
            "- GG B: không chạy → 80 → 90 VND",
        ),
        (
            "Cho tôi chuỗi Reconciled ROAS từ tháng 8 đến tháng 10/2026.",
            {"status": "ready", "intent": "trend_analysis", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            # 09: fb_1 240 / 120 = 2.00, gg_1 không có Sales → 0.00, tổng 240 / 200 = 1.20; 10: gg_1 45 / 90 = 0.50.
            "Reconciled ROAS các kỳ 2026-08 → 2026-09 → 2026-10:\n"
            "- Tổng: 2.50 → 1.20 → 0.50 lần\n"
            "- FB A: 2.50 → 2.00 lần → không chi tiền\n"
            "- GG B: không chi tiền → 0.00 → 0.50 lần",
        ),
    ],
    ids=["ad_spend_3_months", "reconciled_roas_3_months"],
)
async def test_trend_analysis_runtime_end_to_end_with_real_registry(question, analysis, summary):
    """Kiểm tra trend_analysis bật runtime: Planner + registry thật → plan 1 query / domain / kỳ → Gate 1 chạy
    từng kỳ → draft render tất định → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm trend_table."""
    from src.services.metric_evidence import build_trend_table
    from src.services.ticket_service import LlmPlanner
    from src.services.trend_report import render_trend_summary

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    periods = ["2026-08", "2026-09", "2026-10"]
    assert plan.operations[-1].op == "trend_analysis"
    assert plan.operations[-1].args == {"metric": analysis["metrics"][0], "periods": periods}
    assert sorted((query.domain, query.period) for query in plan.queries) == sorted(
        (domain, period) for domain in analysis["domains"] for period in periods
    )

    # Gate 1: mỗi domain × kỳ chạy 1 query riêng
    connector = PeriodConnector(*TREND_CONNECTOR_DATA)
    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "awaiting_report_review"
    assert len(connector.calls) == len(plan.queries)
    draft = record.draft_report
    table = build_trend_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_trend_summary(table, add_up=True, left_out=None)
    assert draft.summary_text == summary
    assert draft.evidence.trend_table == table
    assert draft.evidence.metric_table is None
    assert draft.evidence.checks.number == "pass"

    # Gate 2: điền số vào chỗ "không chạy" / "không chi tiền" → 422, ticket giữ nguyên
    wrong = summary.replace("VND → không chạy", "→ 0 VND").replace("lần → không chi tiền", "→ 0.00 lần")
    assert wrong != summary
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render → publish, trend_table copy sang report
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=summary), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == summary
    assert record.published_report.trend_table == table
    assert record.published_report.metric_table is None
