"""Thử đầu-cuối $0: API thật + Postgres tạm (ổ C, tự xoá), LLM chỉ phát lại câu đã ghi, cờ khung câu bật.

    python poc/2026-12-25-question-frames/check_app.py

Câu dưới đây (AR12 N03) chỉ được ghi ở tháng 11. Tháng khác mà ra plan ở chế độ replay = app trả lời bằng khung đã nhớ, không cần LLM.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QUESTION = "roas doi soat thuc te thang {}/2026 cua Google la bao nhieu"


def call(base, path, body=None, token=None):
    request = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


class Api:
    def __init__(self, port, db_url, log):
        self.base, self.port, self.log = f"http://127.0.0.1:{port}", port, log
        self.env = {**os.environ, "TICKET_DB_URL": db_url, "PLANNER_QUESTION_FRAMES": "1", "LLM_CACHE": "replay", "LLM_CACHE_DIR": str(ROOT / "eval/.llm_cache"),
                    "PLANNER_RAG_EMBED_CACHE_DIR": str(ROOT / "eval/.embed_cache"), "LANGCHAIN_TRACING_V2": "false", "PYTHONUTF8": "1"}

    def __enter__(self):
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
                                        cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log)
        for _ in range(300):
            try:
                urllib.request.urlopen(self.base + "/health", timeout=2).close()
                return self
            except OSError:
                time.sleep(0.1)
        raise SystemExit("API không lên")

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait(20)

    def token(self, user):
        status, body = call(self.base, "/api/v1/auth/login", {"username": user, "password": "demo123"})
        if status != 200:
            raise SystemExit(f"không đăng nhập được {user}: {status} {body}")
        return body["access_token"]

    def ask(self, month):
        started = time.perf_counter()
        status, body = call(self.base, "/api/v1/tickets", {"question": QUESTION.format(month)}, self.token("mgr_01"))
        seconds = time.perf_counter() - started
        ticket = body.get("ticket") or {}
        plan = call(self.base, f"/api/v1/tickets/{ticket['ticket_id']}/plan", token=self.token("ana_all"))[1] if ticket.get("status") == "awaiting_plan_approval" else {}
        plan = plan.get("plan", plan)
        said = plan.get("params", {}).get("period_start") or json.dumps(body, ensure_ascii=False)[:220]
        print(f"   tháng {month}: {status} {ticket.get('status')} · {said} · {seconds:.2f}s", flush=True)
        return status, ticket, plan

    def counts(self):
        return call(self.base, "/api/v1/monitor/pipeline", token=self.token("ana_all"))[1]


def main(args):
    home = Path(tempfile.mkdtemp(prefix="frames_pg_"))
    pg = [str(args.pg_bin / "pg_ctl"), "-D", str(home / "db")]
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "check": True}
    subprocess.run([str(args.pg_bin / "initdb"), "-D", str(home / "db"), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-sync"], **quiet)
    subprocess.run([*pg, "start", "-w", "-l", str(home / "pg.log"), "-o", f"-p {args.pg_port} -c listen_addresses=127.0.0.1"], **quiet)
    url = f"postgresql://postgres@127.0.0.1:{args.pg_port}/postgres"
    ok = []
    try:
        if args.pytest:
            ok.append(subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_services/test_ticket_repository.py", "-W", "ignore"], cwd=ROOT,
                                     env={**os.environ, "TICKET_DB_URL": url}).returncode == 0)
        with open(home / "api.log", "w", encoding="utf-8") as log:
            with Api(args.api_port, url, log) as api:
                print("1. Tháng 9 khi chưa nhớ gì (chưa ghi → phải báo lỗi replay)")
                ok.append(api.ask(9)[0] >= 400)
                print("2. Tháng 11 (đã ghi) rồi tháng 9")
                ok += [api.ask(11)[2]["params"]["period_start"] == "2026-11-01", api.ask(9)[2]["params"]["period_start"] == "2026-09-01"]
                print("   monitor:", json.dumps(api.counts(), ensure_ascii=False)[:400])
            with Api(args.api_port, url, log) as api:
                print("3. Tắt mở lại API: tháng 8, 10, và tháng 5 (không có dữ liệu)")
                ticket, plan = api.ask(8)[1:]
                ok += [plan["params"]["period_start"] == "2026-08-01", api.ask(10)[2]["params"]["period_start"] == "2026-10-01",
                       api.ask(5)[1].get("status") == "needs_clarification"]
                print("4. Analyst từ chối plan tháng 8 → quên khung → tháng 9 lại cần LLM")
                status, _ = call(api.base, f"/api/v1/tickets/{ticket['ticket_id']}/plan/decision",
                                 {"action": "reject", "revision": 1, "feedback": "Sai chỉ số"}, api.token("ana_all"))
                ok += [status == 200, api.ask(9)[0] >= 400]
    except Exception:
        print((home / "api.log").read_text(encoding="utf-8")[-3000:])
        raise
    finally:
        subprocess.run([*pg, "stop", "-m", "fast"], **quiet)
        shutil.rmtree(home, ignore_errors=True)
    print("ĐẠT" if all(ok) else f"HỎNG {ok}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, default=Path("D:/tools/postgres16/pgsql/bin"))
    parser.add_argument("--pg-port", type=int, default=5449)
    parser.add_argument("--api-port", type=int, default=8017)
    parser.add_argument("--pytest", action="store_true", help="chạy thêm test Postgres của kho ticket trên DB tạm")
    sys.exit(main(parser.parse_args()))
