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
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from time import sleep
from typing import Literal
from uuid import uuid4

from src.agents.query_registry import DataCoverage, DataScope, Domain
from src.shop import leaks, reader
from src.shop.database import ShopConnector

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


def _months(first: date, last: date, shown: int = MONTHS_SHOWN) -> list[tuple[date, date]]:
    """Return the newest months from ``first`` to ``last``, oldest first, as [start, start of the next)."""
    marks = [date(number // 12, number % 12 + 1, 1) for number in range(first.year * 12 + first.month - 1, last.year * 12 + last.month + 1)]
    return list(zip(marks, marks[1:], strict=False))[-shown:]


def _whole_months(days: set[date]) -> list[str] | None:
    """Return the first and last month that ``days`` spans from first to last day, or None: a half month must not pass for a month."""
    whole = [start for start, end in _months(min(days), max(days), shown=0) if min(days) <= start and end - timedelta(days=1) <= max(days)]
    return [whole[0].isoformat(), whole[-1].isoformat()] if whole else None


def _chat(loaded: reader.Loaded) -> dict:
    """Return what questions about these files can be answered with (``DataScope``, as JSON)."""
    ads, orders = _whole_months(loaded.ads_days), _whole_months({order.day for order in loaded.orders})
    no_sales = "campaign" if loaded.level != "campaign" else "range" if loaded.missing or loaded.open_below else None
    sales = ads if no_sales else orders  # without real revenue only the ads report is asked, so only its months count
    return {
        "coverage": {"marketing": ads, "sales": sales} if ads and sales else {}, "no_sales": no_sales,
        "channels": sorted({row[2].casefold() for row in (loaded.ads or loaded.tables())["marketing.campaigns"]}),
    }


def _swap(old: Path, new: Path | None) -> None:
    """Put ``new`` in the place of ``old``. A folder in use cannot be renamed on Windows, so it is either whole or gone, never half."""
    aside = old.with_name(f"{old.name}-{uuid4().hex}")
    for left in range(10, -1, -1):
        try:
            if old.exists():
                old.rename(aside)
            break
        except PermissionError:  # a question is being answered from it: that takes a moment
            if not left:
                raise ShopError("shop_in_use", "Dữ liệu đang được dùng, thử lại sau vài giây.", 503) from None
            sleep(0.2)
    if new:
        new.rename(old)
    shutil.rmtree(aside, ignore_errors=True)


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
            except ShopError:
                raise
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
                "orders": len(loaded.orders), "level": loaded.level, "notes": loaded.notes, "months": list(pages), "pages": pages, "chat": _chat(loaded),
                "month": (whole or list(pages))[-1],  # the one to open on: the newest month both files cover from first to last day
            }
            (fresh / "shop.json").write_text(json.dumps(shop, ensure_ascii=False), encoding="utf-8")
            _swap(folder, fresh)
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

    def chat(self, user_id: str) -> tuple[DataScope, ShopConnector] | None:
        """Return what this user's questions may be about and the connector that answers them, or None without a shop."""
        shop = self.shop(user_id)
        if shop is None:
            return None
        coverage = {Domain(name): DataCoverage(*map(date.fromisoformat, months)) for name, months in shop["chat"]["coverage"].items()}
        scope = DataScope(date.fromisoformat(shop["last_day"]), coverage, frozenset(shop["chat"]["channels"]), shop["chat"]["no_sales"])
        folder = self._folder(user_id)
        ads = folder / "ads.duckdb"  # there when the orders name no campaign: "high" then holds one made-up campaign
        return scope, ShopConnector({Domain.MARKETING: ads if ads.exists() else folder / "high.duckdb", **({} if scope.no_sales else {Domain.SALES: folder / "high.duckdb"})}, scope)

    def delete(self, user_id: str) -> None:
        """Delete everything kept for this user."""
        self.drop_draft(user_id)
        _swap(self._folder(user_id), None)
        for folder in self._root.glob(f"{self._folder(user_id).name}*"):
            shutil.rmtree(folder)


@lru_cache(maxsize=1)
def shop_store(folder: str) -> ShopStore:
    """Return the one store of the app."""
    return ShopStore(Path(folder))
