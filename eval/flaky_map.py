"""Bản đồ FLAKY: câu nào lật, lật giữa cái gì, vì sao — từ mọi report live đã có (chạy lặp ≥ 2 lượt), $0.

    python eval/flaky_map.py [report.json ...] [--top 15]      # in Markdown, vd > eval/FLAKY_MAP.md

Chỉ so các lượt TRONG cùng 1 report (cùng code, cùng cấu hình, cùng câu) → khác nhau = nhiễu thật của LLM / few-shot,
không lẫn với đổi code giữa các commit. Report ``replay`` (LLM cache, tất định) bị bỏ.

Đo trên mỗi "quan sát" = (report, case) có ≥ 2 lượt:
- **lật kind**: các lượt ra ``kind`` khác nhau (ready / needs_clarification / unsupported / …)
- **lệch slot**: cùng kind nhưng ``planner_analysis`` khác (ghi field nào khác)
- **lật verdict**: có lượt PASS, có lượt FAIL (= FLAKY trong eval)

Giả thuyết kiểm: H1 lật kind dồn ở ranh giới (ready↔hỏi lại, hỏi lại↔từ chối) và ở nhóm câu missing / tricky;
H2 lật là tính chất của câu (cùng câu lật lại qua nhiều report), không rải ngẫu nhiên; nhiễu phụ: mất few-shot,
leo thang cascade (lượt gọi thêm model mạnh = đổ xúc xắc lần 2).
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GLOB = "eval/**/results/live*.json"


def _dataset(path: Path) -> str:
    return path.parent.parent.name  # eval/<bộ>/results/x.json


def _escalated(rep: dict) -> bool:
    """Lượt có gọi model thứ 2 (cascade / verifier) = có model khác 4o-mini trong cost."""
    models = [m for m in (rep.get("cost") or {}) if m != "total"]
    return any("4o-mini" not in m for m in models)


def _slot_diff(analyses: list[dict | None]) -> list[str]:
    """Field (``filters.x`` cho bộ lọc) có giá trị khác nhau giữa các lượt."""
    flat = []
    for a in analyses:
        a = a or {}
        row = {k: json.dumps(v, sort_keys=True) for k, v in a.items() if k != "filters"}
        row |= {f"filters.{k}": json.dumps(v, sort_keys=True) for k, v in (a.get("filters") or {}).items()}
        flat.append(row)
    keys = set().union(*flat)
    return sorted(k for k in keys if len({r.get(k) for r in flat}) > 1)


def observations(paths: list[Path]) -> list[dict]:
    out = []
    for path in paths:
        if "replay" in path.name:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for case in data.get("cases") or []:
            reps = case.get("repeats") or []
            if len(reps) < 2:
                continue
            kinds = [r.get("kind") for r in reps]
            passes = [bool(r.get("pass")) for r in reps]
            kind_flip = len(set(kinds)) > 1
            diff = [] if kind_flip else _slot_diff([r.get("planner_analysis") for r in reps])
            missed = [r.get("few_shot_missed") for r in reps]
            out.append({
                "report": path.name, "dataset": _dataset(path), "id": case["id"], "group": case.get("group"),
                "expected": case.get("expected"), "question": case.get("question"), "kinds": kinds,
                "kind_flip": kind_flip, "slot_flip": bool(diff), "slot_fields": diff,
                "verdict_flip": len(set(passes)) > 1, "n": len(reps),
                "few_shot": None if all(m is None for m in missed) else any(bool(m) for m in missed),
                "escalation_split": len({_escalated(r) for r in reps}) > 1,
            })
    return out


def _rate(part: int, whole: int) -> str:
    return f"{part}/{whole} = {100 * part / whole:.1f}%" if whole else "—"


def summarize(obs: list[dict]) -> dict:
    n = len(obs)
    kind_flips = [o for o in obs if o["kind_flip"]]
    by = lambda key: _table(obs, key)  # noqa: E731
    pairs = Counter(" ↔ ".join(sorted(set(o["kinds"]), key=str)) for o in kind_flips)
    fields = Counter(f for o in obs if o["slot_flip"] for f in o["slot_fields"])
    per_case: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for o in obs:
        per_case[(o["dataset"], o["id"])].append(o)
    repeaters = sorted(
        ((k, sum(o["kind_flip"] or o["verdict_flip"] for o in v), len(v), v[0]) for k, v in per_case.items()),
        key=lambda t: (-t[1], -t[1] / t[2], t[0]),
    )
    flipped_cases = [t for t in repeaters if t[1] > 0]
    few = [o for o in obs if o["few_shot"] is not None]
    esc = [o for o in obs if o["escalation_split"]]
    return {
        "n": n, "reports": len({o["report"] for o in obs}), "cases": len(per_case),
        "kind_flip": sum(o["kind_flip"] for o in obs), "slot_flip": sum(o["slot_flip"] for o in obs),
        "verdict_flip": sum(o["verdict_flip"] for o in obs),
        "pairs": pairs, "fields": fields, "by_group": by("group"), "by_expected": by("expected"),
        "flipped_cases": flipped_cases, "multi_flip_cases": [t for t in flipped_cases if t[1] >= 2],
        "flip_events": sum(t[1] for t in flipped_cases),
        "few_shot": {
            "missed": (sum(o["kind_flip"] or o["verdict_flip"] for o in few if o["few_shot"]),
                       sum(1 for o in few if o["few_shot"])),
            "kept": (sum(o["kind_flip"] or o["verdict_flip"] for o in few if not o["few_shot"]),
                     sum(1 for o in few if not o["few_shot"])),
        },
        "escalation": {
            "split": (sum(o["kind_flip"] or o["verdict_flip"] for o in esc), len(esc)),
            "same": (sum(o["kind_flip"] or o["verdict_flip"] for o in obs if not o["escalation_split"]),
                     n - len(esc)),
        },
    }


def _table(obs: list[dict], key: str) -> list[tuple[str, int, int, int]]:
    """[(giá trị, số quan sát, lật kind, lật kind hoặc verdict)] theo ``key``."""
    rows = defaultdict(lambda: [0, 0, 0])
    for o in obs:
        r = rows[str(o[key])]
        r[0] += 1
        r[1] += o["kind_flip"]
        r[2] += o["kind_flip"] or o["verdict_flip"]
    return sorted(((k, *v) for k, v in rows.items()), key=lambda t: -t[3] / t[1])


def print_report(s: dict, top: int = 15) -> None:
    n = s["n"]
    print(f"# Bản đồ FLAKY\n\n{s['reports']} report live · {s['cases']} câu · **{n} quan sát** (report × câu, ≥ 2 lượt)\n")
    print(f"- Lật kind: **{_rate(s['kind_flip'], n)}**")
    print(f"- Lệch slot (cùng kind): {_rate(s['slot_flip'], n)}")
    print(f"- Lật verdict (FLAKY): {_rate(s['verdict_flip'], n)}\n")
    print("## H1 — lật kind giữa cái gì\n\n| Cặp kind | Số lần |\n|---|---|")
    for pair, count in s["pairs"].most_common():
        print(f"| {pair} | {count} |")
    for title, rows in (("nhóm câu (group)", s["by_group"]), ("nhãn mong đợi", s["by_expected"])):
        print(f"\n### Theo {title}\n\n| Giá trị | Quan sát | Lật kind | Lật kind / verdict |\n|---|---|---|---|")
        for value, total, kind, any_flip in rows:
            print(f"| {value} | {total} | {_rate(kind, total)} | {_rate(any_flip, total)} |")
    print("\n### Lệch slot: field nào khác\n\n| Field | Số lần |\n|---|---|")
    for field, count in s["fields"].most_common(10):
        print(f"| `{field}` | {count} |")
    fc, multi = s["flipped_cases"], s["multi_flip_cases"]
    events = s["flip_events"]
    multi_events = sum(t[1] for t in multi)
    print(f"\n## H2 — tính chất của câu hay xúc xắc?\n\n{len(fc)}/{s['cases']} câu từng lật; "
          f"**{len(multi)} câu lật ≥ 2 lần** chiếm **{_rate(multi_events, events)}** số lần lật.\n")
    print("| Câu | Lật / quan sát | Nhãn | Nhóm | Câu hỏi |\n|---|---|---|---|---|")
    for (dataset, case_id), flips, total, o in fc[:top]:
        print(f"| {case_id} | {flips}/{total} | {o['expected']} | {o['group']} | {o['question']} |")
    fs, es = s["few_shot"], s["escalation"]
    print("\n## Nhiễu phụ\n\n| Điều kiện | Lật kind / verdict |\n|---|---|")
    print(f"| Có lượt mất few-shot | {_rate(*fs['missed'])} |\n| Đủ few-shot mọi lượt | {_rate(*fs['kept'])} |")
    print(f"| Lượt leo thang lệch nhau (1 lượt gọi model mạnh, 1 lượt không) | {_rate(*es['split'])} |")
    print(f"| Leo thang giống nhau | {_rate(*es['same'])} |")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reports", nargs="*", help=f"mặc định: {DEFAULT_GLOB}")
    parser.add_argument("--top", type=int, default=15)
    args = parser.parse_args()
    paths = [Path(p) for p in args.reports] or sorted(ROOT.glob(DEFAULT_GLOB))
    print_report(summarize(observations(paths)), top=args.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())
