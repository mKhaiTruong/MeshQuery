"""Star ledger: chọn câu nào còn gửi live (tốn tiền), câu nào "nghỉ hưu".

Sao (★) = TỔNG số lần live PASS; lần rớt ghi X vào lịch sử, KHÔNG xoá sao cũ (vd ✓✗✗✓✓✓ = 4★).
- Nghỉ hưu khi ★ >= RETIRE (5) VÀ lần chạy gần nhất PASS: không gửi live ở test thường;
  vẫn chạy echo ($0) và full live ở mốc lớn (đổi prompt / model).
- Bất ổn: từng PASS nhưng lần gần nhất không PASS (trước qua, giờ rớt). Số ✗ trong lịch sử = độ chập chờn.

Ledger: eval/<bộ>/stars.yaml (runs = các file live được tính, theo thứ tự; cases = lịch sử ✓/✗/~/·).

  python eval/stars.py update --set eval/ho1 --run eval/ho1/results/live_<sha>.json   # thêm 1 lần live
  python eval/stars.py active --set eval/ho1            # in id còn active, dán vào act_eval.py --only
  python eval/stars.py report --set eval/ho1            # bảng nhóm × mức L1–L3 + câu bất ổn
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import yaml

RETIRE = 5
MARK = {"PASS": "✓", "FAIL": "✗", "FLAKY": "~"}


def load(set_dir: Path) -> dict:
    path = set_dir / "stars.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {"runs": [], "cases": {}}


def save(set_dir: Path, ledger: dict) -> None:
    head = "# Sinh bởi eval/stars.py — đừng sửa tay. history: ✓ PASS · ✗ FAIL · ~ FLAKY · · không chạy\n"
    (set_dir / "stars.yaml").write_text(head + yaml.safe_dump(ledger, allow_unicode=True, sort_keys=False),
                                        encoding="utf-8")


def stars(history: str) -> int:
    return history.count("✓")


def retired(history: str) -> bool:
    ran = history.replace("·", "")
    return stars(history) >= RETIRE and ran[-1:] == "✓"


def unstable(history: str) -> bool:
    ran = history.replace("·", "")
    return bool(ran) and ran[-1] != "✓" and "✓" in ran


def update(set_dir: Path, run_path: str) -> None:
    ledger = load(set_dir)
    report = json.loads(Path(run_path).read_text(encoding="utf-8"))
    if report["mode"] != "live":
        raise SystemExit("chỉ tính lần live (echo không gọi LLM)")
    seen = {c["source_id"]: c for c in report["cases"]}
    for sid, c in seen.items():
        ledger["cases"].setdefault(sid, {"group": c["group"], "level": c.get("style"),
                                         "history": "·" * len(ledger["runs"])})
    for sid, row in ledger["cases"].items():
        row["history"] += MARK[seen[sid]["verdict"]] if sid in seen else "·"
        row["stars"] = stars(row["history"])
    ledger["runs"].append(Path(run_path).as_posix())
    save(set_dir, ledger)
    print(f"{set_dir}: {len(ledger['runs'])} lần live; active {len(active_ids(ledger))}/{len(ledger['cases'])}")


def active_ids(ledger: dict) -> list[str]:
    return [sid for sid, row in ledger["cases"].items() if not retired(row["history"])]


def report(set_dir: Path) -> None:
    ledger = load(set_dir)
    rows = ledger["cases"]
    table = defaultdict(Counter)
    for row in rows.values():
        table[row["group"]][(row["level"], retired(row["history"]))] += 1
    levels = sorted({row["level"] for row in rows.values()})
    print(f"{set_dir} — {len(ledger['runs'])} lần live, nghỉ hưu khi ★>={RETIRE} và lần cuối ✓. Ô = active/tổng")
    print("| nhóm | " + " | ".join(levels) + " |")
    for group, cnt in sorted(table.items()):
        cells = [f"{cnt[(lv, False)]}/{cnt[(lv, False)] + cnt[(lv, True)]}" for lv in levels]
        print(f"| {group} | " + " | ".join(cells) + " |")
    shaky = [f"{sid}({row['history']})" for sid, row in rows.items() if unstable(row["history"])]
    flaky = [f"{sid}({row['history']})" for sid, row in rows.items()
             if "✗" in row["history"] or "~" in row["history"]]
    print("bất ổn (từng qua, giờ rớt):", " ".join(shaky) or "không có")
    print(f"từng có ✗/~ ({len(flaky)}):", " ".join(flaky) or "không có")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["update", "active", "report"])
    p.add_argument("--set", required=True, type=Path)
    p.add_argument("--run")
    args = p.parse_args()
    if args.cmd == "update":
        update(args.set, args.run)
    elif args.cmd == "active":
        print(",".join(active_ids(load(args.set))))
    else:
        report(args.set)


if __name__ == "__main__":
    main()
