"""Count what makes a line sound like Khuê: mixed English, slang, feelings, VNI slips, symbols, dropped subject. Code, $0.

Usage: python poc/2026-12-28-manager-voice/marks.py <exam.yaml> [<answers> <key.json>]
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MARKS = {  # so trên câu đã bỏ dấu; tên chỉ số (roas, data, top) và "vs" không tính là chen tiếng Anh
    "tiếng Anh": r"need|check|compare|cmopare|comparin|sum|last|lasts|week|weekly|month|money|moeny|being|weird|double|versus|every|thing|revenue|revneue|cost|show|find|list|campaign|send|so(?= bn| toi)|but|only|exclude|remove|and|which|high|low|in october|novem|situation|fast|cumulative\w*|i need|for|trend|chck",
    "từ lóng": r"ngon|dot|cu|lao lao|no so|vcl|cmn|chet|xin",
    "kể lể": r"nghi ngo|lao lao|buon|met|khen|la lam|co van de|hinh nhu|vi|de (?:toi|tinh|xem|kiem|bao|con)",
    "ký hiệu": None, "lỗi VNI": None, "có chủ từ": r"^(?:toi|a|anh|t|cty toi)",
}


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("đ", "d")) if not unicodedata.combining(c))


def marks(line: str) -> set[str]:
    folded = fold(line)
    found = {name for name, words in MARKS.items() if words and re.search(rf"(?<![a-z0-9])(?:{words})(?![a-z0-9])", folded)}
    if re.search(r"=|->|-->|>|<|\+", line):
        found.add("ký hiệu")
    if re.search(r"(?<![a-z])(?!t\d)[a-z]{2,}\d+[a-z]*(?!\w)", folded) and not re.search(r"(?<!\w)top\d", folded):
        found.add("lỗi VNI")
    return found


def show(name: str, lines: list[str]) -> None:
    each = [marks(x) for x in lines]
    print(f"{name:34}" + "  ".join(f"{m} {100 * sum(m in e for e in each) / len(lines):3.0f}%" for m in MARKS) + f"  | {sum(len(x.split()) for x in lines) / len(lines):.1f} từ")


rows = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))
first, later, seen = [], [], {}
for hit in re.finditer(r"^(\d+)\. (?:\[(\w+)\] )?(.+)$", (ROOT / "eval/ho1/khue_raw.txt").read_text(encoding="utf-8"), re.M):
    place = hit[2] or hit[1]
    seen[place] = seen.get(place, 0) + 1
    (first if seen[place] <= 2 else later).append(hit[3])
show(f"Khuê, câu 1-2 mỗi ý ({len(first)})", first)
show(f"Khuê, câu 3 trở đi ({len(later)})", later)
show(f"Khuê, trong đề ({len(rows)})", [r["real"] for r in rows])
show(f"máy, trong đề ({len(rows)})", [r["machine"] for r in rows])
if len(sys.argv) > 2:
    key, by = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")), {r["number"]: r for r in rows}
    told = [by[n] for picked, side, n in zip(sys.argv[2], key["key"], key["numbers"], strict=True) if picked == side]
    only = {m: sum(m in marks(r["real"]) and m not in marks(r["machine"]) for r in told) for m in MARKS}
    print(f"\n{len(told)} cặp Khuê nhận ra; dấu chỉ có ở câu Khuê:", only)
