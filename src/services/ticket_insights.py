"""Business Insights (#146) part of TicketService (split from ticket_service.py)."""


import logging
from collections.abc import Sequence

from src.models.schemas import (
    BusinessInsight,
    BusinessInsights,
    DraftReport,
    InsightEdit,
    InsightGate,
    InsightRegenerate,
    InsightRemove,
    InsightVerification,
    InsightVerify,
    PublishedInsight,
    QueryPlan,
    ReportDecision,
)
from src.services.business_insights import (
    bind_insights,
    build_payload,
    insight_content_hash,
    insight_verdict,
)
from src.services.report_regeneration import ReportRegenerationError
from src.services.ticket_adapters import (
    Viewer,
)
from src.services.ticket_errors import (
    InvalidTicketRequestError,
    TicketConflictError,
)
from src.services.ticket_records import (
    TicketRecord,
    _with,
)
from src.services.verified_claim_catalog import VerifiedClaimCatalog, build_verified_claim_catalog

logger = logging.getLogger("ai20k.tickets")


def insight_publishable(item: BusinessInsight, draft: DraftReport, insights: BusinessInsights) -> bool:
    """Điều kiện DUY NHẤT để 1 insight lên PublishedReport: DA đã verify đúng revision + nội dung + evidence hiện tại."""
    receipt = item.verification
    return (item.review_status == "verified" and receipt is not None and item.verdict != "unsupported"
            and item.insight_id is not None and item.report_revision == draft.revision
            and item.content_hash == insight_content_hash(item) and receipt.content_hash == item.content_hash
            and receipt.report_revision == draft.revision and receipt.evidence_id == insights.evidence_id)


def insight_gate(draft: DraftReport | None) -> InsightGate | None:
    """Đếm insight cho Gate 2; `None` khi draft không có insight (cờ tắt / LLM lỗi) → không chặn gì."""
    if draft is None or draft.business_insights is None:
        return None
    insights = draft.business_insights
    publishable = sum(insight_publishable(item, draft, insights) for item in insights.insights)
    total = len(insights.insights)
    return InsightGate(total=total, publishable=publishable, blocking=total - publishable)


class TicketInsightsMixin:
    """Insight generation and review for TicketService; uses its repository, clock and generator."""

    async def _with_business_insights(self, record: TicketRecord, draft: DraftReport) -> DraftReport:
        """Gắn insight vào draft sau Gate 1; mọi lỗi → draft giữ nguyên (insight là phần tùy chọn)."""
        try:
            plan = record.plan
            insights = await self._business_insights.generate(record.ticket.question, plan, draft.evidence)
            if insights is None:
                return draft
            catalog = build_verified_claim_catalog(plan, draft.evidence)
            bound = bind_insights(insights, report_id=draft.report_id, revision=draft.revision, catalog=catalog)
            return draft.model_copy(update={"business_insights": bound})
        except Exception as exc:  # noqa: BLE001 - không để insight chặn Gate 2
            logger.warning("business insights skipped ticket=%s (%s)", record.ticket.ticket_id, type(exc).__name__)
            return draft

    @staticmethod
    def _insight_catalog(draft: DraftReport, plan: QueryPlan) -> VerifiedClaimCatalog:
        try:
            catalog = build_verified_claim_catalog(plan, draft.evidence)
        except Exception:  # noqa: BLE001 - evidence cũ / lỗi catalog → báo DA, không 500
            raise InvalidTicketRequestError("Bằng chứng Business Insights không còn hợp lệ.") from None
        if draft.business_insights is not None and draft.business_insights.evidence_id != catalog.evidence_id:
            raise InvalidTicketRequestError("Evidence ID của Business Insights không khớp bản nháp.")
        return catalog

    def _rebind(self, insights: BusinessInsights, draft: DraftReport, plan: QueryPlan) -> BusinessInsights | None:
        try:
            catalog = build_verified_claim_catalog(plan, draft.evidence)
        except Exception:  # noqa: BLE001
            return None
        return bind_insights(insights, report_id=draft.report_id, revision=draft.revision, catalog=catalog)

    @staticmethod
    def _check_refs(refs: Sequence[str], catalog: VerifiedClaimCatalog) -> None:
        if not set(refs) <= {claim.claim_id for claim in catalog.claims}:
            raise InvalidTicketRequestError("Claim refs của Business Insight không khớp bằng chứng.")

    def insight_evidence(self, ticket_id: str, viewer: Viewer) -> dict:
        """`GET /tickets/{id}/report/insights/evidence`: claim đã kiểm chứng để DA đối chiếu từng insight."""
        record = self.get(ticket_id, viewer)
        plan = self._authorized_plan(record, viewer)
        draft = record.draft_report
        if record.ticket.status != "awaiting_report_review" or draft is None or draft.business_insights is None:
            raise TicketConflictError("Ticket chưa có Business Insights chờ duyệt.")
        catalog = self._insight_catalog(draft, plan)
        payload = build_payload(record.ticket.question, plan, catalog)
        return {
            "report_revision": draft.revision, "evidence_id": catalog.evidence_id,
            "verified_claims": payload["verified_claims"],
        }

    @staticmethod
    def _publish_insights(draft: DraftReport) -> tuple[PublishedInsight, ...] | None:
        """Insight đủ `insight_publishable`; approve đã chặn (422) nếu còn insight khác, nên đây là tất cả."""
        insights = draft.business_insights
        if insights is None:
            return None
        published = [
            PublishedInsight(**item.model_dump(include={"insight_id", "text", "next_analysis", "claim_refs", "operands"}))
            for item in insights.insights if insight_publishable(item, draft, insights)
        ]
        return tuple(published) or None

    @staticmethod
    def _check_insight_gate(draft: DraftReport) -> None:
        """Gate 2 approve: còn insight chưa verify / unsupported / lệch revision → 422, không bỏ im lặng."""
        gate = insight_gate(draft)
        if gate is not None and gate.blocking:
            raise InvalidTicketRequestError(
                f"Còn {gate.blocking}/{gate.total} Business Insight chưa xác minh: hãy verify hoặc bỏ (remove) "
                "trước khi publish."
            )

    async def _review_insights(
        self, record: TicketRecord, plan: QueryPlan, draft: DraftReport, decision: ReportDecision, viewer: Viewer,
    ) -> None:
        """Gate 2 `insight_review`: verify giữ revision; edit / remove / regenerate tạo draft `revision + 1`."""
        action = decision.insight_review
        insights = draft.business_insights
        if insights is None:
            raise InvalidTicketRequestError("Bản nháp không có Business Insights.")
        catalog = self._insight_catalog(draft, plan)
        items = list(insights.insights)
        target_id = getattr(action, "insight_id", None)
        target = next((item for item in items if item.insight_id == target_id), None)
        if target_id is not None and target is None:
            raise InvalidTicketRequestError("Business Insight không thuộc bản nháp này.")

        if isinstance(action, InsightVerify):
            if target.report_revision != draft.revision or target.content_hash != insight_content_hash(target):
                raise InvalidTicketRequestError("Business Insight không khớp snapshot của bản nháp.")
            if target.content_hash != action.content_hash or (
                    sorted(action.evidence_refs) != sorted(target.claim_refs)):
                raise InvalidTicketRequestError("Xác minh phải dùng đúng content_hash và claim refs của insight.")
            self._check_refs(target.claim_refs, catalog)
            if target.verdict == "unsupported" or insight_verdict(target, catalog) == "unsupported":
                raise InvalidTicketRequestError("Không thể xác minh insight mâu thuẫn với số liệu; hãy sửa hoặc bỏ.")
            items[items.index(target)] = target.model_copy(update={
                "review_status": "verified",
                "verification": InsightVerification(
                    verified_by=viewer.user_id, verified_at=self._now(),
                    reason=action.reason.strip() if action.reason is not None else None,
                    evidence_id=catalog.evidence_id, evidence_refs=action.evidence_refs,
                    report_revision=draft.revision, content_hash=action.content_hash,
                ),
            })
            record.draft_report = draft.model_copy(update={
                "business_insights": insights.model_copy(update={"insights": tuple(items)}),
            })
        else:
            if isinstance(action, InsightRemove):
                items = [] if target is None else [item for item in items if item is not target]
            elif isinstance(action, InsightEdit):
                self._check_refs(action.claim_refs, catalog)
                content = BusinessInsight(
                    text=action.text, next_analysis=action.next_analysis, claim_refs=action.claim_refs,
                    insight_id=target.insight_id,
                )
                verdict = (target.verdict if insight_content_hash(content) == target.content_hash
                           else insight_verdict(content, catalog))
                items[items.index(target)] = content.model_copy(update={"verdict": verdict})
            elif isinstance(action, InsightRegenerate):
                if self._business_insights is None:
                    raise InvalidTicketRequestError("Business Insights đang tắt, không tạo lại được.")
                regenerated = await self._business_insights.generate(
                    record.ticket.question, plan, draft.evidence,
                    feedback=decision.feedback or "", current_insights=tuple(items),
                )
                if regenerated is None:
                    raise ReportRegenerationError("business_insights_regeneration_unavailable")
                if regenerated.evidence_id != catalog.evidence_id:
                    raise InvalidTicketRequestError("Evidence ID của insight tạo lại không khớp bản nháp.")
                items = list(regenerated.insights)
            next_draft = draft.model_copy(update={"revision": draft.revision + 1})
            updated = bind_insights(
                BusinessInsights(evidence_id=catalog.evidence_id, insights=tuple(items)),
                report_id=next_draft.report_id, revision=next_draft.revision, catalog=catalog,
            )
            record.draft_report = next_draft.model_copy(update={"business_insights": updated})
        record.ticket = _with(record.ticket, updated_at=self._now())
        logger.info(
            "insight review id=%s action=%s revision=%s->%s", record.ticket.ticket_id, action.action,
            draft.revision, record.draft_report.revision,
        )

