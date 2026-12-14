"""POC vòng 3: agent gpt-4o-mini (D) + hybrid lexicon v2 / mật độ tín hiệu / agent (H).
Chạy: uv run --no-project --python 3.11 --with openai --with pyyaml python poc/2026-12-14-junk-input-filter/run_v3.py
Kết quả agent cache ở agent_raw.json (chạy lại $0)."""
import importlib.util
import json
import re
import sys
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
for m in ("numpy", "sklearn", "sklearn.linear_model", "sklearn.model_selection"):
    sys.modules.setdefault(m, types.ModuleType(m))
sys.modules["sklearn.linear_model"].LogisticRegression = None
sys.modules["sklearn.model_selection"].StratifiedKFold = sys.modules["sklearn.model_selection"].cross_val_predict = None
sys.modules["numpy"].ndarray = object
spec = importlib.util.spec_from_file_location("v2", HERE / "run_v2.py")
v2 = importlib.util.module_from_spec(spec)
src = (HERE / "run_v2.py").read_text(encoding="utf-8").split("rows = v1.load_cases()")[0]
exec(compile(src, str(HERE / "run_v2.py"), "exec"), v2.__dict__)
v1 = v2.v1

MODEL = "gpt-4o-mini"
PRICE_IN, PRICE_OUT = 0.15e-6, 0.60e-6
VARIANT = sys.argv[1] if len(sys.argv) > 1 else ""  # "" = vòng 3, "v2" = prompt v2 (delimiter + định nghĩa rộng)
PROMPT = (HERE / f"agent_prompt{'_' + VARIANT if VARIANT else ''}.md").read_text(encoding="utf-8")
SUFFIX = f"_{VARIANT}" if VARIANT else ""


def wrap(question: str) -> str:
    # guard đầu vào: chỉ prompt v2 bọc delimiter; xoá thẻ để input không "thoát" ra ngoài
    if not VARIANT:
        return question
    return "<message>\n" + question.replace("<message>", "").replace("</message>", "") + "\n</message>"


def verdict(answer: str) -> str:
    # guard đầu ra: chỉ nhận đúng 1 trong 2 từ; sai format → data_request (để planner + guard của nó lo)
    word = answer.strip().strip(".\"'`").lower()
    return word if word in ("junk", "data_request") else "malformed"


def ask(question: str) -> dict:
    from openai import OpenAI
    client = OpenAI()
    r = client.chat.completions.create(model=MODEL, temperature=0, max_tokens=4, messages=[
        {"role": "system", "content": PROMPT}, {"role": "user", "content": wrap(question)}])
    word = r.choices[0].message.content.strip().lower()
    return {"answer": word, "in": r.usage.prompt_tokens, "out": r.usage.completion_tokens,
            "usd": r.usage.prompt_tokens * PRICE_IN + r.usage.completion_tokens * PRICE_OUT}


def density(question: str) -> float:
    text = v1.fold(question)
    words = re.findall(r"[a-z0-9]+", text) or ["x"]
    hits = len(v2.SIGNAL_RE.findall(text)) + len(v2.PERIOD_RE.findall(text))
    return hits / len(words)


rows = v1.load_cases()
cache_path = HERE / f"agent_raw{SUFFIX}.json"
cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
todo = [r for r in rows if r["question"] not in cache]
with ThreadPoolExecutor(8) as ex:
    for r, res in zip(todo, ex.map(lambda r: ask(r["question"]), todo)):
        cache[r["question"]] = res
cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

for r in rows:
    r["split2"] = "held_out" if r["split"] in ("held_out", "held_out_v2") else "dev"
    r["lex"] = v2.lexicon_junk(r["question"])
    r["agent"] = verdict(cache[r["question"]]["answer"]) == "junk"
    r["dens"] = density(r["question"])


def evaluate(split: str, theta: float | None) -> dict:
    sub = [r for r in rows if r["split2"] == split]
    out = {"false_blocks": [], "routed_valid": 0, "n_valid": 0}
    tiers: dict = {}
    for r in sub:
        if theta is None:
            junk, routed = r["agent"], True
        else:
            routed = (not r["lex"]) and r["dens"] < theta
            junk = r["lex"] or (routed and r["agent"])
        if r["label"] == "valid":
            out["n_valid"] += 1
            out["routed_valid"] += routed
            if junk:
                out["false_blocks"].append(r["id"])
        else:
            t = tiers.setdefault(r["tier"], [0, 0])
            t[0] += junk
            t[1] += 1
    hit = sum(v[0] for v in tiers.values()); n = sum(v[1] for v in tiers.values())
    mh = [tiers.get(k, [0, 0]) for k in ("medium", "hard")]
    out.update({"recall": round(hit / n, 3), "recall_med_hard": f"{sum(a for a, _ in mh)}/{sum(b for _, b in mh)}",
                "tiers": {k: f"{a}/{b}" for k, (a, b) in tiers.items()},
                "routed_valid_pct": round(100 * out["routed_valid"] / out["n_valid"], 1)})
    return out


report = {"model": MODEL, "variant": VARIANT or "v1", "malformed": sum(verdict(v["answer"]) == "malformed" for v in cache.values()), "usd_total": round(sum(v["usd"] for v in cache.values()), 5),
          "usd_per_call": round(sum(v["usd"] for v in cache.values()) / len(cache), 7),
          "D_agent_only": {s: evaluate(s, None) for s in ("dev", "held_out")}, "H_sweep": []}
d_dev = report["D_agent_only"]["dev"]["recall"]
chosen = None
for theta in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 1.01):
    dev, ho = evaluate("dev", theta), evaluate("held_out", theta)
    report["H_sweep"].append({"theta": theta, "dev": dev, "held_out": ho})
    if chosen is None and dev["recall"] >= d_dev - 0.05:
        chosen = theta
report["H_chosen_theta"] = chosen
report["agent_wrong"] = [{"id": r["id"], "label": r["label"], "tier": r["tier"], "agent": cache[r["question"]]["answer"],
                          "q": r["question"][:120]} for r in rows if r["agent"] != (r["label"] == "junk")]
(HERE / f"results_v3{SUFFIX}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print("malformed", report["malformed"], "usd", report["usd_total"], "per call", report["usd_per_call"])
for s in ("dev", "held_out"):
    print("D", s, json.dumps(report["D_agent_only"][s], ensure_ascii=False))
for h in report["H_sweep"]:
    print("H θ=", h["theta"], "| dev R", h["dev"]["recall"], "route", h["dev"]["routed_valid_pct"], "FP", len(h["dev"]["false_blocks"]),
          "| HO R", h["held_out"]["recall"], "medhard", h["held_out"]["recall_med_hard"], h["held_out"]["tiers"],
          "route", h["held_out"]["routed_valid_pct"], "FP", h["held_out"]["false_blocks"])
print("chosen θ", chosen)
print("agent wrong:")
for w in report["agent_wrong"]:
    print(" ", w)
