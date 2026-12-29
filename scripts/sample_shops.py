"""Make the two sample shops of the public page ``/try``: invented files, read by the same code that reads a real shop's. $0, no LLM.

    python scripts/sample_shops.py                 → web/lib/sample-shops.json (what the page shows)
    python scripts/sample_shops.py --files <folder> → the CSV files too, to look at or to drop into the app

``web``: a shop with its own website, whose orders say which campaign brought them. ``shopee``: orders as a marketplace
exports them, with no campaign, so the page can prove much less. Same numbers on every run: a test compares.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.shop.store import ShopStore  # noqa: E402

OUT = ROOT / "web" / "lib" / "sample-shops.json"
FIRST, DAYS = date(2026, 9, 1), 91  # three whole months
SHOWN = ("ads_files", "orders_file", "orders", "notes", "months", "month", "pages")

# name, channel, spend a day, orders a day it really brings, price, how many times the platform multiplies that
WEB = [
    ("Đèn ngủ mặt trăng", "facebook", 620_000, 9.0, 289_000, 1.5),
    ("Bình giữ nhiệt 1 lít", "facebook", 480_000, 3.4, 245_000, 2.6),
    ("Khách cũ quay lại", "facebook", 210_000, 1.6, 310_000, 4.2),
    ("Tìm tên shop", "google", 150_000, 5.2, 265_000, 1.2),
    ("Kệ gỗ để bàn", "google", 390_000, 5.6, 349_000, 1.3),
    ("Video gối tựa lưng", "tiktok", 540_000, 3.1, 259_000, 2.9),
    ("Livestream cuối tuần", "tiktok", 330_000, 5.8, 219_000, 1.4),
]
WEB_ALONE = 7.0  # orders a day nobody advertised for
SHOPEE = [
    ("Ốp lưng trong suốt", "", 260_000, 21.0, 59_000, 1.0),
    ("Cáp sạc nhanh 60W", "", 310_000, 9.5, 89_000, 1.0),
    ("Tai nghe có dây", "", 280_000, 4.2, 119_000, 1.0),
    ("Giá đỡ điện thoại", "", 190_000, 6.1, 79_000, 1.0),
    ("Sạc dự phòng 10.000", "", 450_000, 6.8, 329_000, 1.0),
]
SHOPEE_ALONE = 48.0


def _count(rng: random.Random, mean: float) -> int:
    """Return a whole number of orders around ``mean``."""
    return max(0, round(rng.gauss(mean, mean**0.5)))


def web_files() -> tuple[str, str]:
    """Return (ads report, order list) of the shop with its own website."""
    rng = random.Random(29)
    ads = ["Ngày,Mã chiến dịch,Tên chiến dịch,Kênh,Chi phí,Doanh thu"]
    orders = ["Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng,Giảm giá,Tiền hoàn,Ngày hoàn,Chiến dịch"]
    for offset in range(DAYS):
        day = FIRST + timedelta(days=offset)
        for number, (name, channel, spend, mean, price, times) in enumerate([*WEB, ("", "", 0, WEB_ALONE, 279_000, 0)], 1):
            sold = 0
            for _ in range(_count(rng, mean)):
                gross, off = price * rng.choice((1, 1, 1, 2)), rng.choice((0, 0, 0, 20_000))
                fate = rng.random()
                state = "Đã hủy" if fate < 0.08 else "Hoàn thành"
                back = f"{gross - off},{day + timedelta(days=rng.randint(2, 9))}" if 0.08 <= fate < 0.12 else ","
                orders.append(f"W{len(orders):05d},{day},{state},{gross},{off},{back},{f'W{number}' if name else ''}")
                sold += gross  # the platform counts the sale the moment it happens: cancelled and returned ones stay in
            if name:
                ads.append(f"{day},W{number},{name},{channel},{int(round(spend * rng.uniform(0.8, 1.2), -3))},{round(sold * times)}")
    return "\n".join(ads) + "\n", "\n".join(orders) + "\n"


def shopee_files() -> tuple[str, str]:
    """Return (ads report, order list) as a marketplace gives them: no campaign and no refund amount in the orders."""
    rng = random.Random(12)
    ads = ["Ngày,Tên chiến dịch,Chi phí,Doanh thu"]
    orders = ["Mã đơn hàng,Ngày đặt hàng,Trạng thái đơn hàng,Tổng tiền hàng,Giảm giá"]
    for offset in range(DAYS):
        day = FIRST + timedelta(days=offset)
        for name, _, spend, mean, price, times in [*SHOPEE, ("", "", 0, SHOPEE_ALONE, 95_000, 0)]:
            sold = 0
            for _ in range(_count(rng, mean)):
                gross, off = price * rng.choice((1, 1, 2)), rng.choice((0, 0, 5_000))
                fate = rng.random()
                state = "Đã hủy" if fate < 0.09 else "Trả hàng" if fate < 0.12 else "Hoàn thành"
                orders.append(f"S{len(orders):05d},{day},{state},{gross},{off}")
                sold += gross
            if name:
                ads.append(f"{day},{name},{int(round(spend * rng.uniform(0.8, 1.2), -3))},{round(sold * times)}")
    return "\n".join(ads) + "\n", "\n".join(orders) + "\n"


FILES = {"web": web_files, "shopee": shopee_files}
ANSWERS = {"channel": "shopee"}  # what the owner of a marketplace shop is asked, because its report names no channel


def read(ads: str, orders: str) -> dict:
    """Send the two files through ``ShopStore``, as if somebody had dropped them, and return what the page needs."""
    with tempfile.TemporaryDirectory() as folder:
        store = ShopStore(Path(folder))
        store.add_file("sample", "ads", "quang_cao.csv", ads.encode())
        store.add_file("sample", "orders", "don_hang.csv", orders.encode())
        found = store.read("sample")
        while "question" in found:
            key = found["question"]["key"]
            found = store.read("sample", (key, ANSWERS[key.rsplit(".", 1)[-1]]))
    return {name: found["shop"][name] for name in SHOWN}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--files", type=Path, help="also write the CSV files here")
    args = parser.parse_args()
    shops = {}
    for name, make in FILES.items():
        ads, orders = make()
        shops[name] = read(ads, orders)
        if args.files:
            args.files.mkdir(parents=True, exist_ok=True)
            (args.files / f"{name}_quang_cao.csv").write_text(ads, encoding="utf-8-sig", newline="\n")
            (args.files / f"{name}_don_hang.csv").write_text(orders, encoding="utf-8-sig", newline="\n")
        print(f"{name}: {shops[name]['orders']} orders, months {', '.join(shops[name]['months'])}")
    OUT.write_text(json.dumps(shops, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
