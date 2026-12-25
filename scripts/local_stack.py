"""Bật cả app với backend THẬT trên máy không có Docker: Postgres portable + FastAPI + web, Ctrl+C hoặc đóng cửa sổ là tắt hết.

    .venv/Scripts/python.exe scripts/local_stack.py            # http://localhost:3000/manager
    .venv/Scripts/python.exe scripts/local_stack.py --fresh    # như trên, xoá mọi ticket cũ trước khi bật
    .venv/Scripts/python.exe scripts/local_stack.py --llm-cache readwrite   # câu đã ghi thì phát lại $0, câu mới mới gọi LLM
    .venv/Scripts/python.exe scripts/local_stack.py --login    # hiện trang giới thiệu + màn đăng nhập như bản deploy

Mở /manager hoặc /analyst là vào thẳng (tự đăng nhập user demo), 2 tab = 2 vai.

- 1 cụm Postgres (chỉ nghe 127.0.0.1) chứa 3 database marketing / sales / tickets, seed từ đúng các file `db/*/init` mà
  docker compose dùng. Lần đầu tự tạo ở `data/local_pg/` (gitignore), mật khẩu sinh ngẫu nhiên nằm cùng chỗ.
- LLM lấy từ `.env` → mỗi câu hỏi TỐN TIỀN THẬT (~$0.001). Docker vẫn là cách chính: docs/SETUP.md.
- Postgres portable: giải nén bản "binaries" của EDB vào D:/tools/postgres16 (hoặc chỉ chỗ khác bằng --pg-bin).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
HOME = ROOT / "data" / "local_pg"
CLUSTER = HOME / "cluster"
SECRETS = HOME / "secrets.json"
SUPERUSER = "postgres"
EXE = ".exe" if os.name == "nt" else ""
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Postgres:
    def __init__(self, pg_bin: Path, port: int) -> None:
        self.bin, self.port = pg_bin, port
        self.pw: dict[str, str] = json.loads(SECRETS.read_text("utf-8")) if SECRETS.exists() else {}

    def tool(self, name: str) -> str:
        return str(self.bin / f"{name}{EXE}")

    def psql(self, db: str, sql: str, **variables: str) -> None:
        args = [self.tool("psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", str(self.port),
                "-U", SUPERUSER, "-d", db]
        for key, value in variables.items():
            args += ["-v", f"{key}={value}"]
        env = {**os.environ, "PGPASSWORD": self.pw["superuser"], "PGCLIENTENCODING": "UTF8"}
        subprocess.run(args, input=sql.encode("utf-8"), env=env, check=True, stdout=subprocess.DEVNULL)

    def start(self) -> None:
        first = not SECRETS.exists()
        if first:
            self._init_cluster()
        elif self._running():
            time.sleep(2)  # vừa tắt app xong thì Postgres có thể đang tắt dở
            if self._running():
                return  # lần chạy trước bị tắt ngang nên Postgres còn sống: dùng tiếp
        log = HOME / "postgres.log"
        subprocess.run(
            [self.tool("pg_ctl"), "start", "-w", "-D", str(CLUSTER), "-l", str(log),
             "-o", f"-p {self.port} -c listen_addresses=127.0.0.1"],
            # Tách khỏi cửa sổ cmd: bấm X thì Windows không giết ngang Postgres nữa, on_window_close tắt nó đàng hoàng. Bị giết ngang thì
            # lần mở sau mất 7–15 giây rà lại dữ liệu (đo 2026-12-25).
            check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
        )
        if first:
            self._seed()
            SECRETS.write_text(json.dumps(self.pw), "utf-8")  # ghi cuối cùng: seed hỏng giữa chừng → lần sau làm lại

    def _running(self) -> bool:
        return subprocess.run([self.tool("pg_ctl"), "status", "-D", str(CLUSTER)], stdout=subprocess.DEVNULL).returncode == 0

    def _init_cluster(self) -> None:
        if CLUSTER.exists():  # lần trước hỏng trước khi seed xong, chưa có gì để giữ
            shutil.rmtree(CLUSTER)
        HOME.mkdir(parents=True, exist_ok=True)
        self.pw = {name: secrets.token_hex(16) for name in ("superuser", "marketing", "sales", "tickets")}
        pwfile = HOME / "pw.tmp"
        pwfile.write_text(self.pw["superuser"], "utf-8")
        try:
            subprocess.run(
                [self.tool("initdb"), "-D", str(CLUSTER), "-U", SUPERUSER, "-A", "scram-sha-256", f"--pwfile={pwfile}",
                 "-E", "UTF8", "--locale=C"],
                check=True, stdout=subprocess.DEVNULL,
            )
        finally:
            pwfile.unlink()

    def _seed(self) -> None:
        for domain in ("marketing", "sales"):
            self.psql("postgres", f"CREATE DATABASE {domain};")
            for path in sorted((ROOT / "db" / domain / "init").iterdir()):
                text = path.read_text("utf-8")
                if path.suffix == ".sh":  # tạo reader: lấy đúng khối SQL trong heredoc
                    text = re.search(r"<<'EOSQL'\r?\n(.*?)\r?\nEOSQL", text, re.S).group(1) + "\n"
                    self.psql(domain, text, reader_user=f"{domain}_reader", reader_password=self.pw[domain])
                else:
                    self.psql(domain, text)
        self.psql("postgres", f"CREATE ROLE tickets_app LOGIN PASSWORD '{self.pw['tickets']}';")
        self.psql("postgres", "CREATE DATABASE tickets OWNER tickets_app;")

    def stop(self) -> None:
        subprocess.run([self.tool("pg_ctl"), "stop", "-D", str(CLUSTER), "-m", "fast"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)

    def backend_env(self) -> dict[str, str]:
        env = {"TICKET_DB_URL": f"postgresql://tickets_app:{self.pw['tickets']}@127.0.0.1:{self.port}/tickets"}
        for domain in ("marketing", "sales"):
            env |= {
                f"{domain.upper()}_DB_HOST": "127.0.0.1",
                f"{domain.upper()}_DB_PORT": str(self.port),
                f"{domain.upper()}_DB_NAME": domain,
                f"{domain.upper()}_DB_READER_USER": f"{domain}_reader",
                f"{domain.upper()}_DB_READER_PASSWORD": self.pw[domain],
            }
        return env


def stop_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":  # next dev đẻ thêm tiến trình con: terminate() chỉ giết cha
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL)
    else:
        proc.terminate()


def on_window_close(stop: Callable[[], None]) -> object:
    """Gọi ``stop`` khi cửa sổ cmd bị đóng bằng nút X, hoặc khi đăng xuất / tắt máy (Windows cho khoảng 5 giây).

    Ctrl+C không qua đây, nó vẫn là KeyboardInterrupt. Giữ lại giá trị trả về: Python dọn nó đi thì Windows gọi vào chỗ trống.
    """
    if os.name != "nt":
        return None

    def handler(event: int) -> bool:
        if event not in (2, 5, 6):  # CTRL_CLOSE, CTRL_LOGOFF, CTRL_SHUTDOWN
            return False
        stop()
        return True

    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)(handler)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(callback, True)
    return callback


def wait_ready(urls: list[str], procs: list[subprocess.Popen], limit: float = 120) -> bool:
    """Mở thử từng địa chỉ tới khi trả lời. Với `next dev` đây cũng là lúc dịch trang, nên lần mở đầu của Khuê không phải chờ nữa."""
    end = time.monotonic() + limit
    for url in urls:
        while True:
            if time.monotonic() > end or any(p.poll() is not None for p in procs):
                return False
            try:
                urllib.request.urlopen(url, timeout=60).close()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
    return True


def llm_cache_env(mode: str) -> dict[str, str]:
    """Dùng chung kho bản ghi với eval (gitignore), để câu nào eval đã trả tiền thì ở đây chạy $0."""
    if mode == "off":
        return {}
    return {"LLM_CACHE": mode, "LLM_CACHE_DIR": str(ROOT / "eval" / ".llm_cache"),
            "PLANNER_RAG_EMBED_CACHE_DIR": str(ROOT / "eval" / ".embed_cache")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fresh", action="store_true", help="xoá mọi ticket đã lưu trước khi bật")
    parser.add_argument("--llm-cache", choices=("off", "readwrite", "replay"), default="off",
                        help="readwrite = câu đã ghi thì $0, câu mới gọi LLM rồi ghi lại; replay = chỉ câu đã ghi")
    parser.add_argument("--login", action="store_true", help="hiện màn đăng nhập (mặc định: tự đăng nhập user demo của màn đang mở)")
    parser.add_argument("--pg-bin", type=Path, default=Path("D:/tools/postgres16/pgsql/bin"))
    parser.add_argument("--pg-port", type=int, default=5436)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=3000)
    args = parser.parse_args()

    if not (args.pg_bin / f"postgres{EXE}").exists():
        parser.error(f"không thấy Postgres ở {args.pg_bin} (xem đầu file)")
    for name, port in (("API", args.api_port), ("web", args.web_port)):
        if port_open(port):
            parser.error(f"cổng {port} ({name}) đang có chương trình khác dùng, tắt nó hoặc đổi cổng")

    pg = Postgres(args.pg_bin, args.pg_port)
    procs: list[subprocess.Popen] = []
    began = time.monotonic()
    _keep = on_window_close(pg.stop)
    try:
        print("Đang mở, khoảng 15 giây…")
        # Web không cần Postgres: bật trước để 2 bên cùng khởi động.
        web_env = {**os.environ, "NEXT_PUBLIC_USE_MOCK": "0", "NEXT_PUBLIC_AUTO_LOGIN": "0" if args.login else "1",
                   "BACKEND_URL": f"http://127.0.0.1:{args.api_port}"}
        procs.append(subprocess.Popen(
            ["node", "node_modules/next/dist/bin/next", "dev", "-H", "localhost", "-p", str(args.web_port)], cwd=WEB, env=web_env,
        ))
        pg.start()
        if args.fresh:
            pg.psql("tickets", "SET client_min_messages = warning; DROP TABLE IF EXISTS tickets;")  # app tự tạo lại khi có request đầu tiên
        print(f"Postgres   127.0.0.1:{args.pg_port}{' · đã xoá ticket cũ' if args.fresh else ''}")
        api_env = {**os.environ, **pg.backend_env(), **llm_cache_env(args.llm_cache), "LANGCHAIN_TRACING_V2": "false", "PYTHONUTF8": "1"}
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(args.api_port)],
            cwd=ROOT, env=api_env,
        ))
        web = f"http://localhost:{args.web_port}"
        if wait_ready([f"{web}/manager", f"{web}/analyst", f"http://127.0.0.1:{args.api_port}/openapi.json"], procs):
            print(f"\nSẵn sàng sau {time.monotonic() - began:.0f} giây. Tắt: Ctrl+C hoặc đóng cửa sổ này.")
        print(f"Manager    http://localhost:{args.web_port}/manager{'   (mã 1111 · mật khẩu demo123)' if args.login else ''}")
        print(f"Analyst    http://localhost:{args.web_port}/analyst{'   (mã 2222 · mật khẩu demo123)' if args.login else ''}")
        while all(p.poll() is None for p in procs):
            time.sleep(1)
        print("1 tiến trình đã dừng, tắt phần còn lại.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for proc in procs:
            stop_tree(proc)
        pg.stop()


if __name__ == "__main__":
    raise SystemExit(main())
