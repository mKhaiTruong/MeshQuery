"""What the list poll costs the browser ($0): production builds of the web, real Postgres on port 5449, headless Edge.

Old and new web are measured side by side against the same server, one tab per person; the poll is sped up from 3 seconds to 1.

    .venv/Scripts/python.exe poc/2026-12-29-unchanged-list/run.py build before --web <web folder of the old commit>
    .venv/Scripts/python.exe poc/2026-12-29-unchanged-list/run.py build after --web web
    .venv/Scripts/python.exe poc/2026-12-29-unchanged-list/run.py measure --tags before after --size 1000 --polls 6
    .venv/Scripts/python.exe poc/2026-12-29-unchanged-list/run.py measure --only ana_all --changing --slow 1 --polls 25 --out results-changing.json
    .venv/Scripts/python.exe poc/2026-12-29-unchanged-list/run.py same --tag after --steps 300 --seeds 1 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "poc" / "2026-12-28-ticket-list")]

import bench  # noqa: E402  (points local_stack at the spare Postgres)
import local_stack as ls  # noqa: E402

PG_PORT, API_PORT, WEB_PORT, POLL_MS = 5449, 8018, 3018, 1000
SPARE = Path("C:/Users/S16/mesh-own")
PEOPLE = ("ana_all", "mgr_01")


def build(tag: str, source: Path) -> None:
    """Copy a web folder to drive C and build it for production."""
    web = SPARE / f"prod-{tag}"
    shutil.copytree(source, web, dirs_exist_ok=True, ignore=shutil.ignore_patterns("node_modules", ".next", "tsconfig.tsbuildinfo"))
    if not (web / "node_modules").exists():
        subprocess.run(["robocopy", str(ROOT / "web" / "node_modules"), str(web / "node_modules"), "/E", "/MT:16", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"], stdout=subprocess.DEVNULL)
    env = {**os.environ, "NEXT_PUBLIC_USE_MOCK": "0", "NEXT_PUBLIC_POLL_MS": str(POLL_MS)}
    subprocess.run(["node", "node_modules/next/dist/bin/next", "build"], cwd=web, env=env, check=True, stdout=subprocess.DEVNULL)


@contextmanager
def app(tags: list[str]):
    """Start Postgres, the API and one web server per tag; yield (fill(size), a database connection)."""
    pg = ls.Postgres(Path("D:/tools/postgres16/pgsql/bin"), PG_PORT)
    pg.start()
    import psycopg2

    secret = json.loads(ls.SECRETS.read_text(encoding="utf-8"))["superuser"]
    dsn = dict(host="127.0.0.1", port=PG_PORT, user="postgres", password=secret)
    admin = psycopg2.connect(dbname="postgres", **dsn)
    admin.autocommit = True
    admin.cursor().execute("DROP DATABASE IF EXISTS bench_list WITH (FORCE)")
    admin.cursor().execute("CREATE DATABASE bench_list")
    url = f"postgresql://postgres:{secret}@127.0.0.1:{PG_PORT}/bench_list"
    os.environ |= {"TICKET_DB_URL": url, "APP_ENV": "development", "LLM_KILL_SWITCH": "1", "PYTHONUTF8": "1"}
    procs = []
    try:
        api = [sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(API_PORT), "--log-level", "error"]
        procs.append(subprocess.Popen(api, cwd=ROOT, env={**os.environ, "AUTH_MODE": "jwt"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for n, tag in enumerate(tags):
            serve = ["node", "node_modules/next/dist/bin/next", "start", "-H", "localhost", "-p", str(WEB_PORT + n)]
            procs.append(subprocess.Popen(serve, cwd=SPARE / f"prod-{tag}", env={**os.environ, "BACKEND_URL": f"http://127.0.0.1:{API_PORT}"}, stdout=subprocess.DEVNULL))
        from src.api import routes
        from tests.test_services.ticket_support import ANA, MGR, FakeConnector, _service

        engine = routes._postgres_tickets(url)._engine
        record = asyncio.run(bench.published(_service, MGR, ANA, FakeConnector()))
        if not ls.wait_ready([*(f"http://localhost:{WEB_PORT + n}/analyst" for n in range(len(tags))), f"http://127.0.0.1:{API_PORT}/openapi.json"], procs):
            raise SystemExit("app did not start")
        con = psycopg2.connect(dbname="bench_list", **dsn)
        con.autocommit = True
        yield (lambda size: bench.fill(engine, "tickets", record, size)), con
        con.close()
        engine.dispose()
    finally:
        for proc in procs:
            ls.stop_tree(proc)
        admin.cursor().execute("DROP DATABASE IF EXISTS bench_list WITH (FORCE)")
        admin.close()
        pg.stop()


def keep_changing(con, stop: threading.Event) -> None:
    """Rewrite the newest ticket of mgr_01 twice a second, so every poll finds one changed ticket."""
    n = 0
    while not stop.wait(0.5):
        n += 1
        con.cursor().execute(
            "UPDATE tickets SET data = jsonb_set(data, '{ticket,question}', to_jsonb(%s::text)) "
            "WHERE ticket_id = (SELECT ticket_id FROM tickets WHERE created_by = 'mgr_01' ORDER BY seq DESC LIMIT 1)", (f"câu đổi lần {n}",))


def measure(args) -> None:
    """Leave one tab of each kind open; the floor (1 ticket) tells what the page costs without a list to speak of."""
    def tab(port: int, who: str) -> list[dict]:
        out = subprocess.run(["node", str(HERE / "poll.mjs"), who, str(args.polls), ",".join(map(str, args.slow))],
                             env={**os.environ, "PORT": str(port), "POLL": str(POLL_MS)}, capture_output=True, text=True, encoding="utf-8")
        if out.returncode:
            raise SystemExit(f"poll.mjs failed: {out.stdout} {out.stderr}")
        return [json.loads(line) for line in out.stdout.splitlines()]

    rows = []
    with app(args.tags) as (fill, con), ThreadPoolExecutor(len(PEOPLE) * len(args.tags)) as pool:
        for size, changing in ((args.size, args.changing),) if args.only else ((1, False), (args.size, False), (args.size, True)):
            fill(size)
            stop = threading.Event()
            toucher = threading.Thread(target=keep_changing, args=(con, stop), daemon=True)
            if changing:
                toucher.start()
            people = (args.only, args.only) if args.only else PEOPLE  # one case, two tabs of each web
            tabs = [(n, tag, who) for who in people for n, tag in enumerate(args.tags)]
            for (_, tag, who), lines in zip(tabs, pool.map(lambda t: tab(WEB_PORT + t[0], t[2]), tabs)):
                for line in lines:
                    rows.append({"tag": tag, "tickets": size, "changing": changing, "who": who, **line})
                    print(" ".join(f"{k}={v}" for k, v in rows[-1].items()))
            stop.set()
            if changing:
                toucher.join()
    (HERE / args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def same(args) -> None:
    """Compare after every change, once per seed, then once more with a planted fault that must be caught."""
    with app([args.tag]) as (fill, con):
        for seed, broken in [*((seed, False) for seed in args.seeds), (args.seeds[0], True)]:
            fill(40)
            print(f"seed {seed}{' · with a planted fault' if broken else ''}:", compare(con, args.steps, seed, broken))


def compare(con, steps: int, seed: int, broken: bool) -> str:
    """Random changes in the database; after each one, a random user's tab must hold what the server would send afresh."""
    dice, statuses, differ, left = random.Random(seed), {}, 0, 0
    env = {**os.environ, "PORT": str(WEB_PORT)} | ({"BREAK": "1"} if broken else {})
    web = subprocess.Popen(["node", str(HERE / "same.mjs")], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    cur, one, who = con.cursor(), "ticket_id = (SELECT ticket_id FROM tickets ORDER BY random() LIMIT 1)", "ana_all"
    for step in range(steps):
        change = dice.choice(("nothing", "nothing", "question", "status", "delete", "create"))
        if change == "question":
            cur.execute(f"UPDATE tickets SET data = jsonb_set(data, '{{ticket,question}}', to_jsonb(%s::text)) WHERE {one}", (f"câu {step}",))
        elif change == "status":
            new = dice.choice(("rejected", "published"))
            cur.execute(f"UPDATE tickets SET status = %s, data = jsonb_set(jsonb_set(data, '{{ticket,status}}', to_jsonb(%s::text)), '{{ticket,feedback}}', '\"x\"') WHERE {one}", (new, new))
        elif change == "delete":
            cur.execute(f"DELETE FROM tickets WHERE {one}")
        elif change == "create":
            new = str(uuid4())
            cur.execute("INSERT INTO tickets (ticket_id, created_by, status, created_at, data) SELECT %s, created_by, status, now(), jsonb_set(data, '{ticket,ticket_id}', to_jsonb(%s::text)) FROM tickets ORDER BY random() LIMIT 1", (new, new))
        if dice.random() < 0.3:  # the same tab signs in as someone else
            who = dice.choice(("ana_all", "mgr_01", "ana_mkt"))
        web.stdin.write(who + "\n")
        web.stdin.flush()
        answer = json.loads(web.stdout.readline())
        statuses[answer["status"]] = statuses.get(answer["status"], 0) + 1
        differ, left = differ + (not answer["same"]), answer["tickets"]
    web.stdin.close()
    web.wait()
    return f"{steps} steps, answers {statuses}, {left} tickets at the end, lists that differ: {differ}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest="job", required=True)
    one = jobs.add_parser("build")
    one.add_argument("tag")
    one.add_argument("--web", type=Path, default=ROOT / "web")
    two = jobs.add_parser("measure")
    two.add_argument("--tags", nargs="+", default=["before", "after"])
    two.add_argument("--size", type=int, default=1000)
    two.add_argument("--polls", type=int, default=6)
    two.add_argument("--slow", type=int, nargs="+", default=[1, 4], help="CPU slowed down this many times")
    two.add_argument("--only", choices=PEOPLE, help="one case with a larger sample: two tabs of this person")
    two.add_argument("--changing", action="store_true", help="with --only: a ticket changes before every poll")
    two.add_argument("--out", default="results.json")
    three = jobs.add_parser("same")
    three.add_argument("--tag", default="after")
    three.add_argument("--steps", type=int, default=300)
    three.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    args = parser.parse_args()
    began = time.monotonic()
    if args.job == "build":
        build(args.tag, args.web.resolve())
    else:
        {"measure": measure, "same": same}[args.job](args)
    print(f"{args.job}: {time.monotonic() - began:.0f} s")


if __name__ == "__main__":
    main()
