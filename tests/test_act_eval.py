"""act_eval: latency p50/p95 + --max-usd budget cap (no LLM, no network)."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from eval.ar12 import act_eval


def test_percentile_nearest_rank():
    values = [0.5, 0.1, 0.4, 0.2, 0.3, 1.0, 0.6, 0.7, 0.8, 0.9]
    assert act_eval.percentile(values, 50) == 0.5
    assert act_eval.percentile(values, 95) == 1.0
    assert act_eval.percentile([2.0], 95) == 2.0
    assert act_eval.percentile([], 50) is None


def test_latency_summary():
    assert act_eval.latency_summary([]) is None
    assert act_eval.latency_summary([1.0, 3.0, 2.0]) == {"p50": 2.0, "p95": 3.0, "max": 3.0, "n": 3}


@pytest.mark.parametrize(
    ("run_cost", "max_usd", "stops"),
    [({}, 1.0, False),                                    # nothing spent yet
     ({"total": {"usd": 0.4}}, 1.0, False),
     ({"total": {"usd": 1.0}}, 1.0, True),                # reached
     ({"total": {"usd": 5.0}}, 0, False),                 # 0 = no cap
     ({"total": {"usd": None}}, 1.0, True)],              # unpriced model: unknown cost -> stop (fail safe)
)
def test_budget_stop(run_cost, max_usd, stops):
    assert bool(act_eval.budget_stop(run_cost, max_usd)) is stops


def _case(i):
    return {"id": f"AR12_{i:02d}", "source_id": f"N{i:02d}", "category": "g", "style": None,
            "ticket": {"question": f"q{i}"}, "expected_status": "needs_clarification", "expected_plan": None,
            "expected_analysis": {"status": "needs_clarification", "suggestions": ["Kỳ nào?"]}}


def _run(monkeypatch, tmp_path, *, mode, max_usd, usd_per_call):
    cases = [_case(i) for i in range(1, 6)]
    monkeypatch.setattr(act_eval, "load_cases", lambda _path: cases)

    async def fake_runtime_case(ticket, llm=None, knowledge_scope=None):
        return {"response": {"ticket": {"status": "needs_clarification"}}, "http_status": 200}

    monkeypatch.setattr(act_eval, "run_runtime_case", fake_runtime_case)
    total = {"in": 0, "cached_in": 0, "out": 0, "usd": usd_per_call}
    monkeypatch.setattr(act_eval, "usage_cost", lambda _usage: {"m": dict(total), "total": dict(total)})
    out = tmp_path / "r.json"
    args = SimpleNamespace(dataset="x.yaml", only=None, mode=mode, repeats=2, quiet=True, output=str(out),
                           max_usd=max_usd)
    asyncio.run(act_eval.run(args))
    return json.loads(out.read_text(encoding="utf-8"))


def test_run_stops_at_budget_and_keeps_done_cases(monkeypatch, tmp_path):
    # 2 repeats x $0.15 = $0.30 per case: after 2 cases $0.60, after 3 cases $0.90, after 4 cases $1.20 >= $1 -> stop.
    report = _run(monkeypatch, tmp_path, mode="live", max_usd=1.0, usd_per_call=0.15)
    assert [c["source_id"] for c in report["cases"]] == ["N01", "N02", "N03", "N04"]
    stop = report["summary"]["stopped_early"]
    assert stop["cases_done"] == 4 and stop["cases_total"] == 5 and "max_usd" in stop["reason"]


def test_run_unpriced_model_stops_after_first_case(monkeypatch, tmp_path):
    report = _run(monkeypatch, tmp_path, mode="live", max_usd=1.0, usd_per_call=None)
    assert len(report["cases"]) == 1
    assert report["summary"]["stopped_early"]["reason"] == "unpriced_model"


def test_run_records_latency_and_echo_ignores_cap(monkeypatch, tmp_path):
    report = _run(monkeypatch, tmp_path, mode="echo", max_usd=0.01, usd_per_call=0.15)
    assert len(report["cases"]) == 5 and report["summary"]["stopped_early"] is None
    assert report["profile"] is None
    lat = report["summary"]["latency_s"]
    assert lat["n"] == 10 and 0 <= lat["p50"] <= lat["p95"] <= lat["max"]
    assert all("latency_s" in r for c in report["cases"] for r in c["repeats"])


def test_run_sharded_merges_in_dataset_order_and_sums_cost(monkeypatch, tmp_path):
    """--workers N: child processes get disjoint round-robin shards with max_usd / N; merge keeps dataset order."""
    cases = [_case(i) for i in range(1, 6)]
    monkeypatch.setattr(act_eval, "load_cases", lambda _path: cases)
    launched, profiles_seen = [], []

    class FakeProc:
        def __init__(self, cmd):
            arg = {
                cmd[i]: cmd[i + 1] for i in range(len(cmd) - 1) if cmd[i].startswith("--")}
            ids = arg["--only"].split(",")
            launched.append((ids, float(arg["--max-usd"])))
            profiles_seen.append(arg.get("--profile"))
            row = {"in": 10, "cached_in": 0, "out": 1, "usd": 0.01 * len(ids)}
            report = {"cases": [{"id": i, "source_id": i, "group": "g", "verdict": "PASS",
                                 "repeats": [{"latency_s": 1.0, "kind": "ready"}]} for i in ids],
                      "summary": {"cost": {"by_model": {"m": dict(row), "total": dict(row)}}, "stopped_early": None}}
            Path(arg["--output"]).write_text(json.dumps(report), encoding="utf-8")

        def wait(self):
            return 0

    monkeypatch.setattr(act_eval, "_spawn", FakeProc)
    out = tmp_path / "r.json"
    args = SimpleNamespace(dataset="x.yaml", only=None, mode="live", repeats=1, quiet=True, output=str(out),
                           max_usd=1.0, workers=2, profile="rag_off")
    asyncio.run(act_eval.run(args))
    report = json.loads(out.read_text(encoding="utf-8"))

    assert profiles_seen == ["rag_off", "rag_off"] and report["profile"] == "rag_off"

    assert launched == [(["AR12_01", "AR12_03", "AR12_05"], 0.5), (["AR12_02", "AR12_04"], 0.5)]
    assert [c["id"] for c in report["cases"]] == [f"AR12_0{i}" for i in range(1, 6)]
    assert report["summary"]["cost"]["usd_total"] == pytest.approx(0.05)
    assert report["summary"]["latency_s"]["n"] == 5 and report["summary"]["workers"] == 2
    assert not (tmp_path / "r.shards").exists()


def test_strict_failure():
    assert act_eval.strict_failure({"verdicts": {"PASS": 3}}) is None
    assert "FLAKY" in act_eval.strict_failure({"verdicts": {"PASS": 2, "FLAKY": 1}})
    assert "stopped_early" in act_eval.strict_failure(
        {"verdicts": {"PASS": 2}, "stopped_early": {"reason": "max_usd 1 reached"}})


def test_live_defaults_to_baseline_profile_echo_to_none():
    assert act_eval.resolve_profile("live", None) == "baseline"
    assert act_eval.resolve_profile("live", "rag_off") == "rag_off"
    assert act_eval.resolve_profile("echo", None) is None
    assert act_eval.resolve_profile("echo", "baseline") == "baseline"


@pytest.mark.parametrize(("reason", "missed"), [
    ("timeout", "timeout"), ("error", "error"), ("invalid_context", "invalid_context"),
    ("no_eligible_match", None), ("context_budget", None), (None, None),
])
def test_a_skipped_business_context_lookup_is_recorded(reason, missed):
    trace = {"http_status": 200, "response": {}, "retrieval": {"status": "fallback", "fallback_reason": reason}}
    assert act_eval.outcome(_case(1), trace)["knowledge_missed"] == missed


def test_strict_says_the_lookup_was_skipped_when_a_replay_misses():
    summary = {"verdicts": {"PASS": 1, "FAIL": 1}, "llm_cache": {"faithful": False, "miss": 1}}
    assert "knowledge_missed" not in act_eval.strict_failure(summary)
    assert "'knowledge_missed': 1" in act_eval.strict_failure({**summary, "knowledge_missed": 1})


def test_few_shot_miss_counter(monkeypatch):
    from src.agents import planner

    prompts = iter(["base only", f"base\n\n{planner._RAG_HEADING}\n\nex"])

    async def fake(question, retriever):
        return next(prompts)

    monkeypatch.setattr(planner, "_system_prompt", fake)
    monkeypatch.setattr(act_eval, "_few_shot_missed", [0])
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    act_eval.count_few_shot_misses()
    act_eval.count_few_shot_misses()  # idempotent: no double wrap
    asyncio.run(planner._system_prompt("q", None))
    asyncio.run(planner._system_prompt("q", None))
    assert act_eval._few_shot_missed == [1]


def test_llm_cache_record_then_replay_keeps_flaky_and_costs_nothing(monkeypatch, tmp_path):
    """Record once, replay for $0: same verdicts (FLAKY stays FLAKY), 0 model calls; a changed prompt is not faithful."""
    from src.services.llm_cache import active_cache
    from tests.test_services.test_llm_cache import CountingModel

    model = CountingModel()
    question = {"text": "q"}
    monkeypatch.setattr(act_eval, "load_cases", lambda _path: [_case(1)])

    async def fake_runtime_case(ticket, llm=None, knowledge_scope=None):
        model.cache = active_cache()  # get_llm attaches it the same way
        answer = (await model.ainvoke(question["text"])).content
        status = "needs_clarification" if answer.endswith(("1", "3", "5")) else "ready"  # sample 1 passes, 2 fails
        return {"response": {"ticket": {"status": status}}, "http_status": 200}

    monkeypatch.setattr(act_eval, "run_runtime_case", fake_runtime_case)
    monkeypatch.setattr(act_eval, "usage_cost", lambda _usage: {"total": {"in": 0, "cached_in": 0, "out": 0, "usd": 0.0}})
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "rec"))

    def run(mode):
        monkeypatch.setenv("LLM_CACHE", mode)
        out = tmp_path / f"{mode}.json"
        args = SimpleNamespace(dataset="x.yaml", only=None, mode="live", repeats=2, quiet=True, output=str(out),
                               max_usd=0)
        asyncio.run(act_eval.run(args))
        return json.loads(out.read_text(encoding="utf-8"))["summary"]

    recorded = run("readwrite")
    assert recorded["verdicts"] == {"FLAKY": 1} and model.calls == 2
    assert recorded["llm_cache"] == {"mode": "readwrite", "hit": 0, "miss": 2, "write": 2}

    replayed = run("replay")
    assert replayed["verdicts"] == {"FLAKY": 1} and model.calls == 2
    assert replayed["llm_cache"] == {"mode": "replay", "hit": 2, "miss": 0, "write": 0, "faithful": True}

    question["text"] = "prompt changed"
    drifted = run("replay")
    assert drifted["llm_cache"]["faithful"] is False and model.calls == 2  # refused, never paid
    assert "replay_misses" in act_eval.strict_failure(drifted)
