"""Session store in-memory cho HITL duyệt plan (màn 02b).

Vì sao tồn tại: `POST /query` trả plan chờ duyệt, `POST /decision` đến sau ở request
khác → cần nhớ plan + trạng thái theo `session_id` (sau này = LangGraph `thread_id`).
Store chỉ cho phép chuyển `awaiting_approval → decided` đúng 1 lần: bấm Approve 2 lần
(double-click, retry mạng) thì lần sau nhận `SessionConflictError` (→ HTTP 409),
không chạy query 2 lần.

Giới hạn: chỉ sống trong 1 process. Chạy nhiều worker uvicorn / nhiều instance Cloud Run
thì mỗi nơi 1 store riêng → khi đó phải chuyển sang checkpointer / DB dùng chung.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

from src.models.schemas import QueryPlan

SessionStatus = Literal["awaiting_approval", "decided"]
DecisionAction = Literal["approve", "reject"]


class SessionNotFoundError(KeyError):
    """Báo session_id không tồn tại hoặc đã hết hạn (→ HTTP 404)."""


class SessionConflictError(RuntimeError):
    """Báo session không ở trạng thái cho phép thao tác (→ HTTP 409)."""


@dataclass(frozen=True)
class SessionRecord:
    """Lưu trạng thái duyệt plan của 1 session.

    Frozen để code ngoài store không sửa thẳng record (bỏ qua lock); muốn đổi thì
    đi qua method của `SessionStore`.
    """

    session_id: str
    user: str
    plan: QueryPlan
    status: SessionStatus
    decision: DecisionAction | None
    updated_at: float


class SessionStore:
    """Quản lý session HITL in-memory theo `session_id`, có TTL tùy chọn.

    Mọi thao tác đọc-rồi-ghi chạy trong 1 `asyncio.Lock` chung. Hiện chưa có `await`
    nào giữa đọc và ghi nên event loop đã tự tuần tự; lock giữ cho đúng khi sau này
    thêm bước async (vd ghi checkpointer) vào giữa.
    """

    def __init__(self, ttl: float | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        """Khởi tạo store rỗng.

        Args:
            ttl: Số giây session sống kể từ lần cập nhật cuối; `None` = không hết hạn
                (TTL chưa chốt, xem architecture_diagram.md mục 9).
            clock: Hàm trả thời gian hiện tại (giây), inject được để test TTL.

        Raises:
            ValueError: Nếu `ttl` không dương.
        """
        if ttl is not None and ttl <= 0:
            raise ValueError("ttl phải > 0 hoặc None")
        self._ttl = ttl
        self._clock = clock
        self._records: dict[str, SessionRecord] = {}
        self._lock = asyncio.Lock()

    def _get_live(self, session_id: str) -> SessionRecord | None:
        """Lấy record còn hạn; hết hạn thì xóa luôn và trả None. Gọi khi đang giữ lock."""
        record = self._records.get(session_id)
        if record is None:
            return None
        if self._ttl is not None and self._clock() - record.updated_at > self._ttl:
            del self._records[session_id]
            return None
        return record

    async def create(self, session_id: str, user: str, plan: QueryPlan) -> SessionRecord:
        """Lưu plan mới chờ duyệt cho session (gọi ở `POST /query`).

        Session đã có, cùng user và đã `decided` thì ghi đè (hỏi tiếp trong cùng hội thoại).

        Args:
            session_id: ID session, sau này = LangGraph `thread_id`.
            user: User mock (X-User) sở hữu session.
            plan: QueryPlan chờ duyệt.

        Returns:
            Record mới với `status = "awaiting_approval"`.

        Raises:
            SessionConflictError: Session thuộc user khác (chặn chiếm hội thoại bằng cách đoán
                `session_id`), hoặc đang `awaiting_approval` (phải approve / reject plan cũ trước).
        """
        async with self._lock:
            current = self._get_live(session_id)
            if current is not None and current.user != user:
                raise SessionConflictError(f"session {session_id} thuộc user khác")
            if current is not None and current.status == "awaiting_approval":
                raise SessionConflictError(f"session {session_id} đang chờ duyệt plan cũ")
            record = SessionRecord(
                session_id=session_id,
                user=user,
                plan=plan,
                status="awaiting_approval",
                decision=None,
                updated_at=self._clock(),
            )
            self._records[session_id] = record
            return record

    async def get(self, session_id: str) -> SessionRecord:
        """Đọc record của session.

        Raises:
            SessionNotFoundError: Không có session hoặc đã hết hạn.
        """
        async with self._lock:
            record = self._get_live(session_id)
            if record is None:
                raise SessionNotFoundError(session_id)
            return record

    async def decide(self, session_id: str, action: DecisionAction, user: str) -> SessionRecord:
        """Chuyển session từ `awaiting_approval` sang `decided`, đúng 1 lần.

        Check chủ session nằm cùng lock với bước chuyển trạng thái → không có khe hở giữa
        "kiểm tra user" và "quyết định".

        Args:
            session_id: ID session cần duyệt.
            action: `"approve"` hoặc `"reject"` (`edit` bị chặn 501 ở route, không vào đây).
            user: User đang gửi quyết định, phải là chủ session.

        Returns:
            Record đã `decided`, kèm `decision` và plan để route chạy tiếp.

        Raises:
            SessionNotFoundError: Không có session, đã hết hạn, hoặc session của user khác
                (cùng lỗi để không lộ session tồn tại).
            SessionConflictError: Session đã `decided` (vd bấm Approve lần 2).
            ValueError: `action` không phải approve / reject.
        """
        if action not in ("approve", "reject"):
            raise ValueError(f"action không hợp lệ: {action!r}")
        async with self._lock:
            record = self._get_live(session_id)
            if record is None or record.user != user:
                raise SessionNotFoundError(session_id)
            if record.status != "awaiting_approval":
                raise SessionConflictError(f"session {session_id} đã được quyết định ({record.decision})")
            decided = replace(record, status="decided", decision=action, updated_at=self._clock())
            self._records[session_id] = decided
            return decided
