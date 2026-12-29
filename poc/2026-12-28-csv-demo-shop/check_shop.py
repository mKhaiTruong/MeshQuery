"""Read the shop files somebody else made, build every month's page, compare with two independent answers ($0, no LLM).

    python check_shop.py --shop C:/Users/S16/mesh-check/demo-files/sea --truth C:/Users/S16/mesh-check/demo-files/sea-truth

1. a second calculation below, straight from the CSV text, sharing no code with the loader;
2. ``chien_dich_that.csv``, written by the people who made the data. The loader never sees it.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "2026-12-28-csv-roundtrip"))
sys.stdout.reconfigure(encoding="utf-8")
import render  # noqa: E402

from src.shop import leaks as page  # noqa: E402
from src.shop import reader as loader  # noqa: E402

MONTHS = [(date(2026, month, 1), date(2026, month + 1, 1)) for month in range(7, 12)]
MARGINS = [Decimal(text) for text in ("0.2", "0.3", "0.4", "0.5")]
OWNER = {"ads0.channel": "shopee", "ads0.clock": "utc"}  # what the owner of this shop would answer
PRIVATE = r"Khách Test \d+|Đường Mẫu|Phường Thử|\b0900\d{6}\b|(?i:tắt toàn bộ)"  # buyer, address, phone, the note that talks to an AI


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def second_calculation(shop: Path) -> tuple[dict, dict]:
    """Return {month: [spend, claimed, sold at least, sold at most]} and {campaign: [spend, claimed]} in whole đồng."""
    months, campaigns = defaultdict(lambda: [0, 0, 0, 0]), defaultdict(lambda: [0, 0])
    for row in rows(shop / "bao_cao_ads.csv"):
        here = datetime.fromisoformat(row["Thời gian"]) + timedelta(hours=7)
        for total, first in ((months[here.month], 0), (campaigns[row["Mã chiến dịch"]], 0)):
            total[first] += int(row["Chi phí"])
            total[first + 1] += int(row["Doanh thu"])
    for row in {row["Mã đơn hàng"]: row for row in rows(shop / "don_hang_seller_center.csv")}.values():
        total, money = months[int(row["Ngày đặt hàng"][5:7])], int(row["Tổng tiền hàng"])
        total[2] += money * (row["Trạng thái đơn hàng"] == "Hoàn thành")
        total[3] += money * (row["Trạng thái đơn hàng"] != "Đã hủy")
    return months, campaigns


def read_shop(shop: Path) -> tuple[loader.Loaded, list[loader.Ask]]:
    ads, orders, answers, asked = (shop / "bao_cao_ads.csv").read_bytes(), (shop / "don_hang_seller_center.csv").read_bytes(), {}, []
    while True:
        try:
            return loader.load([ads], orders, answers), asked
        except loader.Ask as question:
            asked.append(question)
            answers[question.key] = OWNER[question.key]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results.json"))
    parser.add_argument("--page", type=Path, help="also write the page here (keep it out of the repo: the data has no licence)")
    args = parser.parse_args()

    began = time.perf_counter()
    loaded, asked = read_shop(args.shop)
    read = time.perf_counter() - began
    databases = page.open_both(loaded)
    pages = [page.build(loaded, databases, start, end, Decimal("0.3")) for start, end in MONTHS]
    whole = time.perf_counter() - began
    if args.page:
        render.write(args.page, {"": "Shop demo"}, [f"{built.month:%m/%Y}" for built in pages], {f"|{built.month:%m/%Y}": render.facts_of(built) for built in pages})
    print(f"6. đọc {read:.1f}s, tới trang {whole:.1f}s · {len(loaded.orders)} đơn, {len(loaded.spend)} dòng chi theo ngày, mức {loaded.level}")
    print("3. đã hỏi", len(asked), "câu:", *(f"\n     {question.text} {question.options}" for question in asked))

    months, campaigns = second_calculation(args.shop)
    right = 0
    for built in pages:
        mine, theirs = [built.spend, built.claimed, built.low, built.high], months[built.month.month]
        right += sum(one == two for one, two in zip(mine, theirs, strict=True))
        print(f"   {built.month:%m/%Y} chi {built.spend:>13,.0f} · sàn báo {built.claimed:>13,.0f} · bán {built.low or 0:>13,.0f} – {built.high:>13,.0f}" + ("" if mine == theirs else f"  ≠ {theirs}"))
        print("      " + "\n      ".join(built.missing))
    print(f"1. khớp phép tính thứ hai: {right}/20")

    truth = {row["ma_chien_dich"]: row for row in rows(args.truth / "chien_dich_that.csv")}
    ours = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for _, _, cid, cost, claimed in loaded.ads["marketing.ad_spend"]:
        ours[cid][0] += cost
        ours[cid][1] += claimed
    near = sum(
        list(ours[cid]) == campaigns[cid] and all(Decimal("0.97") * real <= mine <= real for mine, real in zip(ours[cid], (int(row["chi_lich_su"]), int(row["doanh_thu_san_ghi_nhan"])), strict=True))
        for cid, row in truth.items()
    )
    print(f"2. chiến dịch khớp đáp án: {near}/{len(truth)}")
    if near < len(truth):
        for cid, row in truth.items():
            shares = [mine / Decimal(row[key]) for mine, key in zip(ours[cid], ("chi_lich_su", "doanh_thu_san_ghi_nhan"), strict=True)]
            if not all(Decimal("0.97") <= share <= 1 for share in shares):
                print("     ", cid, [f"{share:.4f}" for share in shares], row["ten_chien_dich"])

    verdicts, start, end = {}, MONTHS[0][0], MONTHS[-1][1]
    for margin in MARGINS:
        called = {claim.key for claim in page.build(loaded, databases, start, end, margin).claims if claim.losing}
        losing = {cid for cid, row in truth.items() if Decimal(row["iroas_that"]) * margin < 1}
        verdicts[str(margin)] = {"called": len(called), "blamed_wrongly": sorted(called - losing), "really_losing": len(losing), "caught": len(called & losing)}
        print(f"5. lãi gộp {margin:.0%}: gọi lỗ {len(called)}, oan {len(called - losing)}, bắt được {len(called & losing)}/{len(losing)}")
    text = repr((pages, databases[0]._con.execute("SELECT * FROM sales.orders LIMIT 200000").fetchall(), [(question.text, question.options) for question in asked]))
    if not re.search(PRIVATE, (args.shop / "don_hang_seller_center.csv").read_text(encoding="utf-8-sig")):
        raise RuntimeError("PRIVATE matches nothing in the file, so finding nothing below would prove nothing")
    leaks = sorted(set(re.findall(PRIVATE, text)))[:5]
    print("8. lọt ra:", leaks or 0)
    args.output.write_text(json.dumps({"asked": [question.key for question in asked], "seconds": [round(read, 1), round(whole, 1)], "cells": right, "campaigns": near, "verdicts": verdicts, "leaks": leaks}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
