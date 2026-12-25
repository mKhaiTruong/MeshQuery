"""Câu đã được duyệt rồi thì hỏi lại không bắt Analyst làm lại (Khuê 2026-12-24), cờ `reuse_approved`.

Khoá so = câu hỏi + mọi câu Manager đã trả lời, đúng thứ tự (+ grain, period_hint), so trên bản đã chuẩn hoá mà Planner
đọc: "t11/26" = "T11.2026" = "tháng 11/2026" (Khuê 2026-12-25). Trúng → chạy lại SQL đã duyệt:

    số y hệt   → `published` ngay với báo cáo cũ (giữ người duyệt, giờ duyệt) + `rechecked_at`; 0 lời gọi LLM
    số khác    → thẳng Gate 2, `previous_report` = báo cáo cũ để Analyst so; Manager chưa thấy số mới
    chạy lỗi   → coi như không trúng, đi đường thường (Planner → Gate 1)

Mọi SQL và mọi con số Manager thấy vẫn đều từng được người duyệt. Chỉ lấy ticket đã gửi của chính Manager đó.
"""

import asyncio
import logging
import re
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from src.agents.bare_periods import bare_period_chips
from src.agents.planner_patterns import _expand_short_years, _strip_accents
from src.agents.query_registry import as_of_date
from src.agents.question_aliases import normalize_question
from src.agents.template_selector import BindValue
from src.flags import flag
from src.models.report_context import AnalystChange, ReportContext
from src.models.schemas import DomainResult, DraftReport, PublishedReport, QueryPlan, Ticket
from src.services.executor import Connector, execute_plan
from src.services.metric_evidence import same_metric_table
from src.services.pipeline_monitor import MONITOR
from src.services.report_generator import InvalidEvidenceError
from src.services.ticket_records import TicketRecord, _with

logger = logging.getLogger("ai20k.tickets")

# Mốc thời gian trôi theo ngày hỏi ("tháng này", "tuần rồi"): cùng chữ nhưng hôm khác là câu khác → không dùng lại.
# Chạy trên bản bỏ dấu; bắt dư thì chỉ mất nhanh (đi đường thường), bắt sót mới sai.
_MOVING_TIME = re.compile(
    r"\b(?:nay|truoc|roi|vua|gan nhat|gan day|moi nhat|moi day|hien tai|(?:hom|tuan|thang|quy|nam) qua|(?:den|toi|bay) gio|tu dau|"
    r"trc|r|hnay|hqua|bgio|bh|"  # gõ tắt: "tháng trc", "tuần r"
    r"last|this|current|recent|latest|now|today|yesterday|[ymq]td)\b"
)
_NUMBERS = ("rows", "comparisons", "thresholds", "trend_table")


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _meaning(question: str, answers: Sequence[str]) -> tuple[str, ...]:
    """Từng dòng như Planner đọc (cùng luật, cùng cờ `normalize`): ra cùng chữ ở đây thì Planner nhận cùng 1 đầu vào.

    Ghép rồi mới chuẩn hoá, vì "chi phí 10/2026" + "Tháng 10/2026" = "chi phí tháng 10/2026" (bare_periods.py).
    """
    said = "\n".join([question, *answers])
    return tuple(map(_text, _expand_short_years(normalize_question(said) if flag("normalize") else said).split("\n")))


def _key(ticket: Ticket, answers: Sequence[str]) -> tuple[object, ...]:
    return ticket.grain, ticket.period_hint, *_meaning(ticket.question, answers)


def find_approved(records: Iterable[TicketRecord], ticket: Ticket, answers: Sequence[str]) -> TicketRecord | None:
    """Ticket đã gửi gần nhất của cùng Manager, cùng câu hỏi và câu trả lời (khác cách gõ vẫn tính là cùng)."""
    said = "\n".join([ticket.question, *answers])
    # "10/2026" chưa rõ tháng hay tuần: hỏi đã, kể cả khi từng duyệt đúng chữ này lúc app còn tự hiểu là tháng.
    if _MOVING_TIME.search(_strip_accents(_text(said))) or bare_period_chips(said):
        return None
    key = _key(ticket, answers)
    for record in records:  # mới nhất đứng trước
        if (
            record.ticket.status == "published" and record.plan is not None and record.published_report is not None
            and record.ticket.created_by == ticket.created_by and _key(record.ticket, record.clarifications) == key
        ):
            return record
    return None


def _today(bindings: dict[str, dict[str, BindValue]]) -> dict[str, dict[str, BindValue]]:
    """Giá trị bind cũ, riêng `as_of_date` lấy ngày hiện tại của dữ liệu.

    Giữ ngày cũ thì khoản hoàn tiền phát sinh sau đó bị bỏ qua và lần chạy lại luôn "ra đúng số cũ".
    """
    now = as_of_date()
    return {
        query: {name: now if name == "as_of_date" else value for name, value in values.items()}
        for query, values in bindings.items()
    }


def _raw(results: Sequence[DomainResult]) -> list[Any]:
    return [(r.query_id, r.columns, sorted(map(repr, r.rows))) for r in results]


def same_numbers(source: TicketRecord, draft: DraftReport, results: Sequence[DomainResult]) -> bool:
    """Báo cáo mới có đúng mọi con số của báo cáo đã duyệt không. Báo cáo không có bảng số nào → so bảng thô."""
    old = {name: getattr(source.published_report, name) or None for name in _NUMBERS}
    new = {name: getattr(draft.evidence, name) or None for name in _NUMBERS}
    table, fresh = source.published_report.metric_table, draft.evidence.metric_table
    if old != new or not same_metric_table(table, fresh):
        return False
    # Không có bảng nào, hoặc bảng cũ chưa lưu số tổng (chỉ nằm trong lời) → phải y hệt cả số thô.
    if not (table or any(old.values())) or (table and table.total is None and fresh.total is not None):
        return bool(source.domain_results) and _raw(source.domain_results) == _raw(results)
    return True


def _changes(first: QueryPlan, now: QueryPlan) -> list[AnalystChange]:
    a, b = first.params, now.params
    parts: dict[AnalystChange, bool] = {
        "channels": (a.channels, a.exclude_channels) != (b.channels, b.exclude_channels),
        "period": (a.period_start, a.period_end, a.compare_start, a.compare_end)
        != (b.period_start, b.period_end, b.compare_start, b.compare_end),
        "metric": first.metrics != now.metrics,
        "grain": a.grain != b.grain,
        "threshold": a.low_ratio != b.low_ratio,
    }
    return [name for name, changed in parts.items() if changed]


def report_context(record: TicketRecord) -> ReportContext | None:
    """Phạm vi của báo cáo đang có (nháp hoặc đã gửi) + phần Analyst đã đổi; `None` khi chưa có plan."""
    if record.plan is None:
        return None
    asked = (record.plan_history[0] if record.plan_history else record.plan).params
    return ReportContext(
        asked_channels=asked.channels or None,
        asked_exclude_channels=asked.exclude_channels or None,
        channels=record.plan.params.channels or None,
        exclude_channels=record.plan.params.exclude_channels or None,
        changed_by_analyst=_changes(record.plan_history[0], record.plan) if record.plan_history else [],
        rechecked_at=record.rechecked_at,
    )


class TicketReuseMixin:
    """Phần dùng lại của `TicketService` (cần `store`, `_now`, `_report_builder`, `_finish_draft`)."""

    async def _reuse_approved(
        self, record: TicketRecord, connector: Connector | None, answers: Sequence[str] = ()
    ) -> bool:
        """Đưa `record` thẳng tới `published` / Gate 2 nếu câu này đã được duyệt.

        Args:
            record: Ticket đang hỏi; chỉ bị sửa khi trả `True` (nơi gọi tự `save`).
            connector: `None` (eval, test không có DB) = không dùng lại.
            answers: Câu trả lời đang gửi, chưa nằm trong `record.clarifications`.
        """
        if connector is None or not flag("reuse_approved"):
            return False
        said = [*record.clarifications, *answers]
        source = await asyncio.to_thread(lambda: find_approved(self.store.list_newest_first(), record.ticket, said))
        if source is None:
            return False
        bindings = _today(source.bindings)
        results = await asyncio.to_thread(execute_plan, source.plan, bindings, connector)
        draft = self._rebuild(source.plan, results)
        if draft is None:
            MONITOR.record("reuse", "recheck_failed")
            logger.warning("ticket reuse failed id=%s source=%s", record.ticket.ticket_id, source.ticket.ticket_id)
            return False

        now: datetime = self._now()
        same = same_numbers(source, draft, results)
        record.plan = source.plan.model_copy()
        record.plan_history = list(source.plan_history)
        record.bindings, record.domain_results, record.draft_report = bindings, results, draft
        record.pending_plan, record.pending_bindings, record.error = None, {}, None
        record.clarifications = said
        if same:
            old: PublishedReport = source.published_report
            # Nguồn + định nghĩa chỉ số viết lại theo luật hiện tại; số và lời giữ đúng bản Analyst đã duyệt (bảng mới chỉ
            # khác ở chỗ có thêm số tổng mà lời đã nói).
            record.published_report = old.model_copy(update={
                "report_id": draft.report_id, "sources": self._report_builder.sources(source.plan),
                "metric_table": draft.evidence.metric_table,
            })
            record.rechecked_at = now
            record.ticket = _with(record.ticket, status="published", updated_at=now)
        else:
            record.previous_report = source.published_report
            record.ticket = _with(record.ticket, status="awaiting_report_review", updated_at=now)
            await self._finish_draft(record)
        MONITOR.record("reuse", "same_numbers" if same else "new_numbers")
        logger.info(
            "ticket reused id=%s source=%s same_numbers=%s", record.ticket.ticket_id, source.ticket.ticket_id, same,
        )
        return True

    def _rebuild(self, plan: QueryPlan, results: list[DomainResult]) -> DraftReport | None:
        if any(result.status != "ok" for result in results):
            return None
        try:
            draft = self._report_builder.build(plan, results)
        except InvalidEvidenceError:
            return None
        return None if draft.evidence.checks.grain == "fail" else draft
