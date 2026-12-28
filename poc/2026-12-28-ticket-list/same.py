"""Compare the new list with the old code, byte for byte, after random edits made by two apps on one database ($0, port 5449).

    .venv/Scripts/python.exe poc/2026-12-28-ticket-list/same.py --steps 500 --seed 1
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from bench import ls  # sets the import paths and points at the spare Postgres

USERS = [("mgr_01", "manager", ()), ("mgr_02", "manager", ()), ("ana_all", "analyst", ("marketing", "sales")), ("ana_mkt", "analyst", ("marketing",)), ("ana_none", "analyst", ())]


async def variety() -> list:
    """Return one ticket for every state a ticket can stop in."""
    from src.models.schemas import TicketCreate
    from tests.test_services.ticket_support import (
        ANA,
        APPROVE,
        MGR,
        PUBLISH,
        QUESTION,
        REVISE,
        FakeConnector,
        _service,
        needs_clarification,
        ready,
        too_broad,
        unsupported,
    )

    out = []
    for outcomes, steps in [
        ((ready(),), ()), ((ready(),), (APPROVE,)), ((ready(),), (APPROVE, PUBLISH)), ((ready(), ready()), (REVISE,)),
        ((needs_clarification(),), ()), ((too_broad(),), ()), ((unsupported(),), ()),
    ]:
        service = _service(*outcomes)
        record = await service.create(TicketCreate(question=QUESTION), MGR)
        for step in steps:
            ticket_id = record.ticket.ticket_id
            record = await (service.decide_report(ticket_id, step, ANA) if step is PUBLISH else service.decide_plan(ticket_id, step, ANA, FakeConnector()))
        out.append(record)
    return out


def old_answer(service, viewer, status) -> bytes:
    """Do what GET /tickets did before: read everything, view everything, let FastAPI's serialiser write it."""
    from pydantic import TypeAdapter

    from src.models.schemas import TicketView

    records = [r for r in service.store.list_newest_first() if (viewer.role == "analyst" or r.ticket.created_by == viewer.user_id) and status in (None, r.ticket.status)]
    return TypeAdapter(list[TicketView]).dump_json([service.view(record, viewer) for record in records], by_alias=True)


def _mix_viewers(apps) -> None:
    for app in apps:
        real = app.store.list_written
        app.store.list_written = lambda kind, *args, real=real, **kw: real(kind.split(":")[0], *args, **kw)


def _miss_edits(_apps) -> None:
    from src.services import ticket_repository

    ticket_repository._VERSION = "'1'"


def _mix_managers(apps) -> None:
    for app in apps:
        real = app.store.list_written
        app.store.list_written = lambda *args, real=real, created_by=None, **kw: real(*args, **kw)


PLANTED = {"quên quyền của Analyst": _mix_viewers, "không thấy dòng đã sửa": _miss_edits, "lẫn ticket của Manager khác": _mix_managers}


async def run(url: str, steps: int, seed: int, planted: str | None = None) -> int:
    from src.services.ticket_repository import PostgresTicketRepository
    from src.services.ticket_service import TicketService
    from tests.test_services.ticket_support import User

    rng, kinds = random.Random(seed), await variety()
    apps = [TicketService(PostgresTicketRepository(url), planner=None) for _ in range(2)]
    if planted:
        PLANTED[planted](apps)
    ids, compared, wrong, states = [], 0, 0, set()
    for step in range(steps):
        store, kind = rng.choice(apps).store, rng.choice(kinds)
        action = rng.choice(["new", "new", "edit", "edit", "edit", "delete"]) if len(ids) > 5 else "new"
        if action == "delete":
            store.delete(ids.pop(rng.randrange(len(ids))))
        else:
            ticket_id = str(uuid4()) if action == "new" else rng.choice(ids)
            at = kind.ticket.created_at + timedelta(seconds=step)
            ticket = kind.ticket.model_copy(update={"ticket_id": ticket_id, "created_by": rng.choice(["mgr_01", "mgr_02"]), "created_at": at, "updated_at": at})
            store.save(replace(kind, ticket=ticket, clarifications=[f"câu {step} “\"\\\n😀"] * rng.randrange(3)))
            ids += [ticket_id] if action == "new" else []
            states.add(ticket.status)
        user_id, role, domains = rng.choice(USERS)
        viewer, status = User(user_id, role, frozenset(domains)), rng.choice([None, None, kind.ticket.status])
        for app in apps:
            compared += 1
            wrong += app.tickets_json(viewer, status) != old_answer(app, viewer, status)
    print(f"{planted or 'code thật'}: {steps} thao tác, {len(ids)} ticket còn lại, {len(states)} trạng thái: so {compared} danh sách, khác {wrong}")
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--steps", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--break-it", action="store_true", help="plant three mistakes, one at a time: each must be caught")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.CRITICAL)
    if ls.port_open(5449):
        raise SystemExit("cổng 5449 đang bận: tắt app riêng trước")
    pg = ls.Postgres(Path("D:/tools/postgres16/pgsql/bin"), 5449)
    pg.start()
    import psycopg2

    secret = json.loads(ls.SECRETS.read_text(encoding="utf-8"))["superuser"]
    admin = psycopg2.connect(dbname="postgres", host="127.0.0.1", port=5449, user="postgres", password=secret)
    admin.autocommit = True
    try:
        for planted in PLANTED if args.break_it else [None]:
            from src.services import ticket_repository

            version = ticket_repository._VERSION
            admin.cursor().execute("DROP DATABASE IF EXISTS same_tickets WITH (FORCE)")
            admin.cursor().execute("CREATE DATABASE same_tickets")
            wrong = asyncio.run(run(f"postgresql://postgres:{secret}@127.0.0.1:5449/same_tickets", args.steps, args.seed, planted))
            ticket_repository._VERSION = version
            if bool(wrong) != bool(planted):
                raise SystemExit("SAI: " + ("không bắt được lỗi cài vào" if planted else "danh sách khác code cũ"))
    finally:
        admin.cursor().execute("DROP DATABASE IF EXISTS same_tickets WITH (FORCE)")
        admin.close()
        pg.stop()


if __name__ == "__main__":
    main()
