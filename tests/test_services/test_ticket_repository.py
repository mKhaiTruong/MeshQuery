"""TicketRecord ↔ JSON (không cần DB) và PostgresTicketRepository trên Postgres thật (skip khi không có DB)."""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier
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
from src.services.llm import LLMBudgetExceededError, LLMDailyBudget
from src.services.llm_cost import DailySpend
from src.services.pipeline_monitor import MONITOR
from src.services.ticket_repository import (
    PostgresFrameStore,
    PostgresLLMSpendStore,
    PostgresLLMUsageStore,
    PostgresTicketRepository,
    create_ticket_engine,
    record_from_json,
    record_to_json,
)
from tests.test_services.ticket_support import (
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


def test_llm_usage_store_cap_zero_blocks_without_sql():
    """Kiểm tra cap = 0 chặn ngay, không mở connection nào (chỉ CREATE TABLE lúc khởi tạo)."""
    engine = MagicMock()
    store = PostgresLLMUsageStore(engine=engine)
    engine.reset_mock()

    with pytest.raises(LLMBudgetExceededError, match="llm_daily_cap_reached:0"):
        store.consume(date(2026, 11, 28), 0)
    engine.begin.assert_not_called()
    engine.connect.assert_not_called()


def test_llm_usage_store_rejects_unsafe_table_name_before_touching_db():
    """Kiểm tra tên bảng ghép vào SQL chỉ nhận identifier an toàn; engine không bị gọi."""
    engine = Mock()
    with pytest.raises(ValueError, match="Tên bảng"):
        PostgresLLMUsageStore(engine=engine, table="llm; DROP TABLE x")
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


def test_delete_binds_ticket_id_in_its_own_transaction():
    engine = MagicMock()
    PostgresTicketRepository(engine=engine, table="tickets_x").delete("t_1'; DROP TABLE tickets_x; --")
    statement, params = engine.begin.return_value.__enter__.return_value.execute.call_args.args
    assert str(statement) == "DELETE FROM tickets_x WHERE ticket_id = :ticket_id"
    assert params == {"ticket_id": "t_1'; DROP TABLE tickets_x; --"}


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


def test_postgres_first_requests_can_create_the_table_together(pg_engine, pg_table):
    """DB trống, nhiều request đầu tiên tới cùng lúc: từng có 1 request lỗi UniqueViolation → 500."""
    for connection in [pg_engine.connect() for _ in range(5)]:  # mở sẵn kết nối, nếu không các luồng lệch nhau
        connection.close()
    for _ in range(10):
        together = Barrier(5)

        def create(barrier=together):
            barrier.wait()
            PostgresTicketRepository(engine=pg_engine, table=pg_table)

        with ThreadPoolExecutor(5) as pool:
            for job in [pool.submit(create) for _ in range(5)]:
                job.result()
        with pg_engine.begin() as connection:
            connection.execute(text(f"DROP TABLE {pg_table}"))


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
    me = first.ticket.created_by
    assert restarted.asked(me, ("published", "rejected")) == [(second.ticket, second.clarifications), (updated.ticket, ["Tháng 10/2026"])]
    assert restarted.asked(me, ("published",)) == [(updated.ticket, ["Tháng 10/2026"])]
    assert restarted.asked("mgr_khac", ("published",)) == []
    assert restarted.readable(first.ticket.ticket_id) == updated
    assert restarted.readable("khong-co") is None
    with pg_engine.connect() as connection:
        status = connection.execute(
            text(f"SELECT status FROM {pg_table} WHERE ticket_id = :id"), {"id": second.ticket.ticket_id}
        ).scalar_one()
    assert status == "rejected"

    repo.delete(first.ticket.ticket_id)
    repo.delete("khong-co")  # không có thì thôi
    assert restarted.list_newest_first() == [second]


async def test_postgres_list_writes_only_the_rows_that_changed(pg_engine, pg_table):
    """Web hỏi danh sách 3 giây một lần: dòng không đổi thì không viết lại, dòng instance khác sửa / xoá thì vẫn thấy."""
    here, elsewhere = (PostgresTicketRepository(engine=pg_engine, table=pg_table) for _ in range(2))
    first, second = await _published_record(), await _rejected_record()
    here.save(first)
    here.save(second)
    written = []

    def write(record):
        written.append(record)
        return f"{record.ticket.status} {len(record.clarifications)}".encode()

    assert here.list_written("a", write) == here.list_written("a", write) == [b"rejected 0", b"published 0"]
    assert len(written) == 2
    assert here.list_written("a", write, status="published") == [b"published 0"]
    assert here.list_written("a", write, created_by="người khác") == []
    assert len(written) == 2
    here.list_written("b", write)
    assert len(written) == 4, "cách viết khác thì không được dùng chung"

    elsewhere.save(replace(first, clarifications=["Tháng 10/2026"]))
    assert here.list_written("a", write) == [b"rejected 0", b"published 1"]
    assert len(written) == 5
    elsewhere.delete(second.ticket.ticket_id)
    assert here.list_written("a", write) == [b"published 1"]
    here.delete(first.ticket.ticket_id)
    assert here.list_written("a", write) == []
    assert first.ticket.ticket_id not in here._written["a"], "ticket Manager đã xoá không được nằm lại trong RAM"


async def test_postgres_unreadable_row_is_skipped_and_logged_once(pg_engine, pg_table, caplog):
    repo = PostgresTicketRepository(engine=pg_engine, table=pg_table)
    good = await _published_record()
    repo.save(good)
    with pg_engine.begin() as connection:
        connection.execute(text(f"INSERT INTO {pg_table} (ticket_id, created_by, status, created_at, data) VALUES ('t_old', 'm', 'x', now(), '{{}}')"))
    with caplog.at_level(logging.WARNING, logger="ai20k.tickets"):
        for _ in range(3):
            assert repo.list_written("a", lambda record: record.ticket.ticket_id.encode()) == [good.ticket.ticket_id.encode()]
    assert caplog.text.count("t_old") == 1


# ----- LLM daily budget trên Postgres thật (skip khi không có DB) -----

DAY = date(2026, 11, 28)


@pytest.fixture
def llm_table(pg_engine):
    # Bảng riêng mỗi test → không đụng `llm_daily_usage` thật, xóa sạch sau khi chạy.
    table = f"llm_usage_test_{uuid4().hex[:12]}"
    yield table
    with pg_engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS {table}"))


def test_postgres_llm_budget_consumes_until_cap_then_blocks(pg_engine, llm_table):
    """Kiểm tra còn lượt thì trừ (used tăng 1, 2), hết lượt thì raise và used giữ nguyên ở cap."""
    store = PostgresLLMUsageStore(engine=pg_engine, table=llm_table)
    budget = LLMDailyBudget(2, today=lambda: DAY, store=store)

    budget.consume()
    assert budget.used == 1
    budget.consume()
    assert budget.used == 2
    with pytest.raises(LLMBudgetExceededError, match="llm_daily_cap_reached:2"):
        budget.consume()
    assert store.used(DAY) == 2  # câu UPDATE bị WHERE chặn → không trừ quá cap


def test_postgres_llm_budget_new_day_starts_from_zero(pg_engine, llm_table):
    """Kiểm tra sang ngày mới là dòng mới: hôm qua hết lượt không ảnh hưởng hôm nay."""
    today = DAY
    store = PostgresLLMUsageStore(engine=pg_engine, table=llm_table)
    budget = LLMDailyBudget(1, today=lambda: today, store=store)

    budget.consume()
    with pytest.raises(LLMBudgetExceededError):
        budget.consume()
    today = DAY + timedelta(days=1)
    budget.consume()
    assert (store.used(DAY), store.used(DAY + timedelta(days=1))) == (1, 1)


def test_postgres_llm_budget_survives_restart(pg_engine, llm_table):
    """Kiểm tra instance mới (redeploy) đọc tiếp số cũ thay vì về 0, và vẫn chặn khi đủ cap."""
    first = LLMDailyBudget(2, today=lambda: DAY, store=PostgresLLMUsageStore(engine=pg_engine, table=llm_table))
    first.consume()

    restarted_store = PostgresLLMUsageStore(engine=pg_engine, table=llm_table)  # CREATE TABLE IF NOT EXISTS lần 2
    restarted = LLMDailyBudget(2, today=lambda: DAY, store=restarted_store)
    assert restarted.used == 1
    restarted.consume()
    with pytest.raises(LLMBudgetExceededError):
        restarted.consume()
    assert restarted_store.used(DAY) == 2


# ----- Tiền LLM / ngày trên Postgres thật (skip khi không có DB) -----

MILLION_IN = {"input_tokens": 1_000_000, "output_tokens": 0}  # gpt-4o-mini: $0.15


@pytest.fixture
def spend_marks(monkeypatch):
    """Đếm mốc cảnh báo ghi vào MONITOR trong test này."""
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "1")
    MONITOR.reset()
    yield lambda: dict(MONITOR.snapshot().get("llm_spend", {}))
    MONITOR.reset()


def test_spend_store_rejects_unsafe_table_name_before_touching_db():
    engine = Mock()
    with pytest.raises(ValueError, match="Tên bảng"):
        PostgresLLMSpendStore(engine=engine, table="spend; DROP TABLE x")
    engine.begin.assert_not_called()


def test_postgres_spend_survives_restart_and_alerts_each_mark_once(pg_engine, llm_table, spend_marks):
    """Restart giữa ngày: tổng giữ nguyên, mốc 80% đã báo thì không báo lại, mốc 100% vẫn báo; ngày mới về 0."""
    day = [DAY]

    def restarted():
        return DailySpend(today=lambda: day[0], store=PostgresLLMSpendStore(engine=pg_engine, table=llm_table))

    for expected in (0.15, 0.30, 0.45, 0.60, 0.75):
        spend = restarted()  # mỗi lời gọi là 1 process mới
        spend.add("gpt-4o-mini", MILLION_IN)
        assert spend.usd == pytest.approx(expected)
    assert spend_marks() == {}
    restarted().add("gpt-4o-mini", MILLION_IN)  # $0.90
    assert spend_marks() == {"80pct": 1}
    for _ in range(3):
        restarted().add("gpt-4o-mini", MILLION_IN)
    assert spend_marks() == {"80pct": 1, "100pct": 1}
    day[0] = DAY + timedelta(days=1)
    assert restarted().usd == 0


def test_postgres_spend_of_parallel_instances_adds_up(pg_engine, llm_table, spend_marks):
    """8 instance cùng ghi 40 lời gọi: không mất đồng nào, mỗi mốc vẫn chỉ báo 1 lần."""
    PostgresLLMSpendStore(engine=pg_engine, table=llm_table)
    instances = [DailySpend(today=lambda: DAY, store=PostgresLLMSpendStore(engine=pg_engine, table=llm_table)) for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        for job in [pool.submit(instances[i % 8].add, "gpt-4o-mini", MILLION_IN) for i in range(40)]:
            job.result()
    assert instances[0].usd == pytest.approx(40 * 0.15)
    assert spend_marks() == {"80pct": 1, "100pct": 1}


# ----- Khung câu đã nhớ trên Postgres thật (skip khi không có DB) -----


def test_frame_store_rejects_unsafe_table_name_before_touching_db():
    engine = Mock()
    with pytest.raises(ValueError, match="Tên bảng"):
        PostgresFrameStore(engine=engine, table="frames; DROP TABLE x")
    engine.begin.assert_not_called()


def test_postgres_frame_store_survives_restart_and_forgets_every_version(pg_engine):
    table = f"frames_test_{uuid4().hex[:12]}"
    try:
        store = PostgresFrameStore(engine=pg_engine, table=table)
        assert store.get("f", "v1") is None
        store.put("f", "v1", '{"a": 1}')
        store.put("f", "v1", '{"a": 2}')  # ghi đè
        store.put("f", "v2", '{"a": 3}')
        store.put("other", "v1", '{"a": 4}')
        restarted = PostgresFrameStore(engine=pg_engine, table=table)
        assert (restarted.get("f", "v1"), restarted.get("f", "v2")) == ('{"a": 2}', '{"a": 3}')
        restarted.forget("f")
        assert store.get("f", "v1") is store.get("f", "v2") is None
        assert store.get("other", "v1") == '{"a": 4}'
    finally:
        with pg_engine.begin() as connection:
            connection.execute(text(f"DROP TABLE IF EXISTS {table}"))


async def test_asked_and_readable_skip_a_row_from_an_older_schema(caplog):
    """Ticket cũ lệch schema không được làm hỏng câu hỏi mới của Manager đó: bỏ qua, chỉ log ticket_id."""
    good = await _published_record()
    ticket = record_to_json(good)["ticket"]
    engine = MagicMock()
    execute = engine.connect.return_value.__enter__.return_value.execute
    execute.return_value.all.return_value = [("t_old", {"ticket_id": "t_old", "status": "trang_thai_cu"}, None), ("t_new", ticket, ["Tháng 10/2026"]), ("t_none", ticket, None)]
    repo = PostgresTicketRepository(engine=engine)
    with caplog.at_level(logging.WARNING, logger="ai20k.tickets"):
        assert repo.asked("mgr_01", ("published",)) == [(good.ticket, ["Tháng 10/2026"]), (good.ticket, [])]
        execute.return_value.scalar_one_or_none.return_value = {"ticket": {"ticket_id": "t_old", "status": "trang_thai_cu"}}
        assert repo.readable("t_old") is None
    assert "t_old" in caplog.text and "trang_thai_cu" not in caplog.text
    execute.return_value.scalar_one_or_none.return_value = record_to_json(good)
    assert repo.readable("t_new") == good
    execute.return_value.scalar_one_or_none.return_value = None
    assert repo.readable("t_gone") is None
