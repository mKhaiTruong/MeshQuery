"""How long one GET /tickets takes, and how long it freezes every other request ($0, spare Postgres on port 5449).

    .venv/Scripts/python.exe poc/2026-12-28-ticket-list/bench.py --sizes 100 1000 3000 --polls 8 --tag before
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from statistics import median
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

import local_stack as ls  # noqa: E402

HOME = Path("C:/Users/S16/mesh-own/pg")
ls.HOME, ls.CLUSTER, ls.SECRETS = HOME, HOME / "cluster", HOME / "secrets.json"


async def published(service_of, viewer, analyst, connector):
    """Take one ticket through both gates, the way the app does."""
    from src.models.schemas import TicketCreate
    from tests.test_services.ticket_support import APPROVE, PUBLISH, QUESTION, ready

    service = service_of(ready())
    record = await service.create(TicketCreate(question=QUESTION), viewer)
    await service.decide_plan(record.ticket.ticket_id, APPROVE, analyst, connector)
    return await service.decide_report(record.ticket.ticket_id, PUBLISH, analyst)


def fill(engine, table: str, record, size: int) -> int:
    """Insert ``size`` copies of a finished ticket, one in ten asked by mgr_01; return the bytes of one row."""
    from sqlalchemy import text

    from src.services.ticket_repository import record_to_json

    rows = []
    for n in range(size):
        owner = "mgr_01" if n % 10 == 0 else f"mgr_{n % 10 + 10}"
        at = record.ticket.created_at + timedelta(seconds=n)
        ticket = record.ticket.model_copy(update={"ticket_id": str(uuid4()), "created_by": owner, "created_at": at, "updated_at": at})
        data = json.dumps(record_to_json(replace(record, ticket=ticket)), ensure_ascii=False)
        rows.append({"i": ticket.ticket_id, "o": owner, "s": ticket.status, "c": at, "d": data})
    with engine.begin() as con:
        con.execute(text(f"TRUNCATE {table}"))
        con.execute(text(f"INSERT INTO {table} (ticket_id, created_by, status, created_at, data) VALUES (:i, :o, :s, :c, CAST(:d AS jsonb))"), rows)
    return len(rows[0]["d"].encode())


async def freeze(call) -> tuple[float, float, object]:
    """Run ``call``; return (its ms, the longest ms the event loop answered nobody, its result)."""
    worst, done = 0.0, False

    async def beat():
        nonlocal worst
        while not done:
            began = time.perf_counter()
            await asyncio.sleep(0)
            worst = max(worst, time.perf_counter() - began)
            await asyncio.sleep(0.001)
            worst = max(worst, time.perf_counter() - began - 0.016)  # Windows timers tick every ~15.6 ms

    heart = asyncio.create_task(beat())
    await asyncio.sleep(0.02)
    worst, began = 0.0, time.perf_counter()
    result = await call()
    took = time.perf_counter() - began
    await asyncio.sleep(0.02)
    done = True
    await heart
    return took * 1000, worst * 1000, result


async def measure(args) -> list[dict]:
    import httpx

    from src.api import routes
    from src.main import app
    from tests.test_services.ticket_support import ANA, MGR, FakeConnector, _service

    engine = routes._postgres_tickets(os.environ["TICKET_DB_URL"])._engine
    record = await published(_service, MGR, ANA, FakeConnector())
    out = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench") as client:
        for size in args.sizes:
            row_bytes = fill(engine, "tickets", record, size)
            routes._postgres_tickets.cache_clear()
            for who in ("mgr_01", "ana_all"):
                headers = {"X-User": who, "X-Role": "manager" if who == "mgr_01" else "analyst"}

                async def poll(headers=headers):
                    answer = await client.get("/api/v1/tickets", headers=headers)
                    answer.raise_for_status()
                    return answer

                runs = [await freeze(poll) for _ in range(args.polls + 1)]
                again = runs[1:]
                row = {
                    "tag": args.tag, "tickets": size, "who": who, "row_kb": round(row_bytes / 1024, 1), "answer_kb": round(len(again[0][2].content) / 1024),
                    "first_ms": round(runs[0][0], 1), "first_freeze_ms": round(runs[0][1], 1),
                    "again_ms": round(median(r[0] for r in again), 1), "again_freeze_ms": round(median(r[1] for r in again), 1), "again_freeze_max_ms": round(max(r[1] for r in again), 1),
                }
                out.append(row)
                print(row)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sizes", type=int, nargs="+", default=[100, 1000, 3000])
    parser.add_argument("--polls", type=int, default=8)
    parser.add_argument("--tag", default="before", help="name of this run in results.json")
    args = parser.parse_args()
    if ls.port_open(5449):
        raise SystemExit("cổng 5449 đang bận: tắt app riêng trước")
    pg = ls.Postgres(Path("D:/tools/postgres16/pgsql/bin"), 5449)
    pg.start()
    import psycopg2

    secret = json.loads(ls.SECRETS.read_text(encoding="utf-8"))["superuser"]
    admin = psycopg2.connect(dbname="postgres", host="127.0.0.1", port=5449, user="postgres", password=secret)
    admin.autocommit = True
    try:
        admin.cursor().execute("DROP DATABASE IF EXISTS bench_tickets")
        admin.cursor().execute("CREATE DATABASE bench_tickets")
        os.environ |= {"TICKET_DB_URL": f"postgresql://postgres:{secret}@127.0.0.1:5449/bench_tickets", "AUTH_MODE": "mock", "APP_ENV": "development", "LLM_KILL_SWITCH": "1"}
        rows = asyncio.run(measure(args))
    finally:
        admin.cursor().execute("DROP DATABASE IF EXISTS bench_tickets WITH (FORCE)")
        admin.close()
        pg.stop()
    path = Path(__file__).with_name("results.json")
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    path.write_text(json.dumps([r for r in old if r["tag"] != args.tag] + rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
