"""One-pass decisions ("Jev" style) against the three small LLM calls that only pick one answer. Real AI, about $0.15.

  python poc/2026-12-27-one-pass-decisions/run.py --points gate refusal metric --limit 40 --workers 4 --output <json>
  python poc/2026-12-27-one-pass-decisions/run.py --points gate --limit 1            # smoke

now    = the production prompt and model, answer written out (one word or JSON)
once   = same prompt and model, options as letters, one token, probabilities read from ``logprobs``
swap   = like once with the options in reverse order (does the order decide?)
mini   = like once on gpt-4o-mini where production uses gpt-4.1-mini (refusal only)
"""

import argparse
import asyncio
import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
os.chdir(ROOT)
os.environ["LLM_CACHE"] = ""  # đo thời gian thật, không phát lại

from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402

from eval.run_ticket_semantics import load_cases  # noqa: E402
from src.agents.planner_guards import junk_input  # noqa: E402
from src.agents.planner_metrics import _confusable_metrics, _metric_vocabulary  # noqa: E402
from src.agents.planner_models import MetricVerification, RefusalVerification  # noqa: E402
from src.agents.prompts import load_prompt  # noqa: E402
from src.services.llm import get_llm  # noqa: E402

SETS = {name: ROOT / path for name, path in {
    "junk": "poc/2026-12-14-junk-input-filter/junk_v1_act.yaml", "ar12": "eval/ar12/planner_unseen_v2.yaml", "ho1": "eval/ho1/ho1_v1.yaml",
    "spending": "eval/spending/spending_v1.yaml", "channels": "eval/channels/channels_v1.yaml", "weeks": "eval/weeks/weeks_v1.yaml",
    "ladder": "eval/human_ladder/ladder_v1.yaml"}.items()}
MINI, STRONG = "gpt-4o-mini", "gpt-4.1-mini"
PRICE = {MINI: (0.15, 0.075, 0.60), STRONG: (0.40, 0.10, 1.60)}  # $ / 1M: input, cached input, output


def questions(name):
    return [(c["ticket"]["question"], c) for c in load_cases(SETS[name])]


def definitions():
    from src.agents.agentic_rag.knowledge_base import shared_knowledge_base
    from src.agents.query_registry import DOMAIN_REGISTRY
    docs = shared_knowledge_base().documents_for_indexing(role="manager", allowed_domains=DOMAIN_REGISTRY)
    return {d.related_metrics[0]: f"{d.title}: {d.content}" for d in docs if d.category == "metric" and len(d.related_metrics) == 1}


def spread(items, limit):
    """Evenly spaced sample, always the same."""
    return items if len(items) <= limit else [items[int(i * len(items) / limit)] for i in range(limit)]


def gate_cases(limit):
    """Only the questions the live gate asks the LLM about: no lexicon junk, few business words."""
    def asked(q):
        return not junk_input.lexicon_junk(q) and junk_input.signal_density(q) < junk_input.DENSITY_THRESHOLD
    junk = [q for q, _ in questions("junk") if asked(q)]
    real = [q for name in ("ar12", "ho1", "ladder", "spending") for q, _ in questions(name) if asked(q)]
    return [(q, "junk", None) for q in spread(junk, limit)] + [(q, "data_request", None) for q in spread(real, limit)]


def refusal_cases(limit):
    rows = [(q, c["expected_status"]) for name in ("ar12", "ho1", "spending", "channels") for q, c in questions(name)]
    out = [(q, "out_of_scope", None) for q, s in rows if s == "unsupported"]
    ask = [(q, "needs_info", None) for q, s in rows if s != "unsupported"]
    return spread(out, limit) + spread(ask, limit)


def metric_cases(limit):
    """Right metric → match; the same question with a confusable metric → that is another metric; "doanh thu" / "ROAS" bare → unclear."""
    vocabulary, known = _metric_vocabulary(None), definitions()
    right, wrong, bare = [], [], []
    for name in ("ar12", "ho1", "weeks", "channels", "spending"):
        for q, c in questions(name):
            a = c["expected_analysis"] or {}
            if c["expected_status"] != "ready" or a.get("intent") != "query_metric":
                continue
            metric = a["metrics"][0]
            other = _confusable_metrics(metric, vocabulary, known)[0]
            right.append((q, "match", metric))
            wrong.append((q, metric if metric in _confusable_metrics(other, vocabulary, known) else UNLISTED, other))
            cut = re.sub(r"(?i)\s*(quy gán|đối soát|báo cáo)(?!\w)", "", q)
            if cut != q and metric != "ad_spend" and re.search(r"(?i)doanh thu|roas", cut) and not re.search(r"(?i)sau|sales|nền tảng|thực|quảng cáo", cut):
                bare.append((cut, "unclear", metric))
    return spread(right, limit) + spread(wrong, limit) + spread(bare, limit // 2)


UNLISTED = "unlisted"  # chỉ số được hỏi không nằm trong các định nghĩa app gửi cho verifier (hỏi chi phí, Planner chọn doanh thu)
CASES = {"gate": gate_cases, "refusal": refusal_cases, "metric": metric_cases}
MODEL = {"gate": MINI, "refusal": STRONG, "metric": MINI}
KNOWN, VOCABULARY = definitions(), _metric_vocabulary(None)


def production(point, question, metric):
    """Messages exactly as the app sends them."""
    if point == "gate":
        return load_prompt("junk_gate.md"), junk_input.wrap_message(question)
    if point == "refusal":
        return load_prompt("refusal_verifier.md"), json.dumps({"question": question.strip()}, ensure_ascii=False)
    shown = [metric, *_confusable_metrics(metric, VOCABULARY, KNOWN)]
    return load_prompt("metric_verifier.md"), json.dumps(
        {"question": question.strip(), "planner_metric": metric, "definitions": {name: KNOWN[name] for name in shown}}, ensure_ascii=False)


def options(point, metric):
    if point == "gate":
        return ["data_request", "junk"]
    if point == "refusal":
        return ["out_of_scope", "needs_info"]
    return ["match", *_confusable_metrics(metric, VOCABULARY, KNOWN), UNLISTED, "unclear"]


def one_pass(point, question, metric, reverse):
    """Same rules, the output format replaced by lettered options at the end."""
    system, human = production(point, question, metric)
    # Bỏ phần định dạng JSON, giữ ví dụ: đáp án của ví dụ đổi thành chữ của lựa chọn.
    system = re.sub(r"\nReply with exactly one word.*", "", system)
    system = re.sub(r"\nOutput: one JSON.*?(?=\nExamples:)", "", system, flags=re.DOTALL)
    system = re.sub(r'\{"verdict": "other_metric", "metric": "(\w+)".*\}', r"→ other_metric: the question asks for \1", system)
    system = re.sub(r'\{"verdict": "(\w+)".*\}', r"→ \1", system)
    choices = options(point, metric)
    if reverse:
        choices = choices[::-1]
    told = {"match": f"match: the question asks for {metric}", "unclear": "unclear: fits several of these metrics, or no measure is named",
            UNLISTED: "other_metric: the question clearly asks for a measure not listed here"}
    listed = "\n".join(f"{chr(65 + i)}. {told.get(c, c if point != 'metric' else 'other_metric: the question asks for ' + c)}" for i, c in enumerate(choices))
    return system, f"{human}\n\nOptions:\n{listed}\n\nAnswer with the letter of one option only.", choices


def read_written(point, text, metric):
    try:
        if point == "gate":
            return junk_input.parse_verdict(text) or "malformed"
        if point == "refusal":
            return RefusalVerification.model_validate_json(text).verdict
        found = MetricVerification.model_validate_json(text)
        shown = _confusable_metrics(metric, VOCABULARY, KNOWN)
        return (found.metric if found.metric in shown else UNLISTED) if found.verdict == "other_metric" else found.verdict
    except ValueError:
        return "malformed"


async def ask(point, arm, question, metric):
    model = MINI if arm == "mini" else MODEL[point]
    if arm == "now":
        system, human = production(point, question, metric)
        llm = get_llm("classify", max_retries=2, model=model)
        llm = llm.bind(max_tokens=4) if point == "gate" else llm.bind(response_format={"type": "json_object"})
    else:
        system, human, choices = one_pass(point, question, metric, arm == "swap")
        llm = get_llm("classify", max_retries=2, model=model).bind(max_tokens=1, logprobs=True, top_logprobs=10)
    started = time.perf_counter()
    reply = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=human)])
    seconds = time.perf_counter() - started
    usage = reply.usage_metadata or {}
    cached = (usage.get("input_token_details") or {}).get("cache_read") or 0
    price = PRICE[model]
    usd = ((usage.get("input_tokens", 0) - cached) * price[0] + cached * price[1] + usage.get("output_tokens", 0) * price[2]) / 1e6
    row = {"s": round(seconds, 3), "usd": usd, "cached": cached}
    if arm == "now":
        return {**row, "answer": read_written(point, reply.content, metric)}
    tokens = ((reply.response_metadata.get("logprobs") or {}).get("content") or [{}])[0].get("top_logprobs") or []
    mass = {c: 0.0 for c in choices}
    for token in tokens:
        letter = token["token"].strip().rstrip(".")
        if len(letter) == 1 and 0 <= ord(letter) - 65 < len(choices):
            mass[choices[ord(letter) - 65]] += math.exp(token["logprob"])
    total = sum(mass.values())
    if not total:  # gpt-4.1-mini qua OpenRouter không trả logprobs: chỉ còn chữ cái, không có độ tự tin
        letter = str(reply.content).strip()[:1]
        known = letter and 0 <= ord(letter) - 65 < len(choices)
        return {**row, "answer": choices[ord(letter) - 65] if known else "malformed", "p": None}
    best = max(mass, key=mass.get)
    return {**row, "answer": best, "p": round(mass[best] / total, 4)}


def danger(point, want, got):
    """The costly mistake of each point."""
    if point == "gate":
        return want == "data_request" and got == "junk"  # chặn nhầm câu thật
    if point == "refusal":
        return want == "out_of_scope" and got == "needs_info"  # đưa câu ngoài phạm vi đi lập kế hoạch
    return want != "match" and got == "match"  # gật với chỉ số sai


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--points", nargs="+", default=list(CASES), choices=list(CASES))
    parser.add_argument("--limit", type=int, default=40, help="questions per label")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    gate = asyncio.Semaphore(args.workers)
    jobs = []
    for point in args.points:
        arms = ["now", "once", "swap"] + (["mini"] if point == "refusal" else [])
        jobs += [(point, arm, *case) for case in CASES[point](args.limit) for arm in arms]  # xen kẽ các cách, cùng điều kiện mạng

    async def work(job):
        point, arm, question, want, metric = job
        async with gate:
            try:
                got = await ask(point, arm, question, metric)
            except Exception as exc:  # noqa: BLE001
                got = {"answer": f"error {type(exc).__name__}: {str(exc)[:160]}", "s": None, "usd": 0}
        return {"point": point, "arm": arm, "question": question, "want": want, "metric": metric, **got}

    rows = await asyncio.gather(*(work(job) for job in jobs))
    if args.output:
        Path(args.output).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"calls={len(rows)} usd={sum(r['usd'] for r in rows):.4f} errors={sum(r['s'] is None for r in rows)}")
    for point in args.points:
        once = {(r["question"], r["metric"], r["want"]): r["answer"] for r in rows if r["point"] == point and r["arm"] == "once"}
        for arm in ("now", "once", "swap", "mini"):
            mine = [r for r in rows if r["point"] == point and r["arm"] == arm]
            if not mine:
                continue
            right = sum(r["answer"] == r["want"] for r in mine)
            bad = sum(danger(point, r["want"], r["answer"]) for r in mine)
            times = sorted(r["s"] for r in mine if r["s"] is not None) or [0]
            flips = sum(once[(r["question"], r["metric"], r["want"])] != r["answer"] for r in mine) if arm == "swap" else None
            print(f"{point:8}{arm:5} right {right}/{len(mine)} dangerous {bad} p50 {statistics.median(times):.2f}s p95 {times[int(0.95 * (len(times) - 1))]:.2f}s"
                  f" $/1000 {1000 * sum(r['usd'] for r in mine) / len(mine):.3f}" + (f" flips {flips}" if flips is not None else ""))
    for r in rows:
        if str(r["answer"]).startswith("error"):
            print("ERR", r["point"], r["arm"], r["answer"])
            break


if __name__ == "__main__":
    asyncio.run(main())
