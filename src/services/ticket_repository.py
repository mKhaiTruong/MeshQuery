"""Lưu `TicketRecord` bền vào Postgres (bảng `tickets`, cột `data` JSONB) để redeploy không mất ticket.

`TicketService` chỉ thấy `TicketRepository` (Protocol ở `ticket_service.py`); file này thêm:

    record_to_json / record_from_json   TicketRecord ↔ dict JSON-native (giữ đúng kiểu date / datetime / Decimal)
    PostgresTicketRepository             get / readable / asked / list_newest_first / list_written / save trên 1 bảng Postgres
    PostgresFrameStore                   khung câu đã hiểu (bảng `question_frames`) cho `question_frames.FRAMES`
    PostgresLLMUsageStore                bộ đếm lượt LLM / ngày bền (bảng `llm_daily_usage`) cho LLMDailyBudget
    PostgresLLMSpendStore                tiền LLM / ngày bền (bảng `llm_daily_spend`) cho DailySpend

Vì sao tự gắn tag kiểu: field kiểu `Any` / union (`bindings` là `date | str | ...`,
`DomainResult.rows` chứa `Decimal` từ DB) mà dump JSON thường thì đọc lại thành `str` → mất kiểu.
"""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal
from threading import Lock
from typing import Any, TypeVar

from pydantic import TypeAdapter
from sqlalchemy import Engine, create_engine, make_url, text

from src.models.schemas import Ticket
from src.services.llm import LLMBudgetExceededError
from src.services.llm_cost import highest_reached
from src.services.ticket_service import TicketRecord

logger = logging.getLogger("ai20k.tickets")

_RECORD = TypeAdapter(TicketRecord)
# 1 key duy nhất, tên không trùng field nào của schema → không lẫn với dict dữ liệu thật.
_TAGS = {"__datetime__": datetime.fromisoformat, "__date__": date.fromisoformat, "__decimal__": Decimal}
_TABLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
# 2 cột hệ thống Postgres tự đổi ở mọi lần ghi dòng, kể cả ghi từ instance khác.
_VERSION = "xmin::text || ctid::text"
_READ_AT_ONCE = 50
T = TypeVar("T")


def _encode(value: Any) -> Any:
    # datetime là subclass của date → phải kiểm trước.
    if isinstance(value, datetime):
        return {"__datetime__": value.isoformat()}
    if isinstance(value, date):
        return {"__date__": value.isoformat()}
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if len(value) == 1:
            ((key, raw),) = value.items()
            if key in _TAGS:
                return _TAGS[key](raw)
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def record_to_json(record: TicketRecord) -> dict[str, Any]:
    """Chuyển `TicketRecord` thành dict chỉ gồm kiểu JSON (ghi được vào cột JSONB).

    Returns:
        Dict theo field của `TicketRecord`; giá trị date / datetime / Decimal được gắn tag,
        vd `{"__date__": "2026-10-01"}`, để `record_from_json` dựng lại đúng kiểu.
    """
    return _encode(_RECORD.dump_python(record, mode="python"))


def record_from_json(data: dict[str, Any]) -> TicketRecord:
    """Dựng lại `TicketRecord` từ output của `record_to_json` (chạy lại validator của mọi model).

    Raises:
        pydantic.ValidationError: Dữ liệu không còn khớp schema hiện tại.
    """
    return _RECORD.validate_python(_decode(data))


def _readable(ticket_id: str, data: Any, build: Callable[[Any], T] = record_from_json) -> T | None:
    """Dựng record (hoặc phần của nó) cho danh sách; dòng không còn đọc được → log `ticket_id`, trả `None`."""
    try:
        return build(data)
    # ValidationError là ValueError; tag hỏng: date sai → ValueError, Decimal sai → ArithmeticError.
    # Chỉ log tên lỗi: message của ValidationError chứa giá trị input (nội dung ticket).
    except (ValueError, TypeError, ArithmeticError) as exc:
        logger.warning("skip unreadable ticket id=%s error=%s", ticket_id, type(exc).__name__)
        return None


def create_ticket_engine(url: str) -> Engine:
    """Tạo engine cho ticket store, mặc định driver psycopg2 (driver duy nhất trong requirements).

    URL không ghi driver (`postgresql://...`) thì SQLAlchemy tự chọn psycopg 3 → thiếu module.
    URL đã ghi driver (`postgresql+psycopg2://...`) thì giữ nguyên.
    """
    parsed = make_url(url)
    if parsed.drivername == "postgresql":
        parsed = parsed.set(drivername="postgresql+psycopg2")
    return create_engine(parsed, pool_pre_ping=True)


def _create_table(engine: Engine, table: str, columns: str) -> None:
    """Tạo bảng nếu chưa có, an toàn khi nhiều request / process cùng tạo lúc DB còn trống.

    Riêng `CREATE TABLE IF NOT EXISTS` thì không: 2 bên cùng thấy "chưa có" → 1 bên lỗi UniqueViolation (500 cho người
    dùng). Khoá advisory theo tên bảng, tự nhả khi hết transaction.
    """
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:table))"), {"table": table})
        connection.execute(text(f"CREATE TABLE IF NOT EXISTS {table} ({columns})"))


class PostgresTicketRepository:
    """`TicketRepository` trên Postgres: 1 dòng / ticket, toàn bộ record ở cột `data` JSONB.

    `seq` (bigserial) giữ thứ tự tạo: upsert không đụng `seq` → `list_newest_first` ổn định
    dù `created_at` của 2 ticket trùng nhau. `created_by`, `status`, `created_at` tách cột riêng
    để sau này lọc / index được mà không cần đọc JSON.

    Args:
        url: SQLAlchemy URL, vd `postgresql://user:pass@host:5432/app`.
        engine: Engine có sẵn (test truyền vào); có thì bỏ qua `url`.
        table: Tên bảng; chỉ chữ thường / số / `_` vì được ghép vào SQL.

    Raises:
        ValueError: Tên bảng không hợp lệ, hoặc thiếu cả `url` lẫn `engine`.
    """

    def __init__(self, url: str | None = None, *, engine: Engine | None = None, table: str = "tickets"):
        if not _TABLE_NAME.fullmatch(table):
            raise ValueError(f"Tên bảng không hợp lệ: {table!r}")
        if engine is None and not url:
            raise ValueError("Cần url hoặc engine")
        self._engine = engine if engine is not None else create_ticket_engine(url)
        self._table = table
        # kind → ticket_id → (phiên bản, JSON đã viết; None = dòng hỏng). Nhớ bytes chứ không nhớ record: nghìn record sống
        # lâu làm mỗi lượt dọn rác của Python đứng cả process ~150 ms.
        self._written: defaultdict[str, dict[str, tuple[str, bytes | None]]] = defaultdict(dict)
        self._writing = Lock()
        _create_table(self._engine, table, """
            ticket_id  text PRIMARY KEY,
            seq        bigserial NOT NULL,
            created_by text NOT NULL,
            status     text NOT NULL,
            created_at timestamptz NOT NULL,
            data       jsonb NOT NULL
        """)

    def get(self, ticket_id: str) -> TicketRecord | None:
        """Trả record theo `ticket_id`, `None` nếu không có."""
        with self._engine.connect() as connection:
            data = connection.execute(
                text(f"SELECT data FROM {self._table} WHERE ticket_id = :ticket_id"), {"ticket_id": ticket_id}
            ).scalar_one_or_none()
        return None if data is None else record_from_json(data)

    def list_newest_first(self) -> list[TicketRecord]:
        """Trả mọi record đọc được theo `seq` giảm dần (ticket tạo sau đứng trước).

        Dòng không dựng lại được (vd ticket cũ lệch schema hiện tại) bị bỏ qua + log `ticket_id`,
        để 1 ticket hỏng không làm sập cả hàng đợi `GET /tickets`. `get` theo id vẫn raise.
        """
        with self._engine.connect() as connection:
            rows = connection.execute(text(f"SELECT ticket_id, data FROM {self._table} ORDER BY seq DESC")).all()
        records = (_readable(ticket_id, data) for ticket_id, data in rows)
        return [record for record in records if record is not None]

    def list_written(
        self, kind: str, write: Callable[[TicketRecord], bytes], *, created_by: str | None = None, status: str | None = None
    ) -> list[bytes]:
        """Như `list_newest_first` rồi `write` từng record, nhưng chỉ đọc và viết lại dòng đã đổi từ lần trước.

        Web hỏi danh sách 3 giây một lần và gần như lần nào cũng y như lần trước.
        """
        written = self._written[kind]
        # Khoá: 2 lượt cùng lúc thì lượt sau chờ rồi dùng luôn những gì lượt trước vừa viết.
        # REPEATABLE READ: cả 2 câu SELECT thấy cùng 1 thời điểm, nên dòng vừa đổi trạng thái không lọt sai bộ lọc.
        with self._writing, self._engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            versions = connection.execute(
                text(f"""
                    SELECT ticket_id, {_VERSION} FROM {self._table}
                    WHERE created_by = COALESCE(:created_by, created_by) AND status = COALESCE(:status, status)
                    ORDER BY seq DESC
                """),
                {"created_by": created_by, "status": status},
            ).all()
            changed = [ticket_id for ticket_id, version in versions if written.get(ticket_id, ("",))[0] != version]
            for start in range(0, len(changed), _READ_AT_ONCE):
                rows = connection.execute(
                    text(f"SELECT ticket_id, {_VERSION}, data::text FROM {self._table} WHERE ticket_id = ANY(:some)"),
                    {"some": changed[start:start + _READ_AT_ONCE]},
                )
                for ticket_id, version, data in rows.all():
                    record = _readable(ticket_id, json.loads(data))
                    written[ticket_id] = (version, None if record is None else write(record))
            answers = [written[ticket_id][1] for ticket_id, _ in versions]
        return [answer for answer in answers if answer is not None]

    def asked(self, created_by: str, statuses: Sequence[str]) -> list[tuple[Ticket, list[str]]]:
        """Trả (ticket, các câu trả lời) của 1 Manager, ticket tạo sau đứng trước; phần còn lại của dòng nằm yên trong DB."""
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(f"""
                    SELECT ticket_id, data->'ticket', data->'clarifications' FROM {self._table}
                    WHERE created_by = :created_by AND status = ANY(:statuses)
                    ORDER BY seq DESC
                """),
                {"created_by": created_by, "statuses": list(statuses)},
            ).all()
        tickets = ((_readable(ticket_id, ticket, lambda data: Ticket.model_validate(_decode(data))), said) for ticket_id, ticket, said in rows)
        return [(ticket, said or []) for ticket, said in tickets if ticket is not None]

    def readable(self, ticket_id: str) -> TicketRecord | None:
        """Như `get`, nhưng ticket lệch schema hiện tại cũng là `None` thay vì raise."""
        with self._engine.connect() as connection:
            data = connection.execute(
                text(f"SELECT data FROM {self._table} WHERE ticket_id = :ticket_id"), {"ticket_id": ticket_id}
            ).scalar_one_or_none()
        return None if data is None else _readable(ticket_id, data)

    def save(self, record: TicketRecord) -> None:
        """Upsert theo `ticket_id`; ticket đã có thì giữ nguyên `seq` (thứ tự tạo)."""
        ticket = record.ticket
        with self._engine.begin() as connection:
            connection.execute(
                text(f"""
                    INSERT INTO {self._table} (ticket_id, created_by, status, created_at, data)
                    VALUES (:ticket_id, :created_by, :status, :created_at, CAST(:data AS jsonb))
                    ON CONFLICT (ticket_id) DO UPDATE SET
                        created_by = EXCLUDED.created_by,
                        status = EXCLUDED.status,
                        created_at = EXCLUDED.created_at,
                        data = EXCLUDED.data
                """),
                {
                    "ticket_id": ticket.ticket_id,
                    "created_by": ticket.created_by,
                    "status": ticket.status,
                    "created_at": ticket.created_at,
                    "data": json.dumps(record_to_json(record), ensure_ascii=False),
                },
            )

    def delete(self, ticket_id: str) -> None:
        """Xoá hẳn dòng của ticket; không có thì thôi."""
        with self._engine.begin() as connection:
            connection.execute(text(f"DELETE FROM {self._table} WHERE ticket_id = :ticket_id"), {"ticket_id": ticket_id})
        with self._writing:
            for written in self._written.values():
                written.pop(ticket_id, None)


class PostgresFrameStore:
    """`FrameStore` trên Postgres: khung câu sống qua redeploy, để tháng sau hỏi lại vẫn không phải gọi LLM.

    Chỉ lưu khung đã băm + câu trả lời của LLM, không lưu chữ của câu hỏi.

    Args:
        url: SQLAlchemy URL, vd `postgresql://user:pass@host:5432/app`.
        engine: Engine có sẵn (test truyền vào); có thì bỏ qua `url`.
        table: Tên bảng; chỉ chữ thường / số / `_` vì được ghép vào SQL.

    Raises:
        ValueError: Tên bảng không hợp lệ, hoặc thiếu cả `url` lẫn `engine`.
    """

    def __init__(self, url: str | None = None, *, engine: Engine | None = None, table: str = "question_frames"):
        if not _TABLE_NAME.fullmatch(table):
            raise ValueError(f"Tên bảng không hợp lệ: {table!r}")
        if engine is None and not url:
            raise ValueError("Cần url hoặc engine")
        self._engine = engine if engine is not None else create_ticket_engine(url)
        self._table = table
        _create_table(self._engine, table, """
            frame      text NOT NULL,
            version    text NOT NULL,
            answer     text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (frame, version)
        """)

    def get(self, frame: str, version: str) -> str | None:
        """Trả câu trả lời đã nhớ, `None` nếu chưa có."""
        with self._engine.connect() as connection:
            return connection.execute(
                text(f"SELECT answer FROM {self._table} WHERE frame = :frame AND version = :version"),
                {"frame": frame, "version": version},
            ).scalar_one_or_none()

    def put(self, frame: str, version: str, answer: str) -> None:
        """Ghi câu trả lời của khung (ghi đè bản cũ cùng phiên bản)."""
        with self._engine.begin() as connection:
            connection.execute(
                text(f"""
                    INSERT INTO {self._table} (frame, version, answer) VALUES (:frame, :version, :answer)
                    ON CONFLICT (frame, version) DO UPDATE SET answer = EXCLUDED.answer, created_at = now()
                """),
                {"frame": frame, "version": version, "answer": answer},
            )

    def forget(self, frame: str) -> None:
        """Xoá khung ở mọi phiên bản."""
        with self._engine.begin() as connection:
            connection.execute(text(f"DELETE FROM {self._table} WHERE frame = :frame"), {"frame": frame})


class PostgresLLMUsageStore:
    """`LLMUsageStore` trên Postgres: 1 dòng / ngày, nhiều instance và restart dùng chung bộ đếm.

    Trừ lượt bằng 1 câu upsert atomic: Postgres khóa dòng của ngày khi `ON CONFLICT`, nên 2 request
    đồng thời không thể cùng vượt `cap` (không có bước đọc rồi ghi tách rời).

    Args:
        url: SQLAlchemy URL, vd `postgresql://user:pass@host:5432/app`.
        engine: Engine có sẵn (test truyền vào); có thì bỏ qua `url`.
        table: Tên bảng; chỉ chữ thường / số / `_` vì được ghép vào SQL.

    Raises:
        ValueError: Tên bảng không hợp lệ, hoặc thiếu cả `url` lẫn `engine`.
    """

    def __init__(self, url: str | None = None, *, engine: Engine | None = None, table: str = "llm_daily_usage"):
        if not _TABLE_NAME.fullmatch(table):
            raise ValueError(f"Tên bảng không hợp lệ: {table!r}")
        if engine is None and not url:
            raise ValueError("Cần url hoặc engine")
        self._engine = engine if engine is not None else create_ticket_engine(url)
        self._table = table
        _create_table(self._engine, table, "day date PRIMARY KEY, used int NOT NULL")

    def consume(self, day: date, cap: int) -> int:
        """Trừ 1 lượt của `day` nếu `used < cap`, trả `used` sau khi trừ.

        Raises:
            LLMBudgetExceededError: Đã dùng đủ `cap` lượt (hoặc `cap <= 0`); không trừ thêm.
        """
        if cap <= 0:
            raise LLMBudgetExceededError(f"llm_daily_cap_reached:{cap}")
        with self._engine.begin() as connection:
            used = connection.execute(
                text(f"""
                    INSERT INTO {self._table} (day, used) VALUES (:day, 1)
                    ON CONFLICT (day) DO UPDATE SET used = {self._table}.used + 1
                    WHERE {self._table}.used < :cap
                    RETURNING used
                """),
                {"day": day, "cap": cap},
            ).scalar_one_or_none()
        if used is None:
            raise LLMBudgetExceededError(f"llm_daily_cap_reached:{cap}")
        return used

    def used(self, day: date) -> int:
        """Trả số lượt đã dùng của `day`, 0 nếu chưa có dòng."""
        with self._engine.connect() as connection:
            used = connection.execute(
                text(f"SELECT used FROM {self._table} WHERE day = :day"), {"day": day}
            ).scalar_one_or_none()
        return used or 0


class PostgresLLMSpendStore:
    """`SpendStore` trên Postgres: 1 dòng / ngày = tổng $ + mốc cảnh báo cao nhất đã báo.

    Câu upsert khoá dòng của ngày tới hết transaction, nên mọi instance cộng chung 1 tổng và mỗi mốc chỉ 1 lời gọi thấy
    là "vừa vượt".

    Args:
        url: SQLAlchemy URL, vd `postgresql://user:pass@host:5432/app`.
        engine: Engine có sẵn (test truyền vào); có thì bỏ qua `url`.
        table: Tên bảng; chỉ chữ thường / số / `_` vì được ghép vào SQL.

    Raises:
        ValueError: Tên bảng không hợp lệ, hoặc thiếu cả `url` lẫn `engine`.
    """

    def __init__(self, url: str | None = None, *, engine: Engine | None = None, table: str = "llm_daily_spend"):
        if not _TABLE_NAME.fullmatch(table):
            raise ValueError(f"Tên bảng không hợp lệ: {table!r}")
        if engine is None and not url:
            raise ValueError("Cần url hoặc engine")
        self._engine = engine if engine is not None else create_ticket_engine(url)
        self._table = table
        _create_table(self._engine, table, "day date PRIMARY KEY, usd double precision NOT NULL, alerted double precision NOT NULL")

    def add(self, day: date, usd: float, marks: tuple[float, ...]) -> tuple[float, float]:
        """Cộng `usd` vào `day`; trả tổng mới và mốc ($) cao nhất đã báo TRƯỚC lời gọi này."""
        with self._engine.begin() as connection:
            total, alerted = connection.execute(
                text(f"""
                    INSERT INTO {self._table} (day, usd, alerted) VALUES (:day, :usd, 0)
                    ON CONFLICT (day) DO UPDATE SET usd = {self._table}.usd + :usd
                    RETURNING usd, alerted
                """),
                {"day": day, "usd": usd},
            ).one()
            if (reached := highest_reached(total, marks, alerted)) > alerted:
                connection.execute(text(f"UPDATE {self._table} SET alerted = :reached WHERE day = :day"), {"reached": reached, "day": day})
        return total, alerted

    def usd(self, day: date) -> float:
        """Trả tổng $ của `day`, 0 nếu chưa có dòng."""
        with self._engine.connect() as connection:
            total = connection.execute(text(f"SELECT usd FROM {self._table} WHERE day = :day"), {"day": day}).scalar_one_or_none()
        return total or 0.0
