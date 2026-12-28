"""Open the app of this branch with the shop page on: http://localhost:3017/manager?as=shop_01. Own ports, own Postgres, $0 (no LLM key needed).

    D:/projects/Dreams/MeshQuery/.venv/Scripts/python.exe poc/2026-12-28-shop-page/open_app.py [--home C:/Users/S16/mesh-check/shop-app]

Stop: Ctrl+C, or create a file named STOP in the home folder.
"""

import _thread
import argparse
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import local_stack  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--home", type=Path, default=Path("C:/Users/S16/mesh-check/shop-app"), help="Postgres and the shops are kept here")
home = parser.parse_args().home.resolve()
stop = home / "STOP"
home.mkdir(parents=True, exist_ok=True)
stop.unlink(missing_ok=True)
os.chdir(ROOT)
os.environ.update(SHOP_PAGE="1", SHOP_DIR=str(home / "shops"))
local_stack.HOME, local_stack.CLUSTER, local_stack.SECRETS = home / "pg", home / "pg" / "cluster", home / "pg" / "secrets.json"


def watch() -> None:
    while not stop.exists():
        time.sleep(0.5)
    _thread.interrupt_main()


threading.Thread(target=watch, daemon=True).start()
print("Trang tiền rò: http://localhost:3017/manager?as=shop_01", flush=True)
sys.argv = ["local_stack.py", "--llm-cache", "replay", "--pg-port", "5449", "--api-port", "8017", "--web-port", "3017"]
raise SystemExit(local_stack.main())
