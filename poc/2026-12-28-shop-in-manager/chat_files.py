"""Two files of a made-up shop whose numbers look like nothing in the company's data, and the answers worked out while writing them.

    python chat_files.py --out <folder>     → ads.csv, orders.csv, expected.json
"""

import argparse
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

CAMPAIGNS = {"K1": ("Đèn ngủ mặt trăng", "facebook", 1_200_000, 5), "K2": ("Ghế xếp dã ngoại", "facebook", 800_000, 1), "K3": ("Bình giữ nhiệt", "google", 500_000, 3)}
FIRST, LAST = date(2026, 9, 1), date(2026, 11, 15)  # November is not whole: the app must not answer for it

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--out", type=Path, required=True)
out = parser.parse_args().out
out.mkdir(parents=True, exist_ok=True)
ads, orders = ["Ngày,Mã chiến dịch,Tên chiến dịch,Kênh,Chi phí,Doanh thu"], ["Mã đơn hàng,Ngày đặt,Trạng thái,Tổng tiền hàng,Giảm giá,Tiền hoàn,Ngày hoàn,Chiến dịch"]
spend, earned = Counter(), Counter()
for number in range((LAST - FIRST).days + 1):
    day = FIRST + timedelta(days=number)
    for cid, (name, channel, cost, sold) in CAMPAIGNS.items():
        ads.append(f"{day},{cid},{name},{channel},{cost},{cost * 4}")
        spend[f"{day:%m/%Y}", cid] += cost
        for at in range(sold):
            refund = 100_000 if at == 0 and day.day % 10 == 0 else 0
            orders.append(f"{day:%m%d}-{cid}-{at},{day},Hoàn thành,650000,50000,{refund or ''},{day + timedelta(days=3) if refund else ''},{cid}")
            earned[f"{day:%m/%Y}", cid] += 650_000 - 50_000 - refund
        orders.append(f"{day:%m%d}-{cid}-x,{day},Đã hủy,900000,0,,,{cid}")  # never counted
(out / "ads.csv").write_text("\n".join(ads) + "\n", encoding="utf-8-sig")
(out / "orders.csv").write_text("\n".join(orders) + "\n", encoding="utf-8-sig")
want = {
    month: {
        "spend": sum(spend[month, cid] for cid in CAMPAIGNS), "earned": sum(earned[month, cid] for cid in CAMPAIGNS),
        "roas": {name: f"{earned[month, cid] / spend[month, cid]:.2f}" for cid, (name, *_) in CAMPAIGNS.items()},
    }
    for month in ("09/2026", "10/2026")
}
(out / "expected.json").write_text(json.dumps(want, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(want, ensure_ascii=False))
