"""So cặp (paired benchmark) từ 1 file kết quả act_eval: CDKD (có dấu / không dấu), VTDD (đầy đủ / viết tắt), …

    python eval/paired_compare.py <result.json> [--markdown]

Mỗi case có id `<family>_<side>`; mỗi family đúng 2 side. Side gốc (A) = side của case đứng trước trong file
(dataset luôn ghi bản gốc trước), side biến thể (B) = side còn lại. Nhãn cột lấy từ `style` của row.

Đơn vị đếm = lượt (case × repeats). "Tệ đi" = family mà B PASS ít lượt (tỉ lệ) hơn A.
**Flake** (chỉ khi repeats ≥ 2) = case mà các lượt cho output KHÁC nhau (kind + planner_analysis), kể cả khi các
lượt đều PASS hoặc đều FAIL → đo độ chập chờn của model, không chỉ đo đúng/sai.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

STATUSES = ("ready", "needs_clarification", "unsupported")


def load_rows(path: str) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data.get("cases") or data.get("results")


def pair_rows(rows: list[dict]) -> tuple[tuple[str, str], dict[str, dict[str, dict]]]:
    """-> ((side_a, side_b), {family: {side: row}}); lỗi nếu family thiếu cặp hoặc có > 2 side."""
    pairs: dict[str, dict[str, dict]] = defaultdict(dict)
    order: list[str] = []
    for row in rows:
        family, side = row["id"].rsplit("_", 1)
        pairs[family][side] = row
        if side not in order:
            order.append(side)
    if len(order) != 2:
        raise SystemExit(f"need exactly 2 sides, got {order}")
    broken = [family for family, sides in pairs.items() if set(sides) != set(order)]
    if broken:
        raise SystemExit(f"incomplete pairs: {broken}")
    return (order[0], order[1]), pairs


def passes(row: dict) -> tuple[int, int]:
    return sum(bool(rep["pass"]) for rep in row["repeats"]), len(row["repeats"])


def signature(rep: dict) -> str:
    """Output của 1 lượt, đủ để biết 2 lượt có ra cùng kết quả không."""
    return json.dumps([rep.get("kind"), rep.get("planner_analysis")], sort_keys=True, ensure_ascii=False)


def is_flaky(row: dict) -> bool:
    return len(row["repeats"]) >= 2 and len({signature(rep) for rep in row["repeats"]}) > 1


def summarize(rows: list[dict]) -> dict:
    """Số liệu so cặp (để in hoặc để test)."""
    (side_a, side_b), pairs = pair_rows(rows)
    totals = defaultdict(lambda: [0, 0, 0, 0])  # status → [a_pass, a_runs, b_pass, b_runs]
    flaky = {side_a: [], side_b: []}
    worse, better = [], []
    for family, sides in sorted(pairs.items()):
        a, b = sides[side_a], sides[side_b]
        (a_p, a_n), (b_p, b_n) = passes(a), passes(b)
        for key in (a["expected"], "TỔNG"):
            bucket = totals[key]
            bucket[0] += a_p
            bucket[1] += a_n
            bucket[2] += b_p
            bucket[3] += b_n
        if a_p / a_n > b_p / b_n:
            worse.append((family, a, b, a_p, a_n, b_p, b_n))
        elif a_p / a_n < b_p / b_n:
            better.append((family, a, b, a_p, a_n, b_p, b_n))
        for side, row in ((side_a, a), (side_b, b)):
            if is_flaky(row):
                flaky[side].append(family)
    first = next(iter(pairs.values()))
    return {
        "sides": (side_a, side_b),
        "labels": (first[side_a].get("style") or side_a, first[side_b].get("style") or side_b),
        "pairs": len(pairs),
        "repeats": len(first[side_a]["repeats"]),
        "totals": dict(totals),
        "worse": worse,
        "better": better,
        "flaky": flaky,
    }


def print_report(summary: dict, markdown: bool = False) -> None:
    label_a, label_b = summary["labels"]
    side_a, side_b = summary["sides"]
    print(f"| Nhãn | {label_a} | {label_b} | Chênh |")
    print("|---|---|---|---|")
    for key in (*STATUSES, "TỔNG"):
        if key not in summary["totals"]:
            continue
        a_p, a_n, b_p, b_n = summary["totals"][key]
        a_rate, b_rate = a_p / a_n, b_p / b_n
        print(f"| {key} | {a_p}/{a_n} = {a_rate:.1%} | {b_p}/{b_n} = {b_rate:.1%} | {(b_rate - a_rate) * 100:+.1f} điểm % |")
    n = summary["pairs"]
    worse, better = summary["worse"], summary["better"]
    print(f"\nCặp tệ đi ở {label_b}: {len(worse)} · tốt lên: {len(better)} · không đổi: {n - len(worse) - len(better)}")
    if summary["repeats"] >= 2:
        fa, fb = summary["flaky"][side_a], summary["flaky"][side_b]
        print(f"Flake rate (output khác nhau giữa {summary['repeats']} lượt): {label_a} {len(fa)}/{n} = {len(fa) / n:.1%}"
              f" · {label_b} {len(fb)}/{n} = {len(fb) / n:.1%}")
    if not markdown:
        return
    for title, items in ((f"Tệ đi ở {label_b}", worse), (f"Tốt lên ở {label_b}", better)):
        if not items:
            continue
        print(f"\n**{title}**\n\n| Cặp | Nhãn | {side_a} | {side_b} | Bản {label_b} → app trả |")
        print("|---|---|---|---|---|")
        for family, a, b, a_p, a_n, b_p, b_n in items:
            got = ", ".join(sorted({rep["kind"] for rep in b["repeats"] if not rep["pass"]})) or "-"
            print(f"| {family} | {a['expected']} | {a_p}/{a_n} | {b_p}/{b_n} | {got}: {b['question'][:70]} |")
    for side, label in ((side_a, label_a), (side_b, label_b)):
        if summary["flaky"][side]:
            print(f"\nFlaky ({label}): {', '.join(summary['flaky'][side])}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("result")
    parser.add_argument("--markdown", action="store_true", help="print the per-pair flip table + flaky list too")
    args = parser.parse_args()
    print_report(summarize(load_rows(args.result)), markdown=args.markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
