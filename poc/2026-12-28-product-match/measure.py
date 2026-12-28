"""Score "one margin per campaign" against "one margin for the shop" on shops with an answer file ($0, no LLM).

    python measure.py --shops <folder> [<folder> ...] --output results_dev.json

Each folder is one ``out/<size>`` of the data maker: the files a shop has, plus ``ground_truth/`` which only ``score`` reads.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import products
from products import Item

sys.stdout.reconfigure(encoding="utf-8")
FEES = (0.0, 0.12, 0.20)


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def read(shop: Path) -> dict:
    """Read only what a shop owner has."""
    spend, claimed, names = Counter(), Counter(), {}
    for row in rows(shop / "bao_cao_ads.csv"):
        cid = row["Mã chiến dịch"]
        spend[cid] += int(row["Chi phí"])
        claimed[cid] += int(row["Doanh thu"])
        names[cid] = row["Tên chiến dịch"]
    orders = {row["Mã đơn hàng"]: row for row in rows(shop / "don_hang_seller_center.csv")}.values()
    items = [
        Item(row["Mã đơn hàng"], row["SKU phân loại hàng"], row["Tên sản phẩm"], row["Tên phân loại hàng"], int(row["Số lượng"]), int(row["Tổng tiền hàng"]), int(row["Ngày đặt hàng"][5:7]))
        for row in orders
        if row["Trạng thái đơn hàng"] != "Đã hủy"
    ]
    lists = {item["ma_chien_dich"]: item["sku"] for item in json.loads((shop / "cau_truc_chien_dich.json").read_text(encoding="utf-8"))}
    sheet = [(row["tên sp"], row["giá vốn"], row["ghi chú"]) for row in rows(shop / "gia_von_nhap_tay.csv")]
    return {"spend": spend, "claimed": claimed, "names": names, "items": items, "lists": lists, "sheet": sheet}


def decide(shop: dict) -> dict:
    """Say which campaigns lose money, three ways, without the answers."""
    costs = products.match_costs(shop["items"], shop["sheet"])
    sold = defaultdict(list)
    for item in shop["items"]:
        sold[item.sku].append(item)
    own = {cid: [item for sku in skus for item in sold[sku]] for cid, skus in shop["lists"].items()}
    called = {}
    for fee in FEES:
        usual = products.usual_margin(shop["items"], costs.of, fee)
        running = [cid for cid, cost in shop["spend"].items() if cost]
        called[fee] = {
            "shop margin": {cid for cid in running if usual * shop["claimed"][cid] < shop["spend"][cid]},
            "ceiling": {cid for cid in running if products.ceiling(own[cid], costs.of, shop["claimed"][cid], fee) < shop["spend"][cid]},
            "campaign mix": {cid for cid in running if products.usual_margin(own[cid], costs.of, fee) * shop["claimed"][cid] < shop["spend"][cid]},
        }
    by_product = defaultdict(set)
    for item in shop["items"]:
        by_product[item.product].add(item.sku)
    guessed = {cid: products.guess_products(name, by_product) for cid, name in shop["names"].items()}
    return {"costs": costs, "called": called, "guessed": guessed, "by_product": by_product}


def score(folder: Path, shop: dict, said: dict) -> dict:
    """Open the answers and compare."""
    campaigns = {row["ma_chien_dich"]: row for row in rows(folder / "ground_truth" / "chien_dich_that.csv")}
    skus = {row["sku"]: row for row in rows(folder / "ground_truth" / "sku_that.csv")}
    cost = Counter()
    for row in skus.values():
        if row["ma_chien_dich"]:
            cost[row["ma_chien_dich"]] += float(row["don_tang_them_lich_su"] or 0) * int(row["gia_von"])
    result = {"campaigns": len(campaigns), "fees": {}}
    for fee, ways in said["called"].items():
        running = set().union(*ways.values()) | {cid for cid, spent in shop["spend"].items() if spent}
        losing = {cid for cid in running if float(campaigns[cid]["doanh_thu_tang_them_that"]) * (1 - fee) - cost[cid] < int(campaigns[cid]["chi_lich_su"])}
        result["fees"][fee] = {"losing": len(losing)} | {way: {"blamed": sorted(called - losing), "caught": len(called & losing), "missed": len(losing - called)} for way, called in ways.items()}
    costs = said["costs"]
    result["sheet"] = {
        "lines": len(shop["sheet"]), "placed": len(shop["sheet"]) - len(costs.unread), "unread": costs.unread,
        "wrong": sorted(sku for sku, value in costs.of.items() if value != int(skus[sku]["gia_von"]) and sku not in costs.remark),
        "remarked_and_different": sum(value != int(skus[sku]["gia_von"]) for sku, value in costs.of.items() if sku in costs.remark),
    }
    whole, wrong = 0, []
    for cid, (found, lost, others) in said["guessed"].items():
        mine, real = {sku for product in found for sku in said["by_product"][product]}, set(shop["lists"][cid])
        if not mine <= real or (not lost and not others and mine != real & {item.sku for item in shop["items"]}):
            wrong.append([cid, shop["names"][cid], found, sorted(real)])
        elif not lost and not others:
            whole += 1
    result["names"] = {"whole": whole, "wrong": wrong, "asks": len(said["guessed"]) - whole - len(wrong), "lost": sorted({part for _, lost, _ in said["guessed"].values() for part in lost})}
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shops", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = {}
    for folder in args.shops:
        shop = read(folder)
        results[folder.name] = found = score(folder, shop, decide(shop))
        print(f"\n== {folder.name}: {found['campaigns']} chiến dịch")
        for fee, table in found["fees"].items():
            print(f"  phí {fee:.0%}, lỗ thật {table['losing']}: " + " · ".join(f"{way}: bắt {one['caught']}, sót {one['missed']}, oan {len(one['blamed'])}" for way, one in table.items() if way != "losing"))
        print("  giá vốn:", {key: value for key, value in found["sheet"].items()})
        print("  tên chiến dịch:", found["names"])
    total = {way: {key: sum(table[way][key] if key != "blamed" else len(table[way][key]) for found in results.values() for table in found["fees"].values()) for key in ("caught", "missed", "blamed")} for way in ("shop margin", "ceiling", "campaign mix")}
    print("\nGộp mọi shop, mọi mức phí:", json.dumps(total, ensure_ascii=False))
    args.output.write_text(json.dumps({"shops": results, "total": total}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
