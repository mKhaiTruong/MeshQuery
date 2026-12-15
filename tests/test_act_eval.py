"""act_eval: latency p50/p95 + --max-usd budget cap (no LLM, no network)."""

import asyncio
import json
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
    lat = report["summary"]["latency_s"]
    assert lat["n"] == 10 and 0 <= lat["p50"] <= lat["p95"] <= lat["max"]
    assert all("latency_s" in r for c in report["cases"] for r in c["repeats"])
