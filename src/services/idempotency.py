"""Idempotency-Key cho `POST /tickets`: gửi lại cùng 1 câu (bấm 2 lần, client retry khi mạng chập) → 1 ticket, 1 lần Planner.

Client gửi header ``Idempotency-Key`` (uuid mỗi lần soạn câu). Server nhớ ``(user, key) → ticket_id`` trong ``TTL``:

- trùng key + cùng body → trả lại ticket cũ, **0 lời gọi LLM**;
- trùng key + khác body → 422 (key bị dùng lại cho câu khác là lỗi của client);
- 2 request cùng key chạy đồng thời → request sau chờ request đầu xong rồi nhận ticket của nó;
- Planner lỗi (ticket không được lưu) → không nhớ gì, retry cùng key chạy lại như mới.

Giới hạn: nhớ trong RAM của 1 process (như `_TICKET_LOCKS` và `LLM_DAILY_CAP`): restart là quên, nhiều instance
thì mỗi instance nhớ riêng. Đủ cho cửa sổ bấm đúp / retry vài giây; chạy nhiều instance thì chuyển sang ràng buộc
unique ``(created_by, idempotency_key)`` trong bảng ticket.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from src.services.ticket_errors import InvalidTicketRequestError

HEADER = "Idempotency-Key"
TTL_SECONDS = 24 * 3600
MAX_SLOTS = 10_000
_KEY_RE = re.compile(r"[A-Za-z0-9._:-]{8,128}")


def check_key(raw: str) -> str:
    """Key hợp lệ (8–128 ký tự chữ / số / ``._:-``, vd uuid) hoặc 422 ``invalid_request``."""
    if not _KEY_RE.fullmatch(raw):
        raise InvalidTicketRequestError(f"Header {HEADER} không hợp lệ: cần 8–128 ký tự chữ, số hoặc ._:- (vd uuid).")
    return raw


def fingerprint(body: str) -> str:
    """Dấu vân tay của body đã chuẩn hoá (vd ``TicketCreate.model_dump_json()``)."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class Slot:
    """1 key của 1 user. ``ticket_id`` chỉ có sau khi ticket đã được lưu."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    fingerprint: str | None = None
    ticket_id: str | None = None
    expires_at: float = 0.0


class IdempotencyStore:
    """``(user_id, key) → Slot`` trong RAM, tự dọn slot hết hạn; tối đa ``max_slots`` (bỏ slot cũ nhất khi đầy)."""

    def __init__(
        self, ttl_seconds: float = TTL_SECONDS, max_slots: int = MAX_SLOTS, clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_slots
        self._clock = clock
        self._slots: dict[tuple[str, str], Slot] = {}

    def __len__(self) -> int:
        return len(self._slots)

    def clear(self) -> None:
        self._slots.clear()

    @asynccontextmanager
    async def slot(self, user_id: str, key: str, body_fingerprint: str) -> AsyncIterator[Slot]:
        """Giữ lock của key trong lúc tạo ticket; ``slot.ticket_id`` có giá trị = đã tạo rồi, trả lại ticket đó.

        Raises:
            InvalidTicketRequestError: Key đã dùng cho một body khác (→ 422).
        """
        self._purge()
        slot = self._slots.setdefault((user_id, key), Slot(expires_at=self._clock() + self._ttl))
        async with slot.lock:
            if slot.ticket_id is not None and slot.fingerprint != body_fingerprint:
                raise InvalidTicketRequestError(
                    f"{HEADER} này đã dùng cho một câu hỏi khác. Soạn câu mới thì tạo key mới."
                )
            yield slot

    def remember(self, slot: Slot, ticket_id: str, body_fingerprint: str) -> None:
        """Ghi kết quả sau khi ticket đã lưu; TTL tính lại từ lúc này."""
        slot.ticket_id = ticket_id
        slot.fingerprint = body_fingerprint
        slot.expires_at = self._clock() + self._ttl

    def _purge(self) -> None:
        now = self._clock()
        for k in [k for k, s in self._slots.items() if s.expires_at <= now and not s.lock.locked()]:
            del self._slots[k]
        if len(self._slots) >= self._max:
            idle = sorted((s.expires_at, k) for k, s in self._slots.items() if not s.lock.locked())
            for _, k in idle[: len(self._slots) - self._max + 1]:
                del self._slots[k]
