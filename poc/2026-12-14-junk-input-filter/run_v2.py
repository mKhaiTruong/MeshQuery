"""POC vòng 2: lexicon A sửa 4 kiểu trùng từ. Chạy: python poc/2026-12-14-junk-input-filter/run_v2.py (cần pyyaml)."""
import importlib.util
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("v1", HERE / "run_poc.py")
v1 = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(v1)
except ModuleNotFoundError:  # numpy / sklearn không cần ở vòng 2
    import sys, types
    for m in ("numpy", "sklearn", "sklearn.linear_model", "sklearn.model_selection"):
        sys.modules.setdefault(m, types.ModuleType(m))
    sys.modules["sklearn.linear_model"].LogisticRegression = None
    sys.modules["sklearn.model_selection"].StratifiedKFold = sys.modules["sklearn.model_selection"].cross_val_predict = None
    spec.loader.exec_module(v1)

B = r"(?<![a-z0-9])"
E = r"(?![a-z0-9])"
SIGNALS = [s for s in v1.SIGNALS if s not in ("nam", "tuan")]
SIGNAL_RE = re.compile(B + "(?:" + "|".join(re.escape(s).replace(r"\ ", r"\s+") for s in SIGNALS) + ")" + E)
TIME_AFTER = r"(?:\d|nay|ngoai|truoc|roi|sau|toi|qua)"
PERIOD_RE = re.compile(
    B + r"(?:t\d{1,2}|q[1-4]|\d{1,2}/\d{2,4}|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)" + E
    + r"|" + B + r"may\s*\d|\d\s*may" + E
    + r"|" + B + r"nam\s*" + TIME_AFTER
    + r"|" + B + r"tuan\s*" + TIME_AFTER + r"|" + B + r"(?:theo|tung|moi|hang|cac)\s+tuan" + E
    + r"|(?:nam|thang|t\d{1,2}|quy|q[1-4])[\s./-]*20\d\d|[/.-]20\d\d"
)


def lexicon_junk(question: str) -> bool:
    text = v1.fold(question)
    return not (SIGNAL_RE.search(text) or PERIOD_RE.search(text))


rows = v1.load_cases()
out = {}
for name, fn in (("v1", v1.lexicon_junk), ("v2", lexicon_junk)):
    flags = [fn(r["question"]) for r in rows]
    fp = [r["id"] for r, f in zip(rows, flags) if f and r["label"] == "valid"]
    res = {"false_blocks": fp}
    for split in ("dev", "held_out", "held_out_v2"):
        for tier in ("easy", "medium", "hard"):
            sub = [(r, f) for r, f in zip(rows, flags) if r["split"] == split and r["label"] == "junk" and r["tier"] == tier]
            if sub:
                res[f"{split}/{tier}"] = f"{sum(f for _, f in sub)}/{len(sub)}"
    res["v2_cases"] = {r["id"]: ("CHẶN" if f else "lọt") for r, f in zip(rows, flags) if r["split"] == "held_out_v2"}
    out[name] = res
    print(name, json.dumps(res, ensure_ascii=False))
(HERE / "results_v2.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
