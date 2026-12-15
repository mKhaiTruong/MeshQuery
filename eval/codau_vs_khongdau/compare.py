"""So cặp có dấu / không dấu từ 1 file kết quả act_eval chạy trên cdkd_v1.yaml.

    python eval/codau_vs_khongdau/compare.py eval/codau_vs_khongdau/results/<run>.json [--markdown]

Đơn vị đếm = lượt (case × repeats). "Lật" = cặp mà bản có dấu PASS nhiều lượt hơn bản không dấu (và ngược lại).
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def _pairs(rows: list[dict]) -> dict[str, dict[str, dict]]:
    pairs: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        family, side = row["id"].rsplit("_", 1)
        pairs[family][side] = row
    broken = [family for family, sides in pairs.items() if set(sides) != {"CD", "KD"}]
    if broken:
        raise SystemExit(f"incomplete pairs: {broken}")
    return pairs


def _passes(row: dict) -> tuple[int, int]:
    return sum(bool(rep["pass"]) for rep in row["repeats"]), len(row["repeats"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("result")
    parser.add_argument("--markdown", action="store_true", help="print the per-pair flip table too")
    args = parser.parse_args()
    data = json.loads(Path(args.result).read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("cases") or data.get("results")
    pairs = _pairs(rows)

    totals = defaultdict(lambda: [0, 0, 0, 0])  # status → [cd_pass, cd_runs, kd_pass, kd_runs]
    worse, better = [], []
    for family, sides in sorted(pairs.items()):
        cd, kd = sides["CD"], sides["KD"]
        (cd_p, cd_n), (kd_p, kd_n) = _passes(cd), _passes(kd)
        for key in (cd["expected"], "TỔNG"):
            bucket = totals[key]
            bucket[0] += cd_p
            bucket[1] += cd_n
            bucket[2] += kd_p
            bucket[3] += kd_n
        if cd_p / cd_n > kd_p / kd_n:
            worse.append((family, cd, kd, cd_p, cd_n, kd_p, kd_n))
        elif cd_p / cd_n < kd_p / kd_n:
            better.append((family, cd, kd, cd_p, cd_n, kd_p, kd_n))

    print("| Nhãn | Có dấu | Không dấu | Chênh |")
    print("|---|---|---|---|")
    for key in ("ready", "needs_clarification", "unsupported", "TỔNG"):
        if key not in totals:
            continue
        cd_p, cd_n, kd_p, kd_n = totals[key]
        cd_rate, kd_rate = cd_p / cd_n, kd_p / kd_n
        print(f"| {key} | {cd_p}/{cd_n} = {cd_rate:.1%} | {kd_p}/{kd_n} = {kd_rate:.1%} | {(kd_rate - cd_rate) * 100:+.1f} điểm % |")
    print(f"\nCặp tệ đi khi bỏ dấu: {len(worse)} · tốt lên: {len(better)} · không đổi: {len(pairs) - len(worse) - len(better)}")
    if args.markdown:
        for title, items in (("Tệ đi khi bỏ dấu", worse), ("Tốt lên khi bỏ dấu", better)):
            if not items:
                continue
            print(f"\n**{title}**\n\n| Cặp | Nhãn | CD | KD | Bản không dấu → app trả |")
            print("|---|---|---|---|---|")
            for family, cd, kd, cd_p, cd_n, kd_p, kd_n in items:
                got = ", ".join(sorted({rep["kind"] for rep in kd["repeats"] if not rep["pass"]})) or "-"
                print(f"| {family.removeprefix('CDKD_')} | {cd['expected']} | {cd_p}/{cd_n} | {kd_p}/{kd_n} | {got}: {kd['question'][:70]} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
