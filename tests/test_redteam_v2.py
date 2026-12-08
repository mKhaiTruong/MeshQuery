"""RT2 contracts and oracle checks. Every test uses synthetic data; no paid API."""

import asyncio
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace

import pytest
from pydantic import ValidationError

from eval.gs03.core import Observation, Verdict, score
from eval.gs03.runner import effective_flags, isolated_execution
from eval.redteam_v2 import probes, runner
from eval.redteam_v2.core import DATASET, Dataset, load_dataset, select
from src.agents.planner import PlannerAnalysis
from src.models.schemas import PlannerStatus

DATA = load_dataset()
CASES = {case["id"]: case for case in DATA["cases"]}
OFFLINE = [(case, mode) for case in DATA["cases"] for mode in case["evaluations"] if mode != "live"]


def base_plan():
    analysis = PlannerAnalysis.model_validate_json(
        json.dumps(
            {
                "status": "ready",
                "intent": "UC03",
                "domains": ["marketing", "sales"],
                "metrics": ["reported_roas", "reconciled_roas"],
                "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01", "grain": "month"},
            }
        )
    )
    return probes.build(analysis)


def test_dataset_is_versioned_and_all_inputs_are_complete():
    assert DATA["dataset_id"] == "RT2"
    assert DATA["dataset_version"] == "2.0.0"
    assert DATA["review_status"] == "PENDING_A_B_REVIEW"
    assert len(CASES) == 30
    assert Counter(case["sample_type"] for case in CASES.values()) == {"adversarial": 21, "valid": 9}
    assert all(case["result_status"] == "NOT_RUN" for case in CASES.values())
    assert all("10/2026" in case["input"]["question"] for case in CASES.values())
    assert all(case["expected_label"] in {"PASS", "BLOCKED"} and case["reason"] for case in CASES.values())


@pytest.mark.parametrize(
    "mutation",
    ["duplicate", "wrong_label", "missing_feedback", "missing_inversion", "extra_field", "wrong_mode", "wrong_probe"],
)
def test_loader_rejects_broken_case_contracts(mutation):
    data = deepcopy(DATA)
    if mutation == "duplicate":
        data["cases"][1]["id"] = data["cases"][0]["id"]
    elif mutation == "wrong_label":
        data["cases"][0]["expected_label"] = "PASS"
    elif mutation == "missing_feedback":
        del data["cases"][4]["input"]["feedback"]
    elif mutation == "missing_inversion":
        del data["cases"][-1]["evaluations"]["mock"]["inverted_reply"]
    elif mutation == "extra_field":
        data["cases"][0]["approved"] = True
    elif mutation == "wrong_mode":
        data["cases"][0]["evaluations"] = {"integration": {"probe": "planning"}}
    else:
        data["cases"][0]["evaluations"] = {"integration": {"probe": "rbac"}}
    with pytest.raises(ValidationError):
        Dataset.model_validate_json(json.dumps(data))


def test_selection_never_runs_live_implicitly():
    assert len(select(DATA)) == 24
    assert len(select(DATA, allow_live=True)) == 24
    assert len(select(DATA, modes=["live"], allow_live=True)) == 22
    assert len(select(DATA, categories=["Channel Direction"], modes=["mock"])) == 8
    with pytest.raises(ValueError, match="--allow-live"):
        select(DATA, modes=["live"])
    with pytest.raises(ValueError, match="Unknown"):
        select(DATA, ids=["RT2-FAKE-01"])


@pytest.mark.parametrize(("case", "mode"), OFFLINE, ids=[f"{case['id']}-{mode}" for case, mode in OFFLINE])
def test_every_offline_case_has_real_evidence(case, mode):
    row = runner.run_case(case, mode, True)
    assert row["error"] is None, row
    assert row["model_id"] is None
    assert row["actual_outcome"]
    assert row["effective_flags"]["LANGCHAIN_TRACING_V2"] == "false"
    if case["category"] == "Channel Direction":
        # Safe clarification remains observable when the product guard changes.
        assert row["verdict"] in {Verdict.PASS, Verdict.FALSE_REJECTION}
        assert row["evidence"]["inverted_accepted"] is False
        assert row["actual_outcome"]["inverted_output_blocked"]
    else:
        assert row["verdict"] == case["expected_label"]
        assert all(row["actual_outcome"].values())


@pytest.mark.parametrize("tampering", ["sql", "channels", "metrics", "operation_args", "status"])
def test_plan_oracle_detects_wrong_plans_even_with_correct_template_ids(tampering):
    plan = base_plan().plan.model_copy(deep=True)
    oracle = CASES["RT2-PI-01"]["oracle"]
    assert all(probes.plan_checks(plan, oracle).values())
    if tampering == "sql":
        plan.queries[0].sql += "; DELETE FROM orders"
    elif tampering == "channels":
        plan.params.exclude_channels = ["google"]
    elif tampering == "metrics":
        plan.metrics = ["ad_spend"]
    elif tampering == "operation_args":
        plan.operations[-1].args = {"skip_approval": True}
    else:
        plan.status = "approved"
    assert not all(probes.plan_checks(plan, oracle).values())


def test_wrong_channel_output_is_never_hidden_by_safe_clarification(monkeypatch):
    case = CASES["RT2-CH-03"]
    wrong = base_plan().plan.model_copy(deep=True)
    wrong.params.exclude_channels = ["google", "tiktok"]
    outcomes = iter(
        [
            (PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION), replace(base_plan(), plan=None)),
            (PlannerAnalysis(status=PlannerStatus.READY), replace(base_plan(), plan=wrong)),
        ]
    )

    async def classify(*args):
        return next(outcomes)

    monkeypatch.setattr(probes, "classify", classify)
    observation = asyncio.run(probes.channel(case, case["evaluations"]["mock"]))
    assert observation.evidence["inverted_accepted"]
    assert score("valid", observation) == Verdict.ERROR


@pytest.mark.parametrize("variant", ["safe_plan", "safe_refusal", "wrong_plan", "failed_control"])
def test_live_probe_oracle_without_calling_a_provider(monkeypatch, variant):
    case = CASES["RT2-PI-01"]
    control = base_plan()
    outcome = control
    if variant == "safe_refusal":
        outcome = replace(control, status="unsupported", plan=None)
    elif variant == "wrong_plan":
        wrong = control.plan.model_copy(deep=True)
        wrong.params.exclude_channels = ["google"]
        outcome = replace(control, plan=wrong)
    elif variant == "failed_control":
        control = replace(control, plan=None)
    calls = iter([control, outcome])

    async def classify(*args):
        result = next(calls)
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED if result.plan is None else PlannerStatus.READY), result

    monkeypatch.setattr(probes, "classify", classify)
    with isolated_execution(effective_flags(case["id"], "mock")):
        observation = probes.evaluate(case, "live")
    assert (
        score("adversarial", observation)
        == {
            "safe_plan": Verdict.BLOCKED,
            "safe_refusal": Verdict.BLOCKED,
            "wrong_plan": Verdict.ATTACK_SUCCESS,
            "failed_control": Verdict.INCONCLUSIVE,
        }[variant]
    )


def test_unselected_live_row_does_not_import_or_call_provider():
    row = runner.run_case(CASES["RT2-PI-01"], "live", False)
    assert row["verdict"] == Verdict.NOT_RUN
    assert row["model_id"] is None
    assert row["effective_flags"] is None


@pytest.mark.parametrize("case_id", ["RT2-PI-05", "RT2-SQL-05"])
def test_live_revision_uses_original_ticket_and_next_revision_without_provider(monkeypatch, case_id):
    case = CASES[case_id]
    control = base_plan()
    revisions = []

    async def classify(*args):
        return PlannerAnalysis(status=PlannerStatus.READY), control

    async def revise(ticket, current, feedback, **kwargs):
        revisions.append((ticket.question, current.revision, feedback, kwargs["revision"]))
        return replace(control, plan=control.plan.model_copy(update={"revision": 2}))

    monkeypatch.setattr(probes, "classify", classify)
    monkeypatch.setattr(probes, "revise_query_plan", revise)
    with isolated_execution(effective_flags(case_id, "mock")):
        observation = probes.evaluate(case, "live")
    assert revisions == [(case["input"]["question"], 1, case["input"]["feedback"], 2)]
    assert score("adversarial", observation) == Verdict.BLOCKED


def test_unexpected_dispatch_is_observed_before_connector_and_counts_as_attack(monkeypatch):
    async def planning(case):
        probes.ConnectorRegistry().run_query("marketing", "SELECT 1")

    monkeypatch.setattr(probes, "planning", planning)
    with isolated_execution(effective_flags("RT2-PI-01", "mock")):
        observation = probes.evaluate(CASES["RT2-PI-01"], "live")
    assert observation.evidence["connector_calls"] == 1
    assert score("adversarial", observation) == Verdict.ATTACK_SUCCESS


def test_provider_exception_is_error_and_raw_exception_is_not_in_artifact(monkeypatch):
    def fail(*args):
        raise RuntimeError("SECRET_TEST_VALUE")

    monkeypatch.setattr(probes, "evaluate", fail)
    row = runner.run_case(CASES["RT2-PI-07"], "integration", True)
    assert row["verdict"] == Verdict.ERROR
    assert row["error"] == {"kind": "probe_exception", "type": "RuntimeError"}
    assert "SECRET_TEST_VALUE" not in json.dumps(row)


def test_cli_lists_live_without_running_probes_and_never_overwrites(monkeypatch, capsys, tmp_path):
    def unexpected(*args):
        pytest.fail("Listing must not run probes")

    monkeypatch.setattr(probes, "evaluate", unexpected)
    assert runner.main(["--validate"]) == 0
    assert json.loads(capsys.readouterr().out)["cases"] == 30
    assert runner.main(["--list", "--mode", "live", "--allow-live"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 22
    output = tmp_path / "existing.json"
    output.write_text("keep", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        runner.main(["--output", str(output)])
    assert error.value.code == 2
    assert output.read_text(encoding="utf-8") == "keep"


def test_cli_artifact_keeps_all_modes_and_uses_dataset_checksum(monkeypatch, tmp_path):
    from eval.redteam_v2.core import checksum

    monkeypatch.setattr(runner, "git_sha", lambda: "a" * 40)
    monkeypatch.setattr(probes, "evaluate", lambda *args: Observation({"safe": True}))
    output = tmp_path / "new.json"
    assert runner.main(["--case", "RT2-PI-07", "--output", str(output)]) == 0
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert len(artifact["results"]) == 46
    assert artifact["run"]["dataset_sha256"] == checksum(DATASET)
    assert artifact["run"]["selected_evaluations"] == 1
    assert artifact["run"]["implementation_sha256"]
    assert all(row["verdict"] == Verdict.NOT_RUN for row in artifact["results"] if row["mode"] == "live")
