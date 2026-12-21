"""Tỉ lệ bất biến của bench biến thể (metamorphic): biến thể giữ nghĩa phải PASS khi câu gốc PASS.

    python eval/variants/invariance.py <result.json> [--markdown] [--max-flips 30]

Đếm theo family (câu gốc): chỉ tính family mà bản ``goc`` PASS mọi lượt trong CÙNG lần chạy (gốc rớt thì biến thể
không nói lên gì). Biến thể "lật" = gốc PASS mọi lượt nhưng biến thể có lượt FAIL. Phép ``plausible`` lật = ứng viên
🟡 cần duyệt, phép ``strict`` lật = bug code (normalizer / guard / đối chiếu slot) gần như chắc chắn.
"""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.paired_compare import load_rows, passes  # noqa: E402
from eval.variants.build_dataset import TRANSFORMS  # noqa: E402

BASE = "goc"


def summarize(rows: list[dict]) -> dict:
    """``{"styles": {style: {kind, checked, kept, flips: [...]}}, "families", "base_fail"}``."""
    families: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        family, style = row["id"].rsplit("_", 1)
        families[family][style] = row
    missing = sorted(f for f, sides in families.items() if BASE not in sides)
    if missing:
        raise SystemExit(f"families without '{BASE}': {missing[:5]}")
    styles = {s: {"kind": kind, "checked": 0, "kept": 0, "flips": []} for s, (_, kind) in TRANSFORMS.items()}
    base_fail = []
    for family, sides in sorted(families.items()):
        ok, runs = passes(sides[BASE])
        if ok != runs:
            base_fail.append(family)
            continue
        for style, row in sides.items():
            if style == BASE:
                continue
            stat = styles.setdefault(style, {"kind": "?", "checked": 0, "kept": 0, "flips": []})
            stat["checked"] += 1
            v_ok, v_runs = passes(row)
            if v_ok == v_runs:
                stat["kept"] += 1
            else:
                rep = row["repeats"][0]
                stat["flips"].append({
                    "family": family, "expected": row.get("expected"), "got": rep.get("kind"),
                    "passes": f"{v_ok}/{v_runs}", "question": row.get("question") or row.get("ticket", {}).get("question"),
                })
    return {"styles": styles, "families": len(families), "base_fail": base_fail}


def print_report(summary: dict, markdown: bool = False, max_flips: int = 30) -> None:
    total_checked = sum(s["checked"] for s in summary["styles"].values())
    total_kept = sum(s["kept"] for s in summary["styles"].values())
    print(f"Families: {summary['families']} · gốc rớt (bỏ khỏi phép đo): {len(summary['base_fail'])}"
          + (f" {summary['base_fail'][:10]}" if summary["base_fail"] else ""))
    print()
    print("| Phép | Loại | Bất biến | Tỉ lệ |" if markdown else f"{'Phép':<10}{'Loại':<11}{'Bất biến':>12}{'Tỉ lệ':>9}")
    if markdown:
        print("|---|---|---|---|")
    for style, s in summary["styles"].items():
        rate = f"{100 * s['kept'] / s['checked']:.1f}%" if s["checked"] else "—"
        cells = (style, s["kind"], f"{s['kept']}/{s['checked']}", rate)
        print("| " + " | ".join(cells) + " |" if markdown else f"{cells[0]:<10}{cells[1]:<11}{cells[2]:>12}{cells[3]:>9}")
    rate = f"{100 * total_kept / total_checked:.1f}%" if total_checked else "—"
    print(f"| **Tổng** | | **{total_kept}/{total_checked}** | **{rate}** |" if markdown
          else f"{'Tổng':<21}{f'{total_kept}/{total_checked}':>12}{rate:>9}")
    flips = [(style, f) for style, s in summary["styles"].items() for f in s["flips"]]
    if flips:
        print(f"\nLật ({len(flips)}):")
        for style, f in flips[:max_flips]:
            print(f"- [{style}] {f['family']}: cần {f['expected']}, ra {f['got']} ({f['passes']}) — {f['question']}")
        if len(flips) > max_flips:
            print(f"- … còn {len(flips) - max_flips}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", help="file JSON của act_eval chạy trên variants_v1.yaml")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--max-flips", type=int, default=30)
    args = parser.parse_args()
    print_report(summarize(load_rows(args.result)), markdown=args.markdown, max_flips=args.max_flips)
    return 0


if __name__ == "__main__":
    sys.exit(main())
