"""The shop page through the real API: two files in, questions, numbers out, nothing of a customer kept."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import shop_routes
from src.main import app
from src.services import auth
from src.shop import reader
from src.shop.store import ShopStore

ADS = """Ngày,Mã chiến dịch,Tên chiến dịch,Chi phí,Doanh thu
2027-02-01,C1,Bình nước,1000000,2000000
2027-02-28,C2,Áo ấm,1000000,9000000
2027-03-31,C1,Bình nước,500000,4000000
"""
ORDERS = """Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng,Giảm giá,Tiền hoàn,Ngày hoàn,Chiến dịch,Người mua,Số điện thoại
D1,2027-02-02,Hoàn thành,1500000,0,,,C1,Nguyễn Bí Mật,0911222333
D2,2027-02-03,Hoàn thành,8000000,0,1000000,2027-02-20,C2,Trần Riêng Tư,0944555666
D3,2027-02-04,Đã hủy,7000000,0,,,C2,Lê Kín Đáo,0977888999
D4,2027-03-02,Hoàn thành,5000000,0,,,C1,Phạm Giấu Tên,0900111222
"""
PRIVATE = ("Bí Mật", "Riêng Tư", "Kín Đáo", "Giấu Tên", "0911222333", "0944555666", "0977888999", "0900111222")


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("SHOP_PAGE", "1")
    store = ShopStore(tmp_path / "shops")
    app.dependency_overrides[shop_routes.get_shop_store] = lambda: store
    yield tmp_path / "shops"
    app.dependency_overrides.pop(shop_routes.get_shop_store)


@pytest.fixture
def http(folder) -> TestClient:
    return TestClient(app, headers=auth.bearer_headers("shop_01"))


def send(http: TestClient, ads: str = ADS, orders: str = ORDERS) -> None:
    for kind, text in (("ads", ads), ("orders", orders)):
        assert http.post("/api/v1/shop/files", params={"kind": kind, "name": f"{kind}.csv"}, content=text.encode()).status_code == 200


def answer(http: TestClient, **choices: str) -> dict:
    """Read, answering every question from ``choices`` (last word of the key → value)."""
    body = http.post("/api/v1/shop/read", json={}).json()
    while "question" in body:
        key = body["question"]["key"]
        body = http.post("/api/v1/shop/read", json={"answer": {"key": key, "value": choices[key.rsplit(".", 1)[-1]]}}).json()
    return body


def test_two_files_become_a_page_with_the_right_numbers(http):
    send(http)
    asked = http.post("/api/v1/shop/read", json={}).json()["question"]
    assert asked["key"] == "ads0.channel"
    assert {"value": "shopee", "label": "Shopee"} in asked["options"]

    shop = answer(http, channel="shopee")["shop"]

    assert shop["months"] == ["02/2027", "03/2027"]  # the shop's own months, not the ones of the sample data
    february = {line["name"]: line for line in shop["pages"]["02/2027"]["lines"]}
    assert february["Bình nước"] == {"name": "Bình nước", "channel": "shopee", "spend": 1_000_000, "claimed": 2_000_000, "low": 1_500_000, "high": 1_500_000}
    assert february["Áo ấm"]["high"] == 7_000_000  # 8 tr − 1 tr refunded in 2027: after the snapshot day of the sample data; the cancelled order is out
    assert shop["month"] == "03/2027"  # no whole month in both files: the newest one
    assert http.get("/api/v1/shop").json()["shop"] == shop


def test_a_refund_counts_up_to_the_last_day_of_the_shop_files_and_within_30_days(http):
    send(http, orders=ORDERS.replace("2027-02-20", "2027-03-06"))  # 31 days after the order
    page = answer(http, channel="shopee")["shop"]["pages"]["02/2027"]
    assert next(line["high"] for line in page["lines"] if line["name"] == "Áo ấm") == 8_000_000


def test_nothing_of_a_customer_is_kept_or_sent_back(http, folder, caplog):
    send(http)
    body = str(answer(http, channel="shopee"))
    kept = b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())
    assert b"C1" in kept
    for word in PRIVATE:
        assert word not in body and word not in caplog.text and word.encode() not in kept
    assert reader._cells.cache_info().currsize == 0  # the raw rows left memory too


def test_a_user_sees_only_their_own_shop_and_can_delete_it(http, folder, monkeypatch):
    send(http)
    answer(http, channel="shopee")
    other = auth.AuthUser("mgr_02", "manager", frozenset(), own_data=True)
    app.dependency_overrides[shop_routes.require_manager] = lambda: other
    try:
        assert http.get("/api/v1/shop").json() == {"own": True, "shop": None}
        assert http.delete("/api/v1/shop").status_code == 204
    finally:
        app.dependency_overrides.pop(shop_routes.require_manager)
    assert http.get("/api/v1/shop").json()["shop"]
    assert http.delete("/api/v1/shop").status_code == 204
    assert http.get("/api/v1/shop").json() == {"own": True, "shop": None}
    assert list(folder.rglob("*")) == []


def test_new_files_replace_the_old_shop_only_when_they_can_be_read(http):
    send(http)
    answer(http, channel="shopee")
    send(http, orders="Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng\nD9,hôm qua,Hoàn thành,1000\n")
    http.post("/api/v1/shop/read", json={})
    stuck = http.post("/api/v1/shop/read", json={"answer": {"key": "ads0.channel", "value": "shopee"}}).json()["question"]
    assert (stuck["key"], stuck["options"]) == ("orders.day.date", [])  # nothing to choose: only another file helps
    assert http.get("/api/v1/shop").json()["shop"]["orders"] == 4


def test_only_choices_that_were_offered_are_taken(http):
    send(http)
    assert http.post("/api/v1/shop/read", json={"answer": {"key": "ads0.channel", "value": "shopee"}}).status_code == 422  # nothing asked yet
    http.post("/api/v1/shop/read", json={})
    refused = http.post("/api/v1/shop/read", json={"answer": {"key": "ads0.channel", "value": "myspace"}})
    assert (refused.status_code, refused.json()["code"]) == (422, "wrong_answer")


@pytest.mark.parametrize(("column", "real"), [("Tổng tiền hàng", 1_400_000), ("Khách phải trả", 1_450_000)])
def test_two_money_columns_that_disagree_are_settled_by_one_answer(http, column, real):
    send(http, orders="Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng,Giảm giá,Khách phải trả,Chiến dịch\nD1,2027-02-02,Hoàn thành,1500000,100000,1450000,C1\n")
    http.post("/api/v1/shop/read", json={})
    asked = http.post("/api/v1/shop/read", json={"answer": {"key": "ads0.channel", "value": "shopee"}}).json()["question"]
    assert asked["key"] == "orders.amounts"
    assert answer(http, amounts=column)["shop"]["pages"]["02/2027"]["high"] == real


def test_missing_and_broken_files_say_so(http, monkeypatch):
    assert http.post("/api/v1/shop/read", json={}).json()["code"] == "files_missing"
    assert http.post("/api/v1/shop/files", params={"kind": "ads"}, content=b"").json()["code"] == "empty_file"
    send(http, ads="hello")
    assert http.post("/api/v1/shop/read", json={}).json()["question"]["options"] == []
    send(http)
    monkeypatch.setattr(reader, "load", lambda *_: 1 / 0)
    broken = http.post("/api/v1/shop/read", json={})
    assert (broken.status_code, broken.json()["code"]) == (422, "unreadable")


def test_a_file_over_the_limit_is_refused_while_it_arrives(http, monkeypatch):
    monkeypatch.setattr(shop_routes.get_settings(), "shop_file_max_mb", 1)
    big = http.post("/api/v1/shop/files", params={"kind": "ads"}, content=b"x" * 1_000_001)
    assert (big.status_code, big.json()["code"]) == (413, "file_too_large")


def test_off_by_default_and_closed_to_analysts(folder, http, monkeypatch):
    assert http.get("/api/v1/shop", headers=auth.bearer_headers("ana_all")).status_code == 403
    monkeypatch.setenv("SHOP_PAGE", "0")
    assert http.get("/api/v1/shop").status_code == 404


def test_files_waiting_for_an_answer_are_forgotten_on_time(folder, monkeypatch):
    from src.shop import store as module

    monkeypatch.setattr(module, "DRAFT_MINUTES", 0.0005)
    store = ShopStore(folder)
    store.add_file("shop_01", "ads", "a.csv", ADS.encode())
    store._drafts["shop_01"].timer.join(5)
    assert store._drafts == {}


def test_files_of_everybody_together_have_a_limit(folder, monkeypatch):
    from src.shop import store as module

    monkeypatch.setattr(module, "MAX_HELD_BYTES", 100)
    store = ShopStore(folder)
    store.add_file("shop_01", "ads", "a.csv", b"x" * 60)
    with pytest.raises(module.ShopError, match="nhiều người") as refused:
        store.add_file("mgr_02", "ads", "b.csv", b"x" * 60)
    assert refused.value.status == 503
    store.drop_draft("shop_01")
    store.add_file("mgr_02", "ads", "b.csv", b"x" * 60)
    store.drop_draft("mgr_02")


def test_a_failed_save_leaves_the_old_shop_and_delete_also_clears_what_a_crash_left(http, folder, monkeypatch):
    from src.shop import store as module

    send(http)
    answer(http, channel="shopee")
    monkeypatch.setattr(module.leaks, "facts", lambda _: 1 / 0)
    send(http)
    assert answer(http, channel="shopee")["code"] == "not_saved"
    assert http.get("/api/v1/shop").json()["shop"]["orders"] == 4
    assert len(list(folder.iterdir())) == 1
    (folder / f"{next(folder.iterdir()).name}-half").mkdir()
    http.delete("/api/v1/shop")
    assert list(folder.iterdir()) == []


def test_the_page_opens_on_the_newest_whole_month(http):
    send(http, orders=ORDERS + "D5,2027-02-01,Hoàn thành,1000,0,,,C1,X,1\nD0,2027-01-31,Hoàn thành,1000,0,,,C1,X,1\n")
    assert answer(http, channel="shopee")["shop"]["month"] == "02/2027"  # the orders stop on 02/03


def test_only_the_newest_months_are_shown():
    from src.shop.store import _months

    months = _months(date(2024, 1, 5), date(2027, 3, 1))
    assert (len(months), months[0][0], months[-1]) == (24, date(2025, 4, 1), (date(2027, 3, 1), date(2027, 3, 1) + timedelta(days=31)))
