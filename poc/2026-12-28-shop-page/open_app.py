"""Open the app of this branch with the shop page on: http://localhost:3017/manager?as=shop_01. Own ports, own Postgres, $0 unless --ai readwrite.

    D:/projects/Dreams/MeshQuery/.venv/Scripts/python.exe poc/2026-12-28-shop-page/open_app.py [--ai replay|readwrite|fake]

Stop: Ctrl+C, or create a file named STOP in the home folder.
"""

import _thread
import argparse
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import local_stack  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--ai", choices=["replay", "readwrite", "fake"], default="replay", help="replay: only questions asked before, $0. readwrite: the real AI, new questions cost money. fake: a local stand-in that knows --answers, $0")
parser.add_argument("--answers", type=Path, default=Path(__file__).resolve().parents[1] / "2026-12-28-shop-in-manager" / "answers.json")
parser.add_argument("--home", type=Path, default=Path("C:/Users/S16/mesh-check/shop-app"), help="Postgres and the shops are kept here")
args = parser.parse_args()
home = args.home.resolve()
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
sys.argv = ["local_stack.py", "--llm-cache", "readwrite" if args.ai == "readwrite" else "replay", "--pg-port", "5449", "--api-port", "8017", "--web-port", "3017"]
if args.ai != "fake":
    # This folder has no .env: model settings and the key are read from the main one and handed to the API process only.
    keep = re.compile(r"LLM_PROVIDER|OPENAI_TEMPERATURE|LLM_BASE_URL|MODEL_[A-Z]+|EMBEDDING_MODEL|LLM_MAX_TOKENS|PLANNER_[A-Z_]+|OPENROUTER_API_KEY|OPENAI_API_KEY")
    settings = {name: value for name, value in dotenv_values("D:/projects/Dreams/MeshQuery/.env").items() if value is not None and keep.fullmatch(name)}
    if args.ai == "readwrite" and not settings.get("OPENROUTER_API_KEY"):
        raise SystemExit("No OPENROUTER_API_KEY in D:/projects/Dreams/MeshQuery/.env")
    usual = local_stack.llm_cache_env
    local_stack.llm_cache_env = lambda mode: {**settings, **usual(mode), "LLM_CACHE_DIR": "C:/Users/S16/mesh-check/out/shop/llm"}
    raise SystemExit(local_stack.main())
FAKE_AI = "D:/projects/Dreams/MeshQuery/.claude/memory/analyst-check/fake_ai.py"
local_stack.llm_cache_env = lambda _mode: {
    "LLM_CACHE": "", "LLM_BASE_URL": "http://127.0.0.1:8099/v1", "OPENROUTER_API_KEY": "fake", "OPENAI_API_KEY": "fake",  # nothing can leave this machine
    "PLANNER_DECISION_MODEL": "", "PLANNER_RAG_EXAMPLES": "0", "PLANNER_RAG_KNOWLEDGE": "0",
}
fake = subprocess.Popen([sys.executable, FAKE_AI], env={**os.environ, "FAKE_AI": str(args.answers.resolve())}, stdout=(home / "fake_ai.txt").open("w"))
try:
    raise SystemExit(local_stack.main())
finally:
    fake.terminate()
