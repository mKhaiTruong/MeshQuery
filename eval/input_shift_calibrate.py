"""Hiệu chuẩn ngưỡng tín hiệu lệch phân phối (src/agents/input_shift.py), $0: chỉ đọc embed cache của eval.

Mỗi câu eval (đã normalize như lúc few-shot search) → top-1 cosine với few-shot bank → phân phối theo bộ và vùng
low / mid / high. Câu không có trong cache bị bỏ (normalizer đổi chữ sau lần cache) — không gọi API.

    python eval/input_shift_calibrate.py [--cache eval/.embed_cache/openai_text-embedding-3-small.sqlite]
        [--model openai/text-embedding-3-small] [--low 0.45] [--high 0.60]

Kết quả 2026-12-21 (low < 0.45 ≤ mid < 0.60 ≤ high): AR12 n=45 low 4% / mid 9% / high 87%; HO1 n=69 low 25% /
mid 58% / high 17%; CDKD n=32 6 / 25 / 69%; VTDD n=75 9 / 17 / 73%. HO1 = câu kiểu người dùng thật, đúng bộ từng thấp
hơn AR12 −19.8 điểm % → alert `input_shift_low` đặt ở 35% low (trên mức HO1).
"""

import argparse
import json
import sqlite3
import statistics
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agents import input_shift  # noqa: E402
from src.agents.embedding_cache import cache_key  # noqa: E402
from src.agents.example_retriever import _cosine, load_examples  # noqa: E402
from src.agents.question_aliases import normalize_question  # noqa: E402

DATASETS = {
    "AR12": "eval/ar12/planner_unseen_v2.yaml",
    "HO1": "eval/ho1/ho1_v1.yaml",
    "CDKD": "eval/codau_vs_khongdau/cdkd_v1.yaml",
    "VTDD": "eval/viettat_vs_daydu/vtdd_v1.yaml",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", default=str(ROOT / "eval/.embed_cache/openai_text-embedding-3-small.sqlite"))
    parser.add_argument("--model", default="openai/text-embedding-3-small", help="tên model trong khoá cache")
    parser.add_argument("--low", type=float, default=input_shift.LOW)
    parser.add_argument("--high", type=float, default=input_shift.HIGH)
    args = parser.parse_args()
    db = sqlite3.connect(args.cache)

    def vector(text: str) -> list[float] | None:
        row = db.execute("SELECT vector FROM embeddings WHERE key = ?", (cache_key(args.model, text),)).fetchone()
        return json.loads(row[0]) if row else None

    bank = [v for v in (vector(e.question) for e in load_examples()) if v]
    if not bank:
        raise SystemExit("few-shot bank không có trong cache: sai --model / --cache?")
    print(f"bank: {len(bank)} vector · low < {args.low} ≤ mid < {args.high} ≤ high\n")
    print(f"{'bộ':<6}{'n':>5}{'bỏ':>5}{'p5':>7}{'p50':>7}{'low':>7}{'mid':>7}{'high':>7}")
    for name, path in DATASETS.items():
        scores, missed = [], 0
        for case in yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["cases"]:
            question = case["ticket"]["question"]
            v = vector(normalize_question(question)) or vector(question)
            if v is None:
                missed += 1
                continue
            scores.append(max(_cosine(v, b) for b in bank))
        if not scores:
            print(f"{name:<6}{0:>5}{missed:>5}")
            continue
        zones = [("low" if s < args.low else "mid" if s < args.high else "high") for s in scores]
        share = {z: f"{zones.count(z) / len(zones):.0%}" for z in ("low", "mid", "high")}
        p5 = sorted(scores)[int(0.05 * len(scores))]
        print(f"{name:<6}{len(scores):>5}{missed:>5}{p5:>7.3f}{statistics.median(scores):>7.3f}"
              f"{share['low']:>7}{share['mid']:>7}{share['high']:>7}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
