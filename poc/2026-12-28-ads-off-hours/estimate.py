"""Estimate what each campaign really sells from the hours its ads were off, then compare with the answer file ($0).

    uv run --no-project --with numpy python estimate.py --shop <sea> --campaigns <cau_truc_chien_dich.json> --truth <chien_dich_that.csv>
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
LAGS, Z, MARGINS = 4, 2.326, (0.2, 0.3, 0.4, 0.5)


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def hour_of(text: str, shift: int = 0) -> datetime:
    return (datetime.fromisoformat(text) + timedelta(hours=shift)).replace(minute=0, second=0)


def fit(sold: np.ndarray, spend: np.ndarray, day: np.ndarray, slot: np.ndarray, keep: np.ndarray) -> tuple[float, float]:
    """Return revenue per đồng of ads and its standard error (clustered by day)."""
    lagged = np.column_stack([np.concatenate([np.zeros(lag), spend[: len(spend) - lag]]) for lag in range(LAGS)])
    keep = keep & (np.arange(len(spend)) >= LAGS)
    y, x, day, slot = sold[keep], lagged[keep], day[keep], slot[keep]
    days, day = np.unique(day, return_inverse=True)
    slots, slot = np.unique(slot, return_inverse=True)
    fixed = np.column_stack([np.eye(len(days))[day], np.eye(len(slots))[slot][:, 1:]])
    solve = np.linalg.pinv(fixed)
    y, x = y - fixed @ (solve @ y), x - fixed @ (solve @ x)
    bread = np.linalg.pinv(x.T @ x)
    beta = bread @ (x.T @ y)
    left = y - x @ beta
    scores = np.zeros((len(days), LAGS))
    np.add.at(scores, day, x * left[:, None])
    cover = bread @ (scores.T @ scores) @ bread * len(days) / (len(days) - 1)
    ones = np.ones(LAGS)
    return float(beta.sum()), float(np.sqrt(ones @ cover @ ones))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--campaigns", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    spend, claimed = defaultdict(lambda: defaultdict(float)), defaultdict(float)
    for row in rows(args.shop / "bao_cao_ads.csv"):
        spend[row["Mã chiến dịch"]][hour_of(row["Thời gian"], 7)] += float(row["Chi phí"])
        claimed[row["Mã chiến dịch"]] += float(row["Doanh thu"])
    sold = defaultdict(lambda: defaultdict(float))
    for row in {row["Mã đơn hàng"]: row for row in rows(args.shop / "don_hang_seller_center.csv")}.values():
        if row["Trạng thái đơn hàng"] != "Đã hủy":
            sold[row["SKU phân loại hàng"]][hour_of(row["Ngày đặt hàng"])] += float(row["Tổng tiền hàng"])
    reported = {hour for series in spend.values() for hour in series}
    first, last = min(reported), max(reported)
    hours = [first + timedelta(hours=number) for number in range(int((last - first).total_seconds() // 3600) + 1)]
    keep = np.array([hour in reported for hour in hours])
    day, slot = np.array([hour.toordinal() for hour in hours]), np.array([hour.hour + 24 * (hour.weekday() >= 5) for hour in hours])
    truth = {row["ma_chien_dich"]: row for row in rows(args.truth)}

    found = {}
    for campaign in json.loads(args.campaigns.read_text(encoding="utf-8")):
        cid, series = campaign["ma_chien_dich"], spend[campaign["ma_chien_dich"]]
        total = sum(series.values())
        if not total:
            continue
        start = min(hour for hour, cost in series.items() if cost)
        running = keep & np.array([hour >= start for hour in hours])
        value, error = fit(np.array([sum(sold[sku].get(hour, 0.0) for sku in campaign["sku"]) for hour in hours]), np.array([series.get(hour, 0.0) for hour in hours]), day, slot, running)
        found[cid] = {"real": float(truth[cid]["iroas_that"]), "claimed": claimed[cid] / total, "guess": value, "error": error, "spend": total}

    guess, real = np.array([item["guess"] for item in found.values()]), np.array([item["real"] for item in found.values()])
    inside = np.mean([abs(item["guess"] - item["real"]) <= 1.96 * item["error"] for item in found.values()])
    print(f"{len(found)} chiến dịch · lệch giữa (đoán − thật): {np.median(guess - real):+.2f} · khoảng 95% chứa số thật: {inside:.0%} · sai số giữa: ±{np.median([item['error'] for item in found.values()]):.2f}")
    table = {}
    for margin in MARGINS:
        losing = {cid for cid, item in found.items() if item["real"] * margin < 1}
        platform = {cid for cid, item in found.items() if item["claimed"] * margin < 1}
        off = {cid for cid, item in found.items() if (item["guess"] + Z * item["error"]) * margin < 1}
        good = {cid for cid, item in found.items() if (item["guess"] - Z * item["error"]) * margin >= 1}
        table[margin] = {"losing": len(losing), "platform": len(platform & losing), "off_hours": len(off & losing), "both": len((platform | off) & losing), "blamed": sorted((platform | off) - losing), "praised_wrongly": sorted(good & losing), "praised": len(good)}
        print(f"lãi gộp {margin:.0%}: lỗ thật {len(losing)} · nền tảng bắt {len(platform & losing)} · giờ tắt bắt {len(off & losing)} · cả hai {len((platform | off) & losing)} · oan {sorted((platform | off) - losing)} · khen {len(good)}, khen nhầm {sorted(good & losing)}")
    args.output.write_text(json.dumps({"campaigns": found, "margins": table}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
