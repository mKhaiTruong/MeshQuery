"""Turn the exam lines into pairs A / B in random order. The key goes to a file and is never printed.

Usage: blind.py pairs <exam.yaml> <key.json>          print the pairs
       blind.py score <exam.yaml> <key.json> AB...    which side Khuê picked as their own, one letter per pair ("-" = no idea)
       blind.py wrong <key.json> 3A 7B ...            how many lines that lost their meaning are the machine's
"""

import json
import secrets
import sys
from pathlib import Path

import yaml

command, *args = sys.argv[1:]
if command == "pairs":
    assert not Path(args[1]).exists(), "this key exists: shuffling again would lose the answers"
    rows = yaml.safe_load(Path(args[0]).read_text(encoding="utf-8"))
    secrets.SystemRandom().shuffle(rows)
    key = [secrets.choice("AB") for _ in rows]  # bên Khuê gõ
    Path(args[1]).write_text(json.dumps({"key": key, "numbers": [r["number"] for r in rows]}), encoding="utf-8")
    for i, (row, side) in enumerate(zip(rows, key, strict=True), 1):
        a, b = (row["real"], row["machine"]) if side == "A" else (row["machine"], row["real"])
        print(f"{i}. ({row['idea']})\n   A: {a}\n   B: {b}")
    print("copied an example:", sum(r["closest_example"] >= 0.95 for r in rows), "| highest likeness:", max(r["closest_example"] for r in rows))
elif command == "score":
    key, picked = json.loads(Path(args[1]).read_text(encoding="utf-8"))["key"], args[2].upper()
    assert len(picked) == len(key), f"{len(picked)} answers for {len(key)} pairs"
    print("right:", sum(p == k for p, k in zip(picked, key, strict=True)), "/", len(key), "| no idea:", picked.count("-"))
else:
    key = json.loads(Path(args[0]).read_text(encoding="utf-8"))["key"]
    sides = ["Khuê" if key[int(x[:-1]) - 1] == x[-1] else "machine" for x in args[1:]]
    print("machine:", sides.count("machine"), "| Khuê:", sides.count("Khuê"))
