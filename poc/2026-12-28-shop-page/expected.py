"""What the screen has to say, worked out straight from the CSV text (shares no code with ``src/shop``), plus a small full-column shop.

    python expected.py --shop C:/Users/S16/mesh-check/demo-files/sea --out <folder>
"""

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "eval" / "numbers"), str(HERE.parent / "2026-12-28-csv-roundtrip")]


def trieu(value: float) -> str:
    text = f"{value / 1e9:.2f}" if value >= 1e9 else f"{value / 1e6:.1f}"
    return text.rstrip("0").rstrip(".").replace(".", ",") + (" tỉ" if value >= 1e9 else " triệu")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    ads = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    with (args.shop / "bao_cao_ads.csv").open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            month = f"{datetime.fromisoformat(row['Thời gian']) + timedelta(hours=7):%m/%Y}"
            for at, column in enumerate(("Chi phí", "Doanh thu")):
                ads[month][row["Tên chiến dịch"]][at] += int(row[column])
    want = {}
    for month, campaigns in ads.items():
        for percent in (30, 50):
            lost = {name: spend - percent * claimed / 100 for name, (spend, claimed) in campaigns.items() if spend and percent * claimed / 100 < spend}
            want[f"{month}|{percent}"] = {"least": trieu(sum(lost.values())), "losing": len(lost), "spend": trieu(sum(spend for spend, _ in campaigns.values())), "worst": max(lost, key=lost.get), "worst_least": trieu(max(lost.values()))}
    import check
    import export
    data, style = check.original(0, 5, False), export.Style()
    out = check.blank_sources(data)
    small = args.out / "small"
    small.mkdir(exist_ok=True)
    names = []
    for number, raw in enumerate(export.ads_files(out, style, random.Random(5))[0]):
        (small / f"ads{number}.csv").write_bytes(raw)
        names.append(f"ads{number}.csv")
    (small / "orders.csv").write_bytes(export.orders_file(out, style, random.Random(5), ""))
    (small / "broken.csv").write_text("Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng\nD9,hôm qua,Hoàn thành,1000\n", encoding="utf-8")
    truth = check.audit.Truth(data, *check.MONTHS[2])
    want["small"] = {"ads": names, "spend": int(sum(truth.spend.values())), "earned": int(sum(truth.earned.values())), "roas": {cid: f"{float(truth.earned.get(cid, 0)) / float(cost):.2f}" for cid, cost in truth.spend.items()}, "names": {cid: name for cid, name, _ in data.campaigns}}
    (args.out / "expected.json").write_text(json.dumps(want, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({key: want[key] for key in ("10/2026|30", "09/2026|30", "09/2026|50", "small")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
