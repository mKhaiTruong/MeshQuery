"""Ticket records and repositories (split from ticket_service.py, which re-exports it)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from src.agents.template_selector import BindValue
from src.models.schemas import (
    DomainResult,
    DraftReport,
    Error,
    PublishedReport,
    QueryPlan,
    Ticket,
)

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class TicketRecord:
    """Toàn bộ state server của 1 ticket; `TicketView` chỉ là lát cắt theo quyền xem.

    `bindings` (giá trị bind `:param` theo `query_id`) không bao giờ ra API.
    `draft_report` giữ lại sau Gate 2 để audit, nhưng view chỉ trả khi `awaiting_report_review`.
    `plan_history` giữ các plan cũ (`superseded`) sau mỗi lần revise, chỉ để audit, không ra API.
    `pending_plan` / `pending_bindings`: plan dựng sẵn cho `error.proposal` (#120), chờ Manager
    bấm [Đúng]; không bao giờ ra API, bị xóa ở mọi lần `_apply_plan` không có proposal.
    `rechecked_at` / `previous_report`: câu đã được duyệt trước đó (xem ticket_reuse.py): số vẫn thế / số đã đổi.
    """

    ticket: Ticket
    error: Error | None = None
    plan: QueryPlan | None = None
    bindings: dict[str, dict[str, BindValue]] = field(default_factory=dict)
    pending_plan: QueryPlan | None = None
    pending_bindings: dict[str, dict[str, BindValue]] = field(default_factory=dict)
    domain_results: list[DomainResult] = field(default_factory=list)
    draft_report: DraftReport | None = None
    published_report: PublishedReport | None = None
    clarifications: list[str] = field(default_factory=list)
    plan_history: list[QueryPlan] = field(default_factory=list)
    rechecked_at: datetime | None = None
    previous_report: PublishedReport | None = None


class TicketRepository(Protocol):
    """Nơi lưu `TicketRecord`; service chỉ đọc/ghi qua các method này.

    Pattern: repository. Mọi thao tác đổi state gọi `save(record)` ở cuối (trong lock của ticket)
    → đổi sang store bền (vd Postgres JSONB) chỉ cần 1 implementation mới, không sửa service.
    """

    def get(self, ticket_id: str) -> TicketRecord | None:
        """Trả record theo `ticket_id`, `None` nếu không có."""
        ...

    def list_newest_first(self) -> list[TicketRecord]:
        """Trả mọi record, ticket tạo sau đứng trước."""
        ...

    def list_written(
        self, kind: str, write: Callable[[TicketRecord], bytes], *, created_by: str | None = None, status: str | None = None
    ) -> list[bytes]:
        """Trả `write(record)` của mọi ticket khớp bộ lọc, ticket tạo sau đứng trước.

        Args:
            kind: Tên của cách viết; cùng `kind` thì `write` phải cho cùng kết quả, để store được phép nhớ lại.
            write: Hàm viết 1 record, chỉ phụ thuộc record.
            created_by: Chỉ lấy ticket của user này; `None` = mọi người.
            status: Chỉ lấy trạng thái này; `None` = mọi trạng thái.
        """
        ...

    def asked(self, created_by: str, statuses: Sequence[str]) -> list[tuple[Ticket, list[str]]]:
        """Trả (ticket, các câu trả lời làm rõ) của 1 Manager ở các trạng thái này, ticket tạo sau đứng trước.

        Chỉ để so câu hỏi: không dựng plan, số liệu hay báo cáo. Cần trọn ticket thì gọi `readable`.
        """
        ...

    def readable(self, ticket_id: str) -> TicketRecord | None:
        """Như `get`, nhưng ticket lệch schema hiện tại cũng là `None` thay vì raise."""
        ...

    def save(self, record: TicketRecord) -> None:
        """Ghi record (tạo mới hoặc ghi đè theo `ticket.ticket_id`)."""
        ...

    def delete(self, ticket_id: str) -> None:
        """Xoá hẳn record; không có thì thôi (không raise)."""
        ...


class InMemoryTicketRepository(dict[str, TicketRecord]):
    """Repository trong RAM (restart server là mất), dùng cho demo và test.

    Kế thừa `dict` (`get` có sẵn) để test cũ vẫn đọc / xóa store như dict. Ghi đè key cũ
    giữ nguyên vị trí chèn ban đầu → thứ tự "mới tạo trước" không đổi sau mỗi lần `save`.
    """

    def list_newest_first(self) -> list[TicketRecord]:
        """Trả record theo thứ tự chèn ngược (không theo `created_at`, xem `TicketService.list_tickets`)."""
        return list(reversed(self.values()))

    def list_written(
        self, kind: str, write: Callable[[TicketRecord], bytes], *, created_by: str | None = None, status: str | None = None
    ) -> list[bytes]:
        """Viết lại từ đầu mỗi lần: store này cho demo và test, record có thể bị sửa tại chỗ."""
        return [
            write(record) for record in self.list_newest_first()
            if created_by in (None, record.ticket.created_by) and status in (None, record.ticket.status)
        ]

    def asked(self, created_by: str, statuses: Sequence[str]) -> list[tuple[Ticket, list[str]]]:
        """Trả (ticket, các câu trả lời) của 1 Manager, ticket tạo sau đứng trước."""
        return [
            (record.ticket, record.clarifications) for record in self.list_newest_first()
            if record.ticket.created_by == created_by and record.ticket.status in statuses
        ]

    def readable(self, ticket_id: str) -> TicketRecord | None:
        """Record trong RAM luôn đúng schema."""
        return self.get(ticket_id)

    def save(self, record: TicketRecord) -> None:
        """Ghi record theo `ticket.ticket_id`."""
        self[record.ticket.ticket_id] = record

    def delete(self, ticket_id: str) -> None:
        """Xoá record khỏi RAM."""
        self.pop(ticket_id, None)


def _with(ticket: Ticket, **update) -> Ticket:
    # model_copy không chạy validator → dựng lại để vẫn ép luật feedback / updated_at.
    return Ticket.model_validate({**ticket.model_dump(), **update})
