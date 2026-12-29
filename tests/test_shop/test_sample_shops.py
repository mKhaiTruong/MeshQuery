"""The sample shops of ``/try``: what the page shows is what the invented files say, worked out here a second way."""

import csv
import importlib.util
import io
import json
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("sample_shops", ROOT / "scripts" / "sample_shops.py")
sample_shops = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sample_shops)
SHOWN = json.loads(sample_shops.OUT.read_text(encoding="utf-8"))


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def _month(day: str) -> str:
    return f"{day[5:7]}/{day[:4]}"


@pytest.mark.parametrize("name", sample_shops.FILES)
def test_the_page_shows_what_the_reader_makes_of_the_files_today(name):
    """Red after a change in ``src/shop``: run ``python scripts/sample_shops.py`` and look at what moved."""
    assert sample_shops.read(*sample_shops.FILES[name]()) == SHOWN[name]


def test_every_number_of_the_website_shop_can_be_added_up_from_its_files():
    ads, orders = map(_rows, sample_shops.web_files())
    spend, claimed, real = defaultdict(int), defaultdict(int), defaultdict(int)
    names = {row["Mã chiến dịch"]: row["Tên chiến dịch"] for row in ads}
    for row in ads:
        spend[_month(row["Ngày"]), row["Tên chiến dịch"]] += int(row["Chi phí"])
        claimed[_month(row["Ngày"]), row["Tên chiến dịch"]] += int(row["Doanh thu"])
    for row in orders:
        if row["Trạng thái"] == "Hoàn thành":
            real[_month(row["Ngày đặt"]), names.get(row["Chiến dịch"], "")] += int(row["Tổng tiền hàng"]) - int(row["Giảm giá"]) - int(row["Tiền hoàn"] or 0)
    for month, page in SHOWN["web"]["pages"].items():
        assert {line["name"]: (line["spend"], line["claimed"], line["low"], line["high"]) for line in page["lines"]} == {
            name: (spend[month, name], claimed[month, name], real[month, name], real[month, name]) for name in names.values()
        }
        assert [other["high"] for other in page["others"]] == [real[month, ""]]


def test_the_marketplace_shop_only_says_what_its_files_can_prove():
    ads, orders = map(_rows, sample_shops.shopee_files())
    for month, page in SHOWN["shopee"]["pages"].items():
        sold = {state: sum(int(row["Tổng tiền hàng"]) - int(row["Giảm giá"]) for row in orders if row["Trạng thái đơn hàng"] == state and _month(row["Ngày đặt hàng"]) == month) for state in ("Hoàn thành", "Trả hàng")}
        assert page["level"] == "total"
        assert (page["low"], page["high"]) == (sold["Hoàn thành"], sold["Hoàn thành"] + sold["Trả hàng"])  # nobody knows how much was given back
        assert page["claimed"] == sum(int(row["Doanh thu"]) for row in ads if _month(row["Ngày"]) == month)
        assert any("chiến dịch" in said for said in page["missing"])


def test_the_sample_shows_an_ad_the_platform_praises_and_that_loses_money():
    page = SHOWN["web"]["pages"][SHOWN["web"]["month"]]
    praised = max(page["lines"], key=lambda line: line["claimed"] / line["spend"] if 0.3 * line["high"] < line["spend"] else 0)
    assert praised["claimed"] / praised["spend"] > 8
