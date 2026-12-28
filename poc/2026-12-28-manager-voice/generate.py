"""Type a given meaning the way Khuê would: few-shot on the lines Khuê really typed, no training.

Usage: python poc/2026-12-28-manager-voice/generate.py --round 2 --split dev --model openai/gpt-4.1 --examples 40 --seed 1 --out <file.yaml>
"""

import argparse
import asyncio
import random
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]

from meaning import drift  # noqa: E402
from recipe import deal  # noqa: E402
from slips import slip, slip2  # noqa: E402

from src.services.llm import get_llm  # noqa: E402

NOT_KHUE = {"54b"}  # Claude viết lại
OFF_TOPIC = {"13", "14"}  # đòi xoá data, chào hỏi
TRIES = 5


def real_lines() -> dict[str, tuple[str, str]]:
    """Line number → (situation, text). The first 20 lines are one situation each."""
    found = {}
    for raw in (ROOT / "eval/ho1/khue_raw.txt").read_text(encoding="utf-8").splitlines():
        if hit := re.match(r"(\d+b?)\. (?:\[(\w+)\] )?(.+)", raw):
            found[hit[1]] = (hit[2] or f"one{hit[1]}", hit[3].strip())
    return found


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "exam"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--examples", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--round", type=int, choices=[1, 2], required=True, help="2 = recipe rolled by code, examples = first two lines per situation")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    lines, ideas = real_lines(), yaml.safe_load((HERE / "ideas.yaml").read_text(encoding="utf-8"))
    hidden = {lines[str(n)][0] for split in {"exam", args.split} for n in ideas[split]}
    pool = [text for number, (situation, text) in lines.items() if situation not in hidden and number not in NOT_KHUE | OFF_TOPIC]
    if args.round == 2:  # đề vòng 1 đã dùng xong nên được làm câu mẫu; chỉ giấu tình huống của câu đang tập
        hidden, seen, pool = {lines[str(n)][0] for n in ideas["dev"]}, {}, []
        for number, (situation, text) in lines.items():
            seen[situation] = seen.get(situation, 0) + 1
            if seen[situation] <= 2 and situation not in hidden and number not in NOT_KHUE | OFF_TOPIC:
                pool.append(text)
    print(f"round={args.round} split={args.split} model={args.model} examples={min(args.examples, len(pool))}/{len(pool)} seed={args.seed}")
    llm, gate = get_llm("generate", model=args.model, max_retries=2).bind(temperature=1.0, max_tokens=120), asyncio.Semaphore(6)
    reader = get_llm("classify", model=args.model, max_retries=2).bind(max_tokens=4)
    rng = random.Random(args.seed)
    jobs = [(number, idea, rng.sample(pool, min(args.examples, len(pool))), rng.choice(pool), random.Random(rng.random())) for number, idea in ideas[args.split].items()]

    system = (HERE / ("voice.md" if args.round == 1 else "voice2.md")).read_text(encoding="utf-8")

    async def type_it(number: int, idea: str, shown: list[str], mood: str, hand: random.Random, recipe: list[str]) -> dict:
        tokens, tries = [0, 0], 0
        if args.round == 2:
            shown = pool[: args.examples]  # cùng một đoạn đầu cho mọi câu: nhà cung cấp tính rẻ phần lặp lại
        async with gate:
            while True:
                tries += 1
                if args.round == 1:
                    ask = f"Lúc này họ đang vội / rảnh / nói nhiều đúng như lúc gõ câu này: {mood}\n\nÝ cần gõ: {idea}"
                else:
                    ask = "Công thức:\n- " + "\n- ".join(recipe) + f"\n\nÝ cần gõ: {idea}"
                answer = await llm.ainvoke([("system", system), ("user", "Câu đã gõ thật:\n" + "\n".join(shown) + "\n\n" + ask)])
                clean = " ".join(answer.content.split())
                body = re.sub(r"</?(?:cau|y)>", "", clean)
                tokens = [tokens[0] + answer.usage_metadata["input_tokens"], tokens[1] + answer.usage_metadata["output_tokens"]]
                if drift(idea, clean):  # code trước, $0
                    kept = False
                    if tries == TRIES:
                        break
                    continue
                verdict = await reader.ainvoke([("system", (HERE / "check.md").read_text(encoding="utf-8")), ("user", f"<y>{idea}</y>\n<cau>{body}</cau>")])
                tokens = [tokens[0] + verdict.usage_metadata["input_tokens"], tokens[1] + verdict.usage_metadata["output_tokens"]]
                kept = verdict.content.strip().strip(".").lower() == "ok"  # chữ gì khác cũng coi là lệch ý
                if kept or tries == TRIES:
                    break
        text = (slip if args.round == 1 else slip2)(clean, hand)
        near = max(pool, key=lambda other: SequenceMatcher(None, text, other).ratio())
        return {"number": number, "idea": idea, "real": lines[str(number)][1], "machine": text, "before_slip": clean, "mood": mood, "recipe": recipe if args.round == 2 else None,
                "closest_example": round(SequenceMatcher(None, text, near).ratio(), 2), "tries": tries, "first_try": tries == 1 and kept, "kept": kept, "tokens": tokens}

    rows = await asyncio.gather(*(type_it(*job, recipe) for job, recipe in zip(jobs, deal(len(jobs), random.Random(args.seed)), strict=True)))
    Path(args.out).write_text(yaml.safe_dump(rows, allow_unicode=True, width=300, sort_keys=False), encoding="utf-8", newline="\n")
    print("tokens in / out:", sum(r["tokens"][0] for r in rows), sum(r["tokens"][1] for r in rows), "| tries:", sum(r["tries"] for r in rows), "| not kept:", sum(not r["kept"] for r in rows))
    if args.split == "dev":  # câu thi thì không in ra: Khuê đọc được màn hình này
        for r in rows:
            print(f"{r['closest_example']:.2f} | Khuê: {r['real']}\n     |  máy: {r['machine']}")


asyncio.run(main())
