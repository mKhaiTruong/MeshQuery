"""eval/flaky_map.py: đếm lật kind / lệch slot / leo thang đúng, chỉ so lượt trong cùng report, bỏ report replay."""

import json

from eval.flaky_map import _escalated, _slot_diff, observations, summarize


def _rep(kind, ok=True, channels=None, models=("openai/gpt-4o-mini",), missed=None):
    return {
        "kind": kind, "pass": ok, "few_shot_missed": missed,
        "planner_analysis": {"status": kind, "filters": {"channels": channels}},
        "cost": {m: {"usd": 0.001} for m in models} | {"total": {"usd": 0.002}},
    }


def _write(tmp_path, name, cases):
    path = tmp_path / "ar12" / "results" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
    return path


def test_escalated_means_a_second_model_was_called():
    assert not _escalated(_rep("ready"))
    assert _escalated(_rep("ready", models=("openai/gpt-4o-mini", "openai/gpt-4.1-mini")))


def test_slot_diff_names_the_filter_that_differs():
    assert _slot_diff([_rep("ready", channels=["google"])["planner_analysis"],
                       _rep("ready", channels=None)["planner_analysis"]]) == ["filters.channels"]


def test_observations_and_summary(tmp_path):
    flip = {"id": "AR12_09", "group": "clear", "expected": "ready", "question": "q",
            "repeats": [_rep("ready", channels=["google"]), _rep("needs_clarification", ok=False)]}
    slot = {"id": "AR12_20", "group": "clear", "expected": "ready", "question": "q",
            "repeats": [_rep("ready", channels=["google"]), _rep("ready", channels=None)]}
    single = {"id": "AR12_01", "group": "clear", "expected": "ready", "question": "q", "repeats": [_rep("ready")]}
    paths = [_write(tmp_path, "live_a.json", [flip, slot, single]),
             _write(tmp_path, "live_b.json", [flip]),
             _write(tmp_path, "live_x_replay.json", [flip])]  # tất định → bỏ
    obs = observations(paths)
    assert len(obs) == 3  # case 1 lượt bị bỏ, report replay bị bỏ
    s = summarize(obs)
    assert (s["kind_flip"], s["slot_flip"], s["verdict_flip"]) == (2, 1, 2)
    assert s["pairs"] == {"needs_clarification ↔ ready": 2}
    assert [(k[1], flips, total) for k, flips, total, _ in s["multi_flip_cases"]] == [("AR12_09", 2, 2)]
