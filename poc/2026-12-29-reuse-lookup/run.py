"""How long "has this Manager asked this before?" takes, and whether it still finds the same ticket ($0, spare Postgres on port 5449).

    .venv/Scripts/python.exe poc/2026-12-29-reuse-lookup/run.py time --size 1000 --runs 8
    .venv/Scripts/python.exe poc/2026-12-29-reuse-lookup/run.py same --size 400 --asks 1000 --seeds 1 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from statistics import median
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "poc" / "2026-12-28-ticket-list")]

import bench  # noqa: E402  (points local_stack at the spare Postgres)
import local_stack as ls  # noqa: E402

from src.services import ticket_reuse as reuse  # noqa: E402

METRICS = ("chi phí quảng cáo", "doanh thu đối soát", "ROAS đối soát", "ROAS báo cáo", "doanh thu quy gán")
CHANNELS = ("", " của Google", " của Facebook", " của TikTok", " trừ Email")
STATUSES = ("published", "published", "awaiting_plan_approval", "awaiting_report_review", "needs_clarification", "rejected")
ANSWERS = ((), (), ("Dùng ROAS đối soát.",), ("Tháng 10/2026",))


@contextmanager
def database():
    """Yield the engine of an empty throw-away database."""
    pg = ls.Postgres(Path("C:/tools/postgres16/pgsql/bin"), 5449)
    pg.start()
    import psycopg2

    secret = json.loads(ls.SECRETS.read_text(encoding="utf-8"))["superuser"]
    admin = psycopg2.connect(dbname="postgres", host="127.0.0.1", port=5449, user="postgres", password=secret)
    admin.autocommit = True
    admin.cursor().execute("DROP DATABASE IF EXISTS bench_reuse WITH (FORCE)")
    admin.cursor().execute("CREATE DATABASE bench_reuse")
    from src.services.ticket_repository import create_ticket_engine

    engine = create_ticket_engine(f"postgresql://postgres:{secret}@127.0.0.1:5449/bench_reuse")
    try:
        yield engine
    finally:
        engine.dispose()
        admin.cursor().execute("DROP DATABASE IF EXISTS bench_reuse WITH (FORCE)")
        admin.close()
        pg.stop()


def question(dice: random.Random) -> str:
    """One question; the same meaning comes back in several spellings."""
    month = dice.choice((8, 9, 10, 11))
    when = dice.choice((f"tháng {month}/2026", f"t{month}/26", f"T{month}.2026", "tháng này"))
    asked = f"{dice.choice(METRICS)} {when}{dice.choice(CHANNELS)}"
    return dice.choice((asked, asked.upper(), f"  {asked} "))


def fill(repo, record, size: int, managers: int, seed: int) -> None:
    """Save ``size`` finished tickets with varied questions, answers and states."""
    dice = random.Random(seed)
    for n in range(size):
        status = dice.choice(STATUSES)
        at = record.ticket.created_at + timedelta(hours=n)
        ticket = record.ticket.model_copy(update={
            "ticket_id": str(uuid4()), "created_by": f"mgr_{dice.randrange(managers):02d}", "question": question(dice), "status": status,
            "priority": dice.choice(("normal", "normal", "high")), "feedback": "x" if status == "rejected" else None, "created_at": at, "updated_at": at,
        })
        repo.save(replace(record, ticket=ticket, clarifications=list(dice.choice(ANSWERS))))


def old_look(store, ticket, said):
    """What f6bf540 did: rebuild every ticket of everyone, then compare."""
    return old_find(store.list_newest_first(), ticket, said)


def old_find(records, ticket, said):
    """The comparison of f6bf540."""
    approved = waiting = None
    if not (reuse._moving(ticket, said) or reuse._unclear(ticket, said)):
        key = reuse._key(ticket, said)
        approved = next((r for r in records if r.ticket.status == "published" and r.plan is not None and r.published_report is not None
                         and r.ticket.created_by == ticket.created_by and reuse._key(r.ticket, r.clarifications) == key), None)
    if not reuse._unclear(ticket, said):
        key, moving = reuse._key(ticket, said), reuse._moving(ticket, said)
        day = lambda t: t.created_at.astimezone(reuse._VN).date()  # noqa: E731
        waiting = next((r for r in records if r.ticket.status in reuse._WITH_ANALYST and r.ticket.created_by == ticket.created_by
                        and r.ticket.ticket_id != ticket.ticket_id and r.ticket.priority == ticket.priority
                        and reuse._key(r.ticket, r.clarifications) == key and (not moving or day(r.ticket) == day(ticket))), None)
    return approved, waiting


def new_look(store, ticket, said):
    """What the working tree does."""
    return reuse.look(store, ticket, said)


def asked(record, dice: random.Random, managers: int, size: int):
    """A new ticket about to be created, and the answers given so far."""
    at = record.ticket.created_at + timedelta(hours=dice.randrange(size))
    return record.ticket.model_copy(update={
        "ticket_id": str(uuid4()), "created_by": f"mgr_{dice.randrange(managers):02d}", "question": question(dice), "status": "awaiting_plan_approval",
        "priority": dice.choice(("normal", "normal", "high")), "created_at": at, "updated_at": at,
    }), list(dice.choice(ANSWERS))


def finished():
    """One ticket taken through both gates, the way the app does."""
    from tests.test_services.ticket_support import ANA, MGR, FakeConnector, _service

    return asyncio.run(bench.published(_service, MGR, ANA, FakeConnector()))


async def clock(looks: dict, store, record, managers: int, args) -> None:
    for name, look in looks.items():
        dice = random.Random(7)
        runs = []
        if hasattr(reuse, "_read"):
            reuse._read.cache_clear()  # "first" = the first question after the app starts
        for _ in range(args.runs + 1):
            ticket, said = asked(record, dice, managers, args.size)
            runs.append(await bench.freeze(lambda look=look, ticket=ticket, said=said: asyncio.to_thread(look, store, ticket, said)))
        again = runs[1:]
        print(f"{args.size} tickets of {managers:>2} managers · {name}: {median(r[0] for r in again):6.1f} ms (first {runs[0][0]:.0f}, worst {max(r[0] for r in again):.0f})"
              f" · server frozen {median(r[1] for r in again):.0f} ms, worst {max(r[1] for r in again):.0f}")


def compare(engine, store, record, args) -> None:
    """After every round of random edits, ask the same questions both ways; then once more with a planted fault."""
    from sqlalchemy import text

    dice, table = random.Random(args.seed), store._table
    names = lambda pair: tuple(found and found.ticket.ticket_id for found in pair)  # noqa: E731
    true_key = reuse._key
    differ, caught, hits = 0, 0, [0, 0]
    for _ in range(10):
        with engine.begin() as con:
            con.execute(text(f"DELETE FROM {table} WHERE random() < 0.03"))
            con.execute(text(f"UPDATE {table} SET data = jsonb_set(data, '{{plan}}', 'null') WHERE random() < 0.02"))  # published without a plan
            con.execute(text(f"UPDATE {table} SET data = jsonb_set(data, '{{published_report}}', '{{\"old\": 1}}') WHERE random() < 0.02"))  # no longer readable
        fill(store, record, args.size // 20, 3, dice.randrange(10**6))
        records = store.list_newest_first()
        for _ in range(args.asks // 10):
            ticket, said = asked(record, dice, 3, args.size)
            old = names(old_find(records, ticket, said))
            differ += old != names(reuse.look(store, ticket, said))
            hits = [hits[0] + bool(old[0]), hits[1] + bool(old[1])]
            reuse._key = lambda ticket, answers: true_key(ticket, ())  # fault: forgets the answers
            caught += old != names(reuse.look(store, ticket, said))
            reuse._key = true_key
    print(f"seed {args.seed}: {args.asks} questions, {hits[0]} found approved, {hits[1]} found waiting · differ: {differ} · with a planted fault: {caught}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", choices=("time", "same"))
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--runs", type=int, default=8)
    parser.add_argument("--asks", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2], help="for same")
    args = parser.parse_args()
    os.environ |= {"APP_ENV": "development", "LLM_KILL_SWITCH": "1"}
    from src.services.ticket_repository import PostgresTicketRepository

    began, record = time.monotonic(), finished()
    looks = {"old": old_look} | ({"new": new_look} if hasattr(reuse, "look") else {})
    with database() as engine:
        for managers in ((10, 1) if args.job == "time" else (3,)):
            store = PostgresTicketRepository(engine=engine, table=f"tickets_{managers}")
            fill(store, record, args.size, managers, args.seed)
            if args.job == "time":
                asyncio.run(clock(looks, store, record, managers, args))
            else:
                for args.seed in args.seeds:
                    compare(engine, store, record, args)
    print(f"{args.job}: {time.monotonic() - began:.0f} s")


if __name__ == "__main__":
    main()
