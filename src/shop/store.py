"""Keep each user's shop: the files while they are being read, then the database and the pages.

The raw files stay in memory, at most ``DRAFT_MINUTES``, and are never written to disk or logged: they hold the names,
phones and addresses of customers. What is saved is only what ``reader`` takes from them.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import uuid4

from src.shop import leaks, reader

logger = logging.getLogger("ai20k.shop")

DRAFT_MINUTES = 15
MAX_HELD_BYTES = 600_000_000  # files of everybody together, waiting in memory
MAX_ADS_FILES = 5
MONTHS_SHOWN = 24
Kind = Literal["ads", "orders"]


class ShopError(Exception):
    """Something the user can act on. ``code`` is for the screen, ``status`` for HTTP."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass
class Draft:
    """Files on their way in, and what the owner has answered so far."""

    ads: list[tuple[str, bytes]] = field(default_factory=list)
    orders: tuple[str, bytes] | None = None
    answers: dict[str, str] = field(default_factory=dict)
    asked: reader.Ask | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    timer: threading.Timer | None = None

    @property
    def size(self) -> int:
        return sum(len(raw) for _, raw in (*self.ads, *([self.orders] if self.orders else [])))


def _months(first: date, last: date) -> list[tuple[date, date]]:
    """Return the newest months from ``first`` to ``last``, oldest first, as [start, start of the next)."""
    marks = [date(number // 12, number % 12 + 1, 1) for number in range(first.year * 12 + first.month - 1, last.year * 12 + last.month + 1)]
    return list(zip(marks, marks[1:], strict=False))[-MONTHS_SHOWN:]


class ShopStore:
    """One folder per user under ``root``; the folder name is a hash, so a user id can never point outside it."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._drafts: dict[str, Draft] = {}
        self._lock = threading.Lock()

    def _folder(self, user_id: str) -> Path:
        return self._root / sha256(user_id.encode()).hexdigest()[:32]

    # ------------------------------------------------ files on their way in

    def add_file(self, user_id: str, kind: Kind, name: str, raw: bytes) -> dict:
        """Keep one file in memory; a second order list replaces the first. Return the names held so far."""
        with self._lock:
            if sum(draft.size for draft in self._drafts.values()) + len(raw) > MAX_HELD_BYTES:
                raise ShopError("shop_busy", "Đang có nhiều người tải file, thử lại sau vài phút.", 503)
            draft = self._drafts.setdefault(user_id, Draft())
            self._keep_a_while(user_id, draft)
        with draft.lock:
            if kind == "orders":
                draft.orders = (name, raw)
            elif len(draft.ads) >= MAX_ADS_FILES:
                raise ShopError("too_many_files", f"Tối đa {MAX_ADS_FILES} báo cáo quảng cáo.")
            else:
                draft.ads.append((name, raw))
            draft.answers, draft.asked = {}, None  # answers were about the other files
            return {"ads": [title for title, _ in draft.ads], "orders": draft.orders[0] if draft.orders else None}

    def _keep_a_while(self, user_id: str, draft: Draft) -> None:
        if draft.timer:
            draft.timer.cancel()
        draft.timer = threading.Timer(DRAFT_MINUTES * 60, self._drop, (user_id, draft))
        draft.timer.daemon = True
        draft.timer.start()

    def _drop(self, user_id: str, draft: Draft) -> None:
        with self._lock:
            if self._drafts.get(user_id) is draft:
                del self._drafts[user_id]
        if draft.timer:
            draft.timer.cancel()
        reader.forget()

    def drop_draft(self, user_id: str) -> None:
        """Forget the files that were being read."""
        if draft := self._drafts.get(user_id):
            self._drop(user_id, draft)

    # ------------------------------------------------ reading them

    def read(self, user_id: str, answer: tuple[str, str] | None = None) -> dict:
        """Read the files as far as they go: ``{"question": …}`` when only the owner knows, else ``{"shop": …}``, saved.

        Raises:
            ShopError: a file is missing, or the answer is not one of the choices last shown.
        """
        draft = self._drafts.get(user_id)
        if draft is None or not draft.ads or draft.orders is None:
            raise ShopError("files_missing", "Cần cả báo cáo quảng cáo và file đơn hàng.")
        with draft.lock:
            if answer:
                key, value = answer
                if draft.asked is None or key != draft.asked.key or value not in draft.asked.options:
                    raise ShopError("wrong_answer", "Câu trả lời không khớp câu đang hỏi.", 422)
                draft.answers[key] = value
            try:
                loaded = reader.load([raw for _, raw in draft.ads], draft.orders[1], draft.answers)
            except reader.Ask as question:
                if question.key in draft.answers:  # the answer did not settle it: no use asking the same thing again
                    question.options = []
                draft.asked = question
                return {"question": {"key": question.key, "text": question.text, "options": [{"value": option, "label": reader.LABELS.get(option, option)} for option in question.options]}}
            except Exception as exc:  # noqa: BLE001 — a file nobody foresaw must not become a 500 with its content in the log
                logger.error("shop_unreadable error=%s", type(exc).__name__)
                self._drop(user_id, draft)
                raise ShopError("unreadable", "Không đọc được file này. Thử xuất lại dạng CSV UTF-8.", 422) from None
            if not loaded.ads_days or not loaded.orders:
                self._drop(user_id, draft)
                raise ShopError("empty_file", "File không có dòng dữ liệu nào.", 422)
            try:
                shop = self._save(user_id, loaded, [name for name, _ in draft.ads], draft.orders[0])
            except Exception as exc:  # noqa: BLE001 — disk full, a report that cannot be built: the old shop is still there
                logger.error("shop_not_saved error=%s", type(exc).__name__)
                raise ShopError("not_saved", "Đọc được file nhưng không dựng được trang. Dữ liệu cũ vẫn còn.", 500) from None
            finally:
                self._drop(user_id, draft)
        return {"shop": shop}

    def _save(self, user_id: str, loaded: reader.Loaded, ads: list[str], orders: str) -> dict:
        """Build the databases and every month's page in a new folder, then put it in the place of the old one."""
        folder = self._folder(user_id)
        fresh = folder.with_name(f"{folder.name}-{uuid4().hex}")  # same start as the folder: ``delete`` finds it even after a crash
        fresh.mkdir(parents=True)
        try:
            databases = leaks.open_both(loaded, fresh)
            try:
                months = _months(min(loaded.ads_days), max(loaded.ads_days))
                pages = {f"{start:%m/%Y}": leaks.facts(leaks.build(loaded, databases, start, end, Decimal("0.3"))) for start, end in months}
            finally:
                for database in databases:
                    if database:
                        database.close()
            first, last = (pick(end(days) for days in (loaded.ads_days, {order.day for order in loaded.orders})) for pick, end in ((max, min), (min, max)))
            whole = [f"{start:%m/%Y}" for start, end in months if first <= start and end - timedelta(days=1) <= last]
            shop = {
                "ads_files": ads, "orders_file": orders, "read_at": datetime.now(UTC).isoformat(timespec="seconds"), "last_day": loaded.last_day.isoformat(),
                "orders": len(loaded.orders), "level": loaded.level, "notes": loaded.notes, "months": list(pages), "pages": pages,
                "month": (whole or list(pages))[-1],  # the one to open on: the newest month both files cover from first to last day
            }
            (fresh / "shop.json").write_text(json.dumps(shop, ensure_ascii=False), encoding="utf-8")
            if folder.exists():
                shutil.rmtree(folder)
            fresh.rename(folder)
        except BaseException:
            shutil.rmtree(fresh, ignore_errors=True)
            raise
        logger.info("shop_saved orders=%d months=%d level=%s", len(loaded.orders), len(pages), loaded.level)
        return shop

    # ------------------------------------------------ afterwards

    def shop(self, user_id: str) -> dict | None:
        """Return the saved shop, or None."""
        path = self._folder(user_id) / "shop.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def delete(self, user_id: str) -> None:
        """Delete everything kept for this user."""
        self.drop_draft(user_id)
        for folder in self._root.glob(f"{self._folder(user_id).name}*"):
            shutil.rmtree(folder)
