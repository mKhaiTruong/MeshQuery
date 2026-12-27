"""Pick the ladder questions the app should refuse but asks back about, for press.py. Usage: python make_clicks.py <clicks.yaml> <report.json> ..."""
import json
import sys
from pathlib import Path

import yaml

cases = [case for path in sys.argv[2:] for case in json.loads(Path(path).read_text(encoding="utf-8"))["cases"]]
picked = [{"source_id": case["id"], "question": case["question"]} for case in cases
          if case["expected"] == "unsupported" and any(run["status"] == "needs_clarification" for run in case["repeats"])]
Path(sys.argv[1]).write_text(yaml.safe_dump({"cases": picked}, allow_unicode=True), encoding="utf-8")
print(len(picked))
