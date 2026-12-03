"""Apply issue #76's additive seed to the LOCAL Compose databases, including existing volumes.

Fresh databases automatically execute the same SQL files from docker-entrypoint-initdb.d.
This loader runs only those additive files, never the original schema/seed, and does not use LLMs.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ("marketing", "sales")


def apply_seed(domain: str) -> None:
    """Run an insert-only SQL transaction as the local Compose loader, not as the application reader."""
    sql_path = ROOT / "db" / domain / "init" / "03_seed_aug_nov.sql"
    command = [
        "docker", "compose", "--env-file", str(ROOT / ".env.db"),
        "exec", "-T", f"{domain}_db", "psql", "-X", "-v", "ON_ERROR_STOP=1",
        "--username", f"{domain}_loader", "--dbname", domain,
    ]
    subprocess.run(command, cwd=ROOT, input=sql_path.read_bytes(), check=True)
    print(f"Applied {domain}: {sql_path.relative_to(ROOT)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", choices=(*DOMAINS, "all"), default="all")
    args = parser.parse_args()
    for domain in DOMAINS if args.domain == "all" else (args.domain,):
        apply_seed(domain)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
