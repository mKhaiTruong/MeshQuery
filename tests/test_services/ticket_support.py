"""Dữ liệu + bản giả dùng chung cho test TicketService (Planner / connector / reviser giả, user, plan mẫu)."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from src.agents.plan_builder import PlanBuildResult
from src.models.schemas import (
    ClarificationAnswer,
    DomainResult,
    Error,
    EvidenceBundle,
    EvidenceRow,
    PlanDecision,
    PlannerStatus,
    QueryPlan,
    QueryPlanStatus,
    ReportDecision,
    TicketCreate,
)
from src.services.db_connectors import QueryResult
from src.services.report_builder import RawReportBuilder
from src.services.report_generator import build_draft
from src.services.report_regeneration import ReportRegenerationResult
from src.services.ticket_service import (
    InMemoryTicketRepository,
    TicketService,
)

QUESTION = "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
SUGGESTIONS = ["Tháng 10/2026", "Tháng 9/2026"]
BINDINGS = {
    "q_mkt_1": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
    "q_sales_1": {"period_start": "2026-10-01", "period_end": "2026-11-01", "as_of_date": "2026-12-05"},
}


@dataclass(frozen=True)
class User:
    user_id: str
    role: str
    domains: frozenset[str] = frozenset()


MGR = User("mgr_01", "manager")
MGR_2 = User("mgr_02", "manager")
ANA = User("ana_all", "analyst", frozenset({"marketing", "sales"}))
ANA_MKT = User("ana_mkt", "analyst", frozenset({"marketing"}))


# ----- dữ liệu giả -----


def _query(domain, query_id, variant=False):
    query = {
        "query_id": query_id, "domain": domain, "period": "2026-10", "source": "postgres",
        "template_id": f"tpl_{domain}", "template_version": 1, "kind": "template", "sql": "SELECT 1",
        "est_cost": {"rows_scanned": 0},
    }
    if variant:
        query |= {"kind": "variant", "diff_from_template": "+ AND x >= 500000", "variant_reason": "Ngưỡng 500k"}
    return query


def _plan(status="awaiting_approval", variant=False, revision=1):
    return QueryPlan.model_validate({
        "status": status, "revision": revision, "domains": ["marketing", "sales"], "metrics": ["reconciled_roas"],
        "operations": [{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": "Reconciled ROAS theo campaign",
        "queries": [_query("marketing", "q_mkt_1"), _query("sales", "q_sales_1", variant=variant)],
    })


def ready(**kwargs):
    return PlanBuildResult(status=PlannerStatus.READY, plan=_plan(**kwargs), bindings=BINDINGS)


def needs_clarification():
    error = Error(code="needs_clarification", message="Bạn muốn xem kỳ nào?", suggestions=SUGGESTIONS)
    return PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, error=error)


def too_broad(revision=1):
    error = Error(code="too_broad", message="Quét quá nhiều", suggestions=["Thu hẹp kênh"])
    plan = _plan("too_broad", revision=revision)
    return PlanBuildResult(status=QueryPlanStatus.TOO_BROAD, plan=plan, error=error, bindings=BINDINGS)


def unsupported():
    error = Error(code="unsupported", message="Yêu cầu nằm ngoài phạm vi phân tích hiện tại.")
    return PlanBuildResult(status=PlannerStatus.UNSUPPORTED, error=error)


def mkt_result(period="2026-10"):
    rows = [{"period": period, "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}]
    return QueryResult("marketing", ["period", "campaign_id", "ad_spend", "attributed_revenue"], rows, 1, 4.2)


def sales_result():
    rows = [{"period": "2026-10", "campaign_id": "tt_3007", "reconciled_revenue": 260}]
    return QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], rows, 1, 6.8)


class FakePlanner:
    """Planner giả: trả lần lượt các `PlanBuildResult` (hoặc raise Exception) cho sẵn, ghi lại input nhận được."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.tickets = []
        self.revisions = []  # (feedback, revision plan cũ, revision yêu cầu)

    async def plan(self, ticket, *, revision=1, knowledge_scope=None):
        self.tickets.append(ticket)
        return self._next()

    async def revise(self, ticket, current_plan, feedback, *, revision):
        self.tickets.append(ticket)
        self.revisions.append((feedback, current_plan.revision, revision))
        return self._next()

    def _next(self):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeConnector:
    """Connector giả: trả QueryResult theo domain (Exception thì raise), ghi lại mọi lần gọi."""

    def __init__(self, results=None):
        self.results = results or {"marketing": mkt_result(), "sales": sales_result()}
        self.calls = []

    def run_query(self, domain, sql, params=None, max_rows=None):
        self.calls.append((domain, dict(params or {})))
        outcome = self.results[domain]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _clock():
    ticks = iter(datetime(2026, 11, 21, 8, 0, tzinfo=UTC) + timedelta(seconds=i) for i in range(100))
    return lambda: next(ticks)


class FakeReviser:
    """ReportReviser giả: trả lần lượt kết quả cho sẵn (callable thì gọi với draft hiện tại), ghi lại input."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []  # (report_id, feedback, revision, current_revision)

    async def regenerate(self, draft, feedback, *, revision, current_revision, plan=None):
        self.calls.append((draft.report_id, feedback, revision, current_revision))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome(draft, revision) if callable(outcome) else outcome


def regenerated(summary="Lời trình bày lại"):
    """Kết quả ready giả: draft mới cùng evidence, draft của B luôn mang revision mặc định 1."""

    def build(draft, revision):
        new = draft.model_copy(update={"report_id": f"rp_r{revision}", "summary_text": summary})
        return ReportRegenerationResult(status="ready", draft=new, revision=revision)

    return build


def _service(*outcomes, report_builder=None, reviser=None):
    return TicketService(
        InMemoryTicketRepository(), FakePlanner(*outcomes), report_builder=report_builder or RawReportBuilder(lambda: "rp_1"),
        report_reviser=reviser or FakeReviser(), now=_clock(),
    )


APPROVE = PlanDecision(action="approve", revision=1)
PUBLISH = ReportDecision(action="approve", revision=1)


async def _at_gate2(service):
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, FakeConnector())
    return record.ticket.ticket_id


REVISE = PlanDecision(action="revise", revision=1, feedback="Chỉ lấy kênh tiktok")


CONFIRM = ClarificationAnswer(confirm=True)


MATCH_AD_SPEND = {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}


def _proposal_service(*responses):
    from src.services.ticket_service import LlmPlanner

    return TicketService(InMemoryTicketRepository(), LlmPlanner(_scripted_llm(*responses)), now=_clock())


class CountingRepository(InMemoryTicketRepository):
    """Repository giả đếm số lần `save`: store bền (Postgres) chỉ thấy thay đổi qua `save`."""

    def __init__(self):
        super().__init__()
        self.saves = 0

    def save(self, record):
        self.saves += 1
        super().save(record)


def _scripted_llm(*responses):
    """Trả lần lượt các JSON cho sẵn (classify, verifier, ...) như LLM thật."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    queue = iter(responses)
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(queue))))


def uc03_ready():
    """Plan UC03 (có `flag_roas_gap`) để grounding policy kiểm được lời tóm tắt."""
    data = _plan().model_dump() | {
        "metrics": ["reported_roas", "reconciled_roas"],
        "operations": [{"op": "flag_roas_gap", "args": {}}],
    }
    return PlanBuildResult(status=PlannerStatus.READY, plan=QueryPlan.model_validate(data), bindings=BINDINGS)


class Uc03ReportBuilder(RawReportBuilder):
    """ReportBuilder giả dựng draft UC03 thật qua `build_draft`: tt_awareness Reported 6.5, Reconciled 2.6."""

    def build(self, plan, domain_results):
        row = EvidenceRow(
            period="2026-10", campaign_id="tt_awareness", campaign_name="Tt Awareness", channel="tiktok",
            ad_spend=100, attributed_revenue=650, reconciled_revenue=260, reported_roas=6.5, reconciled_roas=2.6,
            reported_high=True, reconciled_low=True, flagged=True, currency="VND",
        )
        marketing = DomainResult(
            query_id="q_mkt_1", domain="marketing", status="ok", elapsed_ms=5,
            columns=["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"],
            rows=[["2026-10", "tt_awareness", "Tt Awareness", "tiktok", 100, 650]],
        )
        sales = DomainResult(
            query_id="q_sales_1", domain="sales", status="ok", elapsed_ms=7,
            columns=["period", "campaign_id", "reconciled_revenue"], rows=[["2026-10", "tt_awareness", 260]],
        )
        evidence = EvidenceBundle.model_validate({
            "plan_revision": plan.revision, "domain_results": [marketing, sales], "rows": [row],
            "thresholds": {"2026-10": {"reported_roas_median": 6.5, "low_ratio": 0.7, "campaigns_with_spend": 1}},
            "checks": {"grain": "pass", "number": "skipped"},
        })
        return build_draft(plan, evidence).model_copy(update={"report_id": self._new_report_id()})


# Analyst sửa lời (bullet `*`, đảo thứ tự metric) nhưng giữ nguyên số evidence.
UC03_EDITED = "Kỳ 2026-10:\n* Tt Awareness (tt_awareness): Reconciled ROAS 2.6; Reported ROAS 6.5."
