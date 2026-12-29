"""Câu đã được duyệt, hoặc còn đang ở Analyst, thì hỏi lại không bắt Analyst làm lại (Khuê 2026-12-24), cờ `reuse_approved`.

Khoá so = câu hỏi + mọi câu Manager đã trả lời, đúng thứ tự (+ grain, period_hint), so trên bản đã chuẩn hoá mà Planner
đọc: "t11/26" = "T11.2026" = "tháng 11/2026" (Khuê 2026-12-25). Trúng → chạy lại SQL đã duyệt:

    số y hệt   → `published` ngay với báo cáo cũ (giữ người duyệt, giờ duyệt) + `rechecked_at`; 0 lời gọi LLM
    số khác    → thẳng Gate 2, `previous_report` = báo cáo cũ để Analyst so; Manager chưa thấy số mới
    chạy lỗi   → coi như không trúng, đi đường thường (Planner → Gate 1)

Chưa duyệt nhưng ticket y hệt còn ở Gate 1 / Gate 2 → trả lại chính ticket đó, không tạo cái thứ hai (Khuê 2026-12-27: gửi 1 câu
2 lần, Analyst duyệt 1 cái, từ chối cái kia → chat chỉ hiện cái bị từ chối). 0 lời gọi LLM.

Mọi SQL và mọi con số Manager thấy vẫn đều từng được người duyệt. Chỉ lấy ticket của chính Manager đó.
"""

import asyncio
import logging
import unicodedata
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Any

from src.agents.bare_periods import bare_period_chips
from src.agents.planner_patterns import MOVING_TIME, _expand_short_years, _strip_accents
from src.agents.query_registry import as_of_date
from src.agents.question_aliases import normalize_question
from src.agents.range_signs import range_sign_buttons, read_range_sign
from src.agents.template_selector import BindValue
from src.flags import flag
from src.models.report_context import AnalystChange, ReportContext
from src.models.schemas import DomainResult, DraftReport, PublishedReport, QueryPlan, Ticket
from src.services.executor import Connector, execute_plan
from src.services.metric_evidence import same_metric_table
from src.services.pipeline_monitor import MONITOR
from src.services.report_generator import InvalidEvidenceError
from src.services.ticket_records import TicketRecord, TicketRepository, _with

logger = logging.getLogger("ai20k.tickets")

_NUMBERS = ("rows", "comparisons", "thresholds", "trend_table")
_WITH_ANALYST = ("awaiting_plan_approval", "awaiting_report_review")
_VN = timezone(timedelta(hours=7))


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _meaning(question: str, answers: Sequence[str]) -> tuple[str, ...]:
    """Từng dòng như Planner đọc (cùng luật, cùng cờ `normalize`): ra cùng chữ ở đây thì Planner nhận cùng 1 đầu vào.

    Ghép rồi mới chuẩn hoá, vì "chi phí 10/2026" + "Tháng 10/2026" = "chi phí tháng 10/2026" (bare_periods.py).
    """
    return _read("\n".join([question, *answers]), flag("normalize"))


@lru_cache(maxsize=10_000)
def _read(said: str, normalize: bool) -> tuple[str, ...]:
    # Nhớ lại: mỗi câu hỏi mới so với mọi câu cũ của Manager đó, mà chuẩn hoá 1 câu mất ~0,15 ms.
    return tuple(map(_text, _expand_short_years(normalize_question(said) if normalize else said).split("\n")))


def _key(ticket: Ticket, answers: Sequence[str]) -> tuple[object, ...]:
    return ticket.grain, ticket.period_hint, *_meaning(ticket.question, answers)


def _moving(ticket: Ticket, answers: Sequence[str]) -> bool:
    return bool(MOVING_TIME.search(_strip_accents(_text("\n".join([ticket.question, *answers])))))


def _unclear(ticket: Ticket, answers: Sequence[str]) -> bool:
    """ "10/2026" chưa rõ tháng hay tuần: hỏi đã, kể cả khi từng duyệt đúng chữ này lúc app còn tự hiểu là tháng."""
    said = "\n".join([ticket.question, *answers])
    return bool(bare_period_chips(said) or range_sign_buttons(read_range_sign(said, normalize_question)))


def look(store: TicketRepository, ticket: Ticket, answers: Sequence[str]) -> tuple[TicketRecord | None, TicketRecord | None]:
    """Tìm câu y hệt của cùng Manager (khác cách gõ vẫn tính là cùng), gần nhất trước.

    So bằng câu hỏi + câu trả lời của riêng Manager đó, khớp rồi mới dựng trọn ticket: dựng mọi ticket của mọi người mất
    0,4 giây ở 1.000 ticket (`poc/2026-12-29-reuse-lookup/`).

    Returns:
        (ticket đã gửi, ticket còn ở Gate 1 / Gate 2). "Tháng này" không bao giờ dùng lại báo cáo cũ, nhưng vẫn là cùng 1 câu
        đang chờ nếu hỏi trong cùng ngày (giờ Việt Nam). Khác `priority` thì không nhập vào ticket đang chờ, vì lần gửi gấp
        sẽ nằm im trong ticket thường.
    """
    if _unclear(ticket, answers):
        return None, None
    key, moving = _key(ticket, answers), _moving(ticket, answers)
    same = [other for other, said in store.asked(ticket.created_by, ("published", *_WITH_ANALYST)) if _key(other, said) == key]

    def first(fits: Callable[[Ticket], bool], usable: Callable[[TicketRecord], bool]) -> TicketRecord | None:
        records = (store.readable(other.ticket_id) for other in same if fits(other))
        return next((record for record in records if record is not None and usable(record)), None)

    def day(asked: Ticket) -> date:
        return asked.created_at.astimezone(_VN).date()

    # `usable` nhìn lại trạng thái: Analyst có thể vừa bấm xong giữa 2 lần đọc.
    approved = None if moving else first(
        lambda other: other.status == "published",
        lambda record: record.ticket.status == "published" and record.plan is not None and record.published_report is not None,
    )
    waiting = first(
        lambda other: other.status in _WITH_ANALYST and other.ticket_id != ticket.ticket_id
        and other.priority == ticket.priority and (not moving or day(other) == day(ticket)),
        lambda record: record.ticket.status in _WITH_ANALYST,
    )
    return approved, waiting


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


def _operation(plan: QueryPlan, *names: str) -> tuple[Any, ...] | None:
    """Return the named arguments of the plan's main operation, None when it has none of them."""
    return next((tuple(op.args[name] for name in names) for op in plan.operations if set(names) <= op.args.keys()), None)


def _channel_scope(plan: QueryPlan) -> tuple[set[str], set[str]]:
    return set(plan.params.channels or ()), set(plan.params.exclude_channels or ())


def _limit(plan: QueryPlan) -> tuple[Any, ...]:
    """Return what decides which campaigns are flagged or kept: the ROAS gap ratio, or the filter's "trên 100 triệu"."""
    kept = _operation(plan, "operator", "value")
    return plan.params.low_ratio, kept and (kept[0], Decimal(kept[1]))


def _changes(first: QueryPlan, now: QueryPlan) -> list[AnalystChange]:
    a, b = first.params, now.params
    parts: dict[AnalystChange, bool] = {
        "channels": _channel_scope(first) != _channel_scope(now),
        "period": (a.period_start, a.period_end, a.compare_start, a.compare_end)
        != (b.period_start, b.period_end, b.compare_start, b.compare_end),
        "metric": first.metrics != now.metrics,
        "grain": a.grain != b.grain,
        "threshold": _limit(first) != _limit(now),
        "ranking": _operation(first, "limit", "direction") != _operation(now, "limit", "direction"),
    }
    return [name for name, changed in parts.items() if changed]


def report_context(record: TicketRecord) -> ReportContext | None:
    """Phạm vi của báo cáo đang có (nháp hoặc đã gửi) + phần Analyst đã đổi; `None` khi chưa có plan."""
    if record.plan is None:
        return None
    first, now = record.plan_history[0] if record.plan_history else record.plan, record.plan.params
    asked = first.params
    same_range = (asked.grain, asked.period_start, asked.period_end) == (now.grain, now.period_start, now.period_end)
    return ReportContext(
        asked_range=first.asked_range if same_range else None,  # Analyst đổi kỳ rồi thì câu "chỉ có 12 tuần gần nhất" hết đúng
        asked_channels=asked.channels or None,
        asked_exclude_channels=asked.exclude_channels or None,
        channels=record.plan.params.channels or None,
        exclude_channels=record.plan.params.exclude_channels or None,
        changed_by_analyst=_changes(record.plan_history[0], record.plan) if record.plan_history else [],
        rechecked_at=record.rechecked_at,
    )


class TicketReuseMixin:
    """Phần dùng lại của `TicketService` (cần `store`, `_now`, `_locks`, `_report_builder`, `_finish_draft`)."""

    def _asking(
        self, ticket: Ticket, answers: Sequence[str], connector: Connector | None
    ) -> AbstractAsyncContextManager[object]:
        """Khoá theo câu hỏi, giữ tới khi ticket đã lưu: gửi 2 lần sát nhau thì lần sau chờ rồi thấy ticket của lần trước."""
        if connector is None or not flag("reuse_approved"):
            return nullcontext()
        return self._locks[f"asking:{ticket.created_by}:{_key(ticket, answers)!r}"]

    async def _already_asked(
        self, record: TicketRecord, connector: Connector | None, answers: Sequence[str] = ()
    ) -> TicketRecord | None:
        """Câu này đã được duyệt hoặc còn đang ở Analyst thì trả ticket để dùng, `None` = phải hỏi Planner.

        Args:
            record: Ticket đang hỏi; chỉ bị sửa khi chính nó được trả về (nơi gọi tự `save`).
            connector: `None` (eval, test không có DB) = không dùng lại.
            answers: Câu trả lời đang gửi, chưa nằm trong `record.clarifications`.

        Returns:
            Chính `record`, đã tới `published` / Gate 2 bằng SQL từng duyệt; hoặc 1 ticket KHÁC còn đang chờ Analyst
            (`record` thành thừa, nơi gọi bỏ nó đi).
        """
        if connector is None or not flag("reuse_approved"):
            return None
        said = [*record.clarifications, *answers]
        source, waiting = await asyncio.to_thread(look, self.store, record.ticket, said)
        bindings: dict[str, dict[str, BindValue]] = {}
        results: list[DomainResult] = []
        draft: DraftReport | None = None
        if source is not None:
            bindings = _today(source.bindings)
            results = await asyncio.to_thread(execute_plan, source.plan, bindings, connector)
            draft = self._rebuild(source.plan, results)
            if draft is None:
                MONITOR.record("reuse", "recheck_failed")
                logger.warning("ticket reuse failed id=%s source=%s", record.ticket.ticket_id, source.ticket.ticket_id)
        same = draft is not None and same_numbers(source, draft, results)
        # Số y hệt thì trả ngay còn nhanh hơn chờ; số đã đổi mà Analyst đang xem đúng câu này thì đừng đưa thêm thẻ thứ hai.
        if waiting is not None and not same:
            MONITOR.record("reuse", "joined_open")
            logger.info("ticket joined id=%s open=%s", record.ticket.ticket_id, waiting.ticket.ticket_id)
            return waiting
        if draft is None:
            return None

        now: datetime = self._now()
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
        return record

    def _rebuild(self, plan: QueryPlan, results: list[DomainResult]) -> DraftReport | None:
        if any(result.status != "ok" for result in results):
            return None
        try:
            draft = self._report_builder.build(plan, results)
        except InvalidEvidenceError:
            return None
        return None if draft.evidence.checks.grain == "fail" else draft
