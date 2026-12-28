"""How long do 100,000 orders take to read, on this machine?"""
import random, sys, time
from datetime import date, timedelta
from decimal import Decimal
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "eval" / "numbers")]
import audit, export
from src.shop import reader as loader
from src.shop.database import ShopDatabase
rng = random.Random(1); n = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
ids = [f"c{i:03d}" for i in range(40)]; day = date(2026, 8, 1)
campaigns = [(c, f"Chiến dịch {c}", rng.choice(audit.CHANNELS)) for c in ids]
spend = [(f"s{i}", day + timedelta(days=i % 122), c, Decimal(rng.randint(10, 900) * 1000), Decimal(rng.randint(10, 4000) * 1000)) for i, c in enumerate(ids * 122)]
head, body = "Mã đơn hàng,Ngày đặt hàng,Trạng thái,Tổng tiền hàng,Giảm giá,Tiền hoàn,Ngày hoàn,Chiến dịch,Tên khách hàng\n", []
for i in range(n):
    when = day + timedelta(days=rng.randrange(122)); back = rng.random() < 0.08
    body.append(f'DH{i:07d},{when:%d/%m/%Y},Hoàn thành,"{rng.randint(80, 900)}.000",0,{"50.000" if back else ""},{when:%d/%m/%Y},{rng.choice(ids)},Ai đó\n' if back else f'DH{i:07d},{when:%d/%m/%Y},Hoàn thành,"{rng.randint(80, 900)}.000",0,,,{rng.choice(ids)},Ai đó\n')
orders = (head + "".join(body)).encode("utf-8"); ads = export.ads_files(audit.Data(campaigns, spend, [], [], []), export.Style(), rng)[0]
t = time.perf_counter(); got = loader.load(ads, orders); t1 = time.perf_counter(); print(f"{n} đơn, {len(orders) / 1e6:.1f} MB: đọc {t1 - t:.1f}s · {len(got.orders)} đơn, {len(got.spend)} dòng ads")
