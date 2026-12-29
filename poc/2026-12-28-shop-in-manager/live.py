"""Ask the real AI about a shop's own files, through the real API, and compare with the numbers worked out from the CSV.

    python live.py --files <folder of chat_files.py> --cache readwrite     (~14 questions, about $0.02; replay = $0)

Model settings come from the main .env; answers are recorded in --cache-dir, so a second run can replay them.
"""

import argparse
import json
import os
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--files", type=Path, required=True)
parser.add_argument("--cache", choices=["readwrite", "replay"], default="replay")
parser.add_argument("--cache-dir", default="C:/Users/S16/mesh-check/out/shop/llm")
parser.add_argument("--env", default="C:/projects/Dreams/MeshQuery/.env")
args = parser.parse_args()
keep = re.compile(r"LLM_PROVIDER|OPENAI_TEMPERATURE|LLM_BASE_URL|MODEL_[A-Z]+|EMBEDDING_MODEL|LLM_MAX_TOKENS|PLANNER_[A-Z_]+|OPENROUTER_API_KEY|OPENAI_API_KEY")
os.environ.update({name: value for name, value in dotenv_values(args.env).items() if value is not None and keep.fullmatch(name)})
shops = tempfile.mkdtemp(prefix="shop-live-")
os.environ.update(SHOP_PAGE="1", SHOP_DIR=shops, LLM_CACHE=args.cache, LLM_CACHE_DIR=args.cache_dir, TICKET_DB_URL="", QUESTION_FRAMES="0")

from fastapi.testclient import TestClient  # noqa: E402

from src.main import app  # noqa: E402
from src.services import auth  # noqa: E402

want = json.loads((args.files / "expected.json").read_text(encoding="utf-8"))
SEP, OCT = want["09/2026"], want["10/2026"]
# question → total expected, "ask" (a question back or a choice) or "no" (refused)
CASES = [
    ("chi phí quảng cáo tháng 10/2026", OCT["spend"]), ("tháng 9/2026 tôi đốt bao nhiêu tiền quảng cáo", SEP["spend"]), ("doanh thu đối soát tháng 10/2026", OCT["earned"]),
    ("doanh thu quy gán tháng 10/2026", OCT["spend"] * 4), ("tổng chi phí ads từ tháng 9 đến tháng 10/2026", SEP["spend"] + OCT["spend"]), ("chi phí quảng cáo facebook tháng 10/2026", 62_000_000),
    ("chi phi quang cao google thang 10/2026", 15_500_000), ("roas đối soát tháng 10/2026", None), ("top 2 chiến dịch tốn tiền nhất tháng 10/2026", None),
    ("chi phí quảng cáo tháng 11/2026", "ask"), ("chi phí quảng cáo tháng 8/2026", "ask"), ("chi phí tháng này", "ask"), ("chi phí quảng cáo tiktok tháng 10/2026", "no"), ("lợi nhuận tháng 10/2026", "no"),
]
owner, analyst = auth.bearer_headers("shop_01"), auth.bearer_headers("ana_all")


def main() -> int:
    with TestClient(app) as http:
        for kind in ("ads", "orders"):
            http.post("/api/v1/shop/files", params={"kind": kind}, content=(args.files / f"{kind}.csv").read_bytes(), headers=owner)
        assert "shop" in http.post("/api/v1/shop/read", json={}, headers=owner).json()

        def one(case: tuple) -> bool:
            question, expected = case
            view = http.post("/api/v1/tickets", json={"question": question}, headers=owner).json()
            status, error = view["ticket"]["status"], view.get("error") or {}
            if status != "awaiting_plan_approval":
                ok = expected == {"needs_clarification": "ask", "unsupported": "no"}.get(status)
                print("OK  " if ok else "SAI ", question, "→", status, "|", error.get("message"), error.get("suggestions"), flush=True)
                return ok
            done = http.post(f"/api/v1/tickets/{view['ticket']['ticket_id']}/plan/decision", json={"action": "approve", "revision": 1}, headers=analyst).json()
            report = done["draft_report"]
            table = report["evidence"]["metric_table"] if report else None
            total = sum(Decimal(row["value"]) for row in table["rows"]) if table else None
            ok = report is not None and (expected is None or total == expected)
            print("OK  " if ok else "SAI ", question, "→", total, f"(CSV: {expected})", "|", " ".join((report or {}).get("summary", str(done.get("error"))).split())[:260], flush=True)
            return ok

        with ThreadPoolExecutor(4) as pool:
            good = sum(pool.map(one, CASES))
        http.delete("/api/v1/shop", headers=owner)
    print(f"{good}/{len(CASES)}")
    return good != len(CASES)


if __name__ == "__main__":
    raise SystemExit(main())
