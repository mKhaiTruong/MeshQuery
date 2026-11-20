"""Unit test cho SessionStore — store HITL in-memory (src/services/session_store.py)."""

import asyncio
import dataclasses

import pytest

from src.models.schemas import QueryPlan
from src.services.session_store import (
    SessionConflictError,
    SessionNotFoundError,
    SessionStore,
)


class FakeClock:
    """Đồng hồ giả để test TTL mà không phải sleep."""

    def __init__(self, now: float = 0.0) -> None:
        """Khởi tạo đồng hồ ở thời điểm `now` (giây)."""
        self.now = now

    def __call__(self) -> float:
        """Trả thời điểm hiện tại."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Cho thời gian trôi thêm `seconds` giây."""
        self.now += seconds


def make_plan(summary: str = "Tóm tắt") -> QueryPlan:
    """Tạo QueryPlan UC03 tối thiểu hợp lệ (contract mục 6.1, SQL rút gọn).

    Args:
        summary: Câu tóm tắt, đổi để phân biệt 2 plan khác nhau.

    Returns:
        Plan `awaiting_approval` tháng 10/2026: 2 query template (marketing + sales).
    """
    return QueryPlan.model_validate(
        {
            "status": "awaiting_approval",
            "revision": 1,
            "domains": ["marketing", "sales"],
            "metrics": ["ad_spend", "attributed_revenue", "reconciled_revenue", "reported_roas", "reconciled_roas"],
            "operations": [
                {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
                {"op": "join", "args": {"on": ["period", "campaign_id"], "how": "left"}},
                {"op": "ratio", "args": {"name": "reported_roas", "num": "attributed_revenue", "den": "ad_spend"}},
                {"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}},
                {"op": "flag_roas_gap", "args": {}},
            ],
            "params": {
                "grain": "month",
                "period_start": "2026-10-01",
                "period_end": "2026-11-01",
                "attribution": "linear",
                "low_ratio": 0.7,
                "currency": "VND",
            },
            "summary": summary,
            "queries": [
                {
                    "query_id": "q_mkt_1",
                    "domain": "marketing",
                    "period": "2026-10",
                    "source": "postgres",
                    "template_id": "mkt_spend_by_campaign",
                    "template_version": 4,
                    "kind": "template",
                    "sql": "SELECT ... FROM ad_spend",
                    "est_cost": {"rows_scanned": 12400},
                },
                {
                    "query_id": "q_sales_1",
                    "domain": "sales",
                    "period": "2026-10",
                    "source": "postgres",
                    "template_id": "sales_net_sales_by_campaign_linear",
                    "template_version": 3,
                    "kind": "template",
                    "sql": "SELECT ... FROM orders",
                    "est_cost": {"rows_scanned": 58210},
                },
            ],
        }
    )


@pytest.fixture
def clock():
    return FakeClock(now=100.0)


@pytest.fixture
def store(clock):
    return SessionStore(clock=clock)


# --- __init__ ---------------------------------------------------------------


@pytest.mark.parametrize("bad_ttl", [0, -1, -0.5])
def test_init_rejects_non_positive_ttl(bad_ttl):
    # ttl <= 0 vô nghĩa (session chết ngay) → ValueError
    with pytest.raises(ValueError, match="ttl phải > 0"):
        SessionStore(ttl=bad_ttl)


# --- create -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_returns_awaiting_record(store):
    # Tạo mới → awaiting_approval, chưa có decision, updated_at = giờ của clock
    plan = make_plan()
    record = await store.create("s1", "demo_all", plan)
    assert record.session_id == "s1"
    assert record.user == "demo_all"
    assert record.plan == plan
    assert record.status == "awaiting_approval"
    assert record.decision is None
    assert record.updated_at == 100.0


@pytest.mark.asyncio
async def test_create_conflicts_while_old_plan_awaits(store):
    # Cùng user gửi plan mới khi plan cũ còn chờ duyệt → conflict (409)
    await store.create("s1", "demo_all", make_plan())
    with pytest.raises(SessionConflictError, match="đang chờ duyệt"):
        await store.create("s1", "demo_all", make_plan("mới"))


@pytest.mark.asyncio
async def test_create_overwrites_own_decided_session(store):
    # Cùng user, session đã decided → ghi đè plan mới (hỏi tiếp cùng hội thoại)
    await store.create("s1", "demo_all", make_plan("cũ"))
    await store.decide("s1", "approve", "demo_all")
    record = await store.create("s1", "demo_all", make_plan("mới"))
    assert record.status == "awaiting_approval"
    assert record.decision is None
    assert (await store.get("s1")).plan.summary == "mới"


@pytest.mark.asyncio
@pytest.mark.parametrize("decide_first", [False, True], ids=["dang-awaiting", "da-decided"])
async def test_create_conflicts_on_other_users_session(store, decide_first):
    # User khác dùng session_id của demo_all (kể cả đã decided) → conflict, session giữ nguyên chủ
    await store.create("s1", "demo_all", make_plan("của all"))
    if decide_first:
        await store.decide("s1", "approve", "demo_all")
    with pytest.raises(SessionConflictError, match="thuộc user khác"):
        await store.create("s1", "demo_car", make_plan("của car"))
    kept = await store.get("s1")
    assert kept.user == "demo_all"
    assert kept.plan.summary == "của all"


# --- get --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_returns_stored_record(store):
    # get trả đúng record vừa create
    created = await store.create("s1", "demo_all", make_plan())
    assert await store.get("s1") == created


@pytest.mark.asyncio
async def test_get_unknown_session_raises_not_found(store):
    # session_id chưa từng tạo → not found (404)
    with pytest.raises(SessionNotFoundError):
        await store.get("khong-co")


# --- decide -----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_decide_moves_to_decided(store, clock, action):
    # approve / reject → decided, lưu đúng action, cập nhật updated_at
    await store.create("s1", "demo_all", make_plan())
    clock.advance(5)
    record = await store.decide("s1", action, "demo_all")
    assert record.status == "decided"
    assert record.decision == action
    assert record.updated_at == 105.0
    assert await store.get("s1") == record


@pytest.mark.asyncio
async def test_decide_twice_raises_conflict(store):
    # Approve lần 2 (hoặc reject sau approve) → conflict, quyết định đầu giữ nguyên
    await store.create("s1", "demo_all", make_plan())
    await store.decide("s1", "approve", "demo_all")
    with pytest.raises(SessionConflictError, match="đã được quyết định"):
        await store.decide("s1", "approve", "demo_all")
    with pytest.raises(SessionConflictError):
        await store.decide("s1", "reject", "demo_all")
    assert (await store.get("s1")).decision == "approve"


@pytest.mark.asyncio
async def test_decide_concurrent_double_approve_only_one_wins(store):
    # 2 Approve chạy đồng thời (double-click) → đúng 1 thành công, 1 conflict
    await store.create("s1", "demo_all", make_plan())
    results = await asyncio.gather(
        store.decide("s1", "approve", "demo_all"),
        store.decide("s1", "approve", "demo_all"),
        return_exceptions=True,
    )
    assert sum(isinstance(r, SessionConflictError) for r in results) == 1
    assert sum(not isinstance(r, Exception) for r in results) == 1


@pytest.mark.asyncio
async def test_decide_wrong_user_raises_not_found_and_keeps_session(store):
    # User khác decide → not found (không lộ session tồn tại); chủ session vẫn duyệt được
    await store.create("s1", "demo_all", make_plan())
    with pytest.raises(SessionNotFoundError):
        await store.decide("s1", "approve", "demo_car")
    assert (await store.get("s1")).status == "awaiting_approval"
    assert (await store.decide("s1", "approve", "demo_all")).decision == "approve"


@pytest.mark.asyncio
async def test_decide_wrong_user_on_decided_session_is_not_found_not_conflict(store):
    # Session đã decided nhưng user khác hỏi → vẫn not found, không phải conflict (tránh lộ trạng thái)
    await store.create("s1", "demo_all", make_plan())
    await store.decide("s1", "approve", "demo_all")
    with pytest.raises(SessionNotFoundError):
        await store.decide("s1", "approve", "demo_car")


@pytest.mark.asyncio
async def test_decide_unknown_session_raises_not_found(store):
    # Decide session không tồn tại → not found
    with pytest.raises(SessionNotFoundError):
        await store.decide("khong-co", "approve", "demo_all")


@pytest.mark.asyncio
async def test_decide_rejects_edit_action(store):
    # edit không được vào store (route đã chặn 501) → ValueError, session không đổi
    await store.create("s1", "demo_all", make_plan())
    with pytest.raises(ValueError, match="action không hợp lệ"):
        await store.decide("s1", "edit", "demo_all")
    assert (await store.get("s1")).status == "awaiting_approval"


# --- TTL --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ttl_session_alive_until_exact_limit(clock):
    # Đúng bằng ttl vẫn sống (so sánh `>`), qua ttl 1 chút thì hết hạn
    store = SessionStore(ttl=10, clock=clock)
    await store.create("s1", "demo_all", make_plan())
    clock.advance(10)
    assert (await store.get("s1")).session_id == "s1"
    clock.advance(0.5)
    with pytest.raises(SessionNotFoundError):
        await store.get("s1")


@pytest.mark.asyncio
async def test_ttl_expired_session_cannot_be_decided(clock):
    # Plan chờ duyệt quá ttl → decide ra not found (404)
    store = SessionStore(ttl=10, clock=clock)
    await store.create("s1", "demo_all", make_plan())
    clock.advance(11)
    with pytest.raises(SessionNotFoundError):
        await store.decide("s1", "approve", "demo_all")


@pytest.mark.asyncio
async def test_ttl_counts_from_last_update(clock):
    # TTL tính từ lần cập nhật cuối: decide làm mới updated_at nên session sống thêm
    store = SessionStore(ttl=10, clock=clock)
    await store.create("s1", "demo_all", make_plan())
    clock.advance(8)
    await store.decide("s1", "approve", "demo_all")
    clock.advance(8)  # 16s từ lúc create, nhưng chỉ 8s từ lúc decide
    assert (await store.get("s1")).decision == "approve"


@pytest.mark.asyncio
async def test_ttl_expired_session_id_can_be_reused(clock):
    # Session hết hạn coi như không còn → create lại được, kể cả bởi user khác
    store = SessionStore(ttl=10, clock=clock)
    await store.create("s1", "demo_all", make_plan())
    clock.advance(11)
    record = await store.create("s1", "demo_car", make_plan("mới"))
    assert record.user == "demo_car"
    assert record.status == "awaiting_approval"


@pytest.mark.asyncio
async def test_ttl_none_never_expires(store, clock):
    # ttl=None (mặc định) → không hết hạn dù rất lâu
    await store.create("s1", "demo_all", make_plan())
    clock.advance(10**9)
    assert (await store.get("s1")).status == "awaiting_approval"


# --- SessionRecord ----------------------------------------------------------


@pytest.mark.asyncio
async def test_record_is_frozen(store):
    # Record frozen → code ngoài store không sửa thẳng được (phải qua method có lock)
    record = await store.create("s1", "demo_all", make_plan())
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.status = "decided"
