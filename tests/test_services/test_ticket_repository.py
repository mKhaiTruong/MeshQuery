"""TicketRecord ↔ JSON (không cần DB) và PostgresTicketRepository trên Postgres thật (skip khi không có DB)."""

import json
import logging
import os
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.agents.plan_builder import PlanBuildResult
from src.config import Settings
from src.models.schemas import PlanDecision, PlannerStatus, TicketCreate
from src.services.db_connectors import QueryResult
from src.services.ticket_repository import (
    PostgresTicketRepository,
    create_ticket_engine,
    record_from_json,
    record_to_json,
)
from tests.test_services.test_ticket_service import (
    ANA,
    APPROVE,
    MGR,
    PUBLISH,
    QUESTION,
    REVISE,
    FakeConnector,
    _plan,
    _service,
    needs_clarification,
    ready,
)

# Bindings như plan_builder sinh ra thật: ngày là `date`, không phải str.
DATE_BINDINGS = {
    "q_mkt_1": {"grain": "month", "period_start": date(2026, 10, 1), "period_end": date(2026, 11, 1),
                "channels": None, "exclude_channels": ["facebook"]},
    "q_sales_1": {"grain": "month", "period_start": date(2026, 10, 1), "period_end": date(2026, 11, 1),
                  "as_of_date": date(2026, 12, 5)},
}


def _decimal_connector():
    # SUM(...) trên Postgres trả Decimal → DomainResult.rows chứa Decimal.
    mkt = [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": Decimal("100.50"), "attributed_revenue": Decimal("650")}]
    sales = [{"period": "2026-10", "campaign_id": "tt_3007", "reconciled_revenue": Decimal("260.25")}]
    return FakeConnector({
        "marketing": QueryResult("marketing", ["period", "campaign_id", "ad_spend", "attributed_revenue"], mkt, 1, 1.0),
        "sales": QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], sales, 1, 1.0),
    })


async def _published_record():
    """Record đủ field: plan approved, bindings có date, domain_results có Decimal, draft + published report."""
    service = _service(PlanBuildResult(status=PlannerStatus.READY, plan=_plan(), bindings=DATE_BINDINGS))
    record = await service.create(TicketCreate(question=QUESTION, period_hint="2026-10"), MGR)
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, _decimal_connector())
    return await service.decide_report(record.ticket.ticket_id, PUBLISH, ANA)


async def _rejected_record():
    """Record có plan_history (đã revise 1 lần) và feedback reject."""
    service = _service(ready(), ready(revision=2))
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    await service.decide_plan(record.ticket.ticket_id, REVISE, ANA, FakeConnector())
    reject = PlanDecision(action="reject", revision=2, feedback="Không cần nữa")
    return await service.decide_plan(record.ticket.ticket_id, reject, ANA, FakeConnector())


async def _clarification_record():
    """Record chưa có plan, chỉ có error + suggestions."""
    return await _service(needs_clarification()).create(TicketCreate(question=QUESTION), MGR)


# ----- JSON round-trip (không cần DB) -----


@pytest.mark.parametrize("build", [_published_record, _rejected_record, _clarification_record])
async def test_record_round_trips_through_json(build):
    """Kiểm tra record → JSON string → record ra đúng bằng record gốc (mọi field, mọi trạng thái)."""
    record = await build()
    restored = record_from_json(json.loads(json.dumps(record_to_json(record))))
    assert restored == record


async def test_old_record_without_metric_or_trend_table_still_loads():
    """Kiểm tra ticket lưu trước khi có MetricTable / TrendTable (thiếu 2 key) vẫn đọc được, 2 field = None."""
    data = record_to_json(await _published_record())
    for key in ("metric_table", "trend_table"):
        del data["published_report"][key]
        del data["draft_report"]["evidence"][key]

    record = record_from_json(data)
    assert (record.published_report.metric_table, record.published_report.trend_table) == (None, None)
    assert (record.draft_report.evidence.metric_table, record.draft_report.evidence.trend_table) == (None, None)


async def test_round_trip_keeps_date_bindings_and_decimal_rows():
    """Kiểm tra date trong bindings và Decimal trong DomainResult.rows đọc lại đúng kiểu, không thành str."""
    restored = record_from_json(json.loads(json.dumps(record_to_json(await _published_record()))))
    assert restored.bindings == DATE_BINDINGS
    assert type(restored.bindings["q_sales_1"]["as_of_date"]) is date
    assert restored.domain_results[0].rows == [["2026-10", "tt_3007", Decimal("100.50"), Decimal("650")]]
    assert type(restored.draft_report.evidence.domain_results[1].rows[0][2]) is Decimal
    assert restored.ticket.created_at.tzinfo is not None
    assert restored.published_report.published_at == restored.ticket.updated_at


def test_rejects_unsafe_table_name_before_touching_db():
    """Kiểm tra tên bảng bị ghép vào SQL nên chỉ nhận identifier an toàn; engine không bị gọi."""
    engine = Mock()
    with pytest.raises(ValueError):
        PostgresTicketRepository(engine=engine, table="tickets; DROP TABLE x")
    engine.begin.assert_not_called()




@pytest.mark.parametrize(
    ("url", "driver"),
    [
        ("postgresql://u:p@127.0.0.1:5435/tickets", "postgresql+psycopg2"),
        ("postgresql+psycopg2://u:p@127.0.0.1:5435/tickets", "postgresql+psycopg2"),
    ],
)
def test_ticket_engine_defaults_to_psycopg2(url, driver):
    """Kiểm tra URL không ghi driver được gắn psycopg2 (driver có trong requirements), URL đã ghi driver giữ nguyên."""
    engine = create_ticket_engine(url)
    assert engine.url.drivername == driver
    engine.dispose()


async def test_list_skips_unreadable_row_but_get_still_raises(caplog):
    """Kiểm tra 1 ticket lệch schema bị bỏ khỏi list (log ticket_id, không log nội dung) còn get theo id vẫn raise."""
    good = await _published_record()
    broken = record_to_json(good) | {"ticket": {"ticket_id": "t_old", "status": "trang_thai_cu"}}
    # Engine giả: không cần Postgres; connect() trả lần lượt kết quả SELECT của list rồi get.
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.all.return_value = [("t_old", broken), (good.ticket.ticket_id, record_to_json(good))]
    connection.execute.return_value.scalar_one_or_none.return_value = broken
    repo = PostgresTicketRepository(engine=engine)

    with caplog.at_level(logging.WARNING, logger="ai20k.tickets"):
        assert repo.list_newest_first() == [good]
    assert "t_old" in caplog.text
    assert "trang_thai_cu" not in caplog.text
    with pytest.raises(ValidationError):
        repo.get("t_old")

# ----- Postgres thật (skip khi không có DB) -----


@pytest.fixture
def pg_engine():
    url = os.environ.get("TICKET_DB_URL") or Settings().ticket_db_url
    if not url:
        pytest.skip("Chưa đặt TICKET_DB_URL")
    engine = create_ticket_engine(url)
    try:
        with engine.connect():
            pass
    except SQLAlchemyError:
        engine.dispose()
        pytest.skip("Không kết nối được Postgres ở TICKET_DB_URL")
    yield engine
    engine.dispose()


@pytest.fixture
def pg_table(pg_engine):
    # Bảng riêng cho mỗi test → không đụng bảng `tickets` thật, xóa sạch sau khi chạy.
    table = f"tickets_test_{uuid4().hex[:12]}"
    yield table
    with pg_engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS {table}"))


async def test_postgres_save_get_list_and_survive_restart(pg_engine, pg_table):
    """Kiểm tra upsert giữ seq (thứ tự tạo), get/list đọc lại đúng record, repo mới (redeploy) vẫn thấy dữ liệu."""
    repo = PostgresTicketRepository(engine=pg_engine, table=pg_table)
    first, second = await _published_record(), await _rejected_record()
    repo.save(first)
    repo.save(second)
    assert repo.get(first.ticket.ticket_id) == first
    assert repo.get("khong-co") is None

    # Cập nhật ticket cũ không đẩy nó lên đầu danh sách.
    updated = replace(first, clarifications=["Tháng 10/2026"])
    repo.save(updated)
    assert [r.ticket.ticket_id for r in repo.list_newest_first()] == [second.ticket.ticket_id, first.ticket.ticket_id]

    restarted = PostgresTicketRepository(engine=pg_engine, table=pg_table)  # CREATE TABLE IF NOT EXISTS lần 2
    assert restarted.list_newest_first() == [second, updated]
    with pg_engine.connect() as connection:
        status = connection.execute(
            text(f"SELECT status FROM {pg_table} WHERE ticket_id = :id"), {"id": second.ticket.ticket_id}
        ).scalar_one()
    assert status == "rejected"
