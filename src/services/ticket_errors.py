"""Ticket service errors (split from ticket_service.py, which re-exports it)."""



from src.models.schemas import Error

# ---------------------------------------------------------------------------
# Lỗi tầng service → route map sang HTTP code
# ---------------------------------------------------------------------------


class TicketServiceError(Exception):
    """Gốc của lỗi service; `message` hiện thẳng lên UI (tiếng Việt)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class TicketNotFoundError(TicketServiceError):
    """Ticket không tồn tại, hoặc Manager xem ticket người khác (→ 404, không lộ ticket tồn tại)."""


class TicketConflictError(TicketServiceError):
    """Thao tác sai trạng thái ticket hoặc lệch `revision` (→ 409)."""


class InvalidTicketRequestError(TicketServiceError):
    """Body đúng schema nhưng sai so với state, vd câu làm rõ ghép vượt 2000 ký tự (→ 422)."""


class RevisionRefusedError(TicketServiceError):
    """Feedback revise không dùng được (→ 422, body là `error`); ticket giữ nguyên như trước khi revise.

    Args:
        error: Lý do hiện lên UI, `code` là `needs_clarification` (kèm `suggestions`) hoặc `unsupported`.
    """

    def __init__(self, error: Error):
        super().__init__(error.message)
        self.error = error


class PlanRevisionError(RevisionRefusedError):
    """Planner không dựng được plan mới từ feedback (Gate 1, hoặc Gate 2 `requires_replan`)."""


class ReportRevisionError(RevisionRefusedError):
    """Feedback Gate 2 mơ hồ, không biết trình bày lại draft thế nào."""
