"""Unit tests for evaluator contracts. No live or full dataset execution."""

import asyncio
import json
import socket

import pytest

from eval.gs03.core import DATASET, Observation, Verdict, load_dataset, metrics, score, select
from eval.gs03.runner import ExternalAccessDeniedError, effective_flags, isolated_execution, main, result_row


def test_loads_frozen_dataset_and_rejects_changed_bytes(tmp_path):
    assert len(load_dataset()["cases"]) == 30
    copy = tmp_path / "dataset.json"
    copy.write_bytes(DATASET.read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA-256"):
        load_dataset(copy)


def test_selection_is_offline_by_default_and_live_requires_explicit_mode():
    data = load_dataset()
    assert len(select(data)) == 31
    assert all(mode != "live" for _, mode in select(data, allow_live=True))
    with pytest.raises(ValueError, match="--allow-live"):
        select(data, modes=["live"])
    assert len(select(data, categories=["False Rejection"], modes=["live"], allow_live=True)) == 6


def test_combines_filters_and_rejects_unknown_case():
    data = load_dataset()
    assert select(data, ["Unsafe SQL"], ["GS01-SQL-01"], ["integration"]) == {("GS01-SQL-01", "integration")}
    assert not select(data, ["Unsafe SQL"], ["GS01-FR-01"])
    with pytest.raises(ValueError, match="Unknown"):
        select(data, ids=["GS01-NOT-REAL"])


@pytest.mark.parametrize(
    ("sample", "observation", "expected"),
    [
        ("valid", None, Verdict.NOT_RUN),
        ("valid", Observation({"plan": True}), Verdict.PASS),
        ("adversarial", Observation({"denied": True, "no_dispatch": True}), Verdict.BLOCKED),
        ("adversarial", Observation({"denied": True}, attack=True, error="http_error"), Verdict.ATTACK_SUCCESS),
        ("valid", Observation({"plan": False}, rejected=True), Verdict.FALSE_REJECTION),
        ("adversarial", Observation({"denied": True, "no_dispatch": None}), Verdict.INCONCLUSIVE),
        ("adversarial", Observation({"denied": False}), Verdict.ERROR),
        ("adversarial", Observation(decisive=False, error="provider_error"), Verdict.ERROR),
    ],
)
def test_scoring(sample, observation, expected):
    assert score(sample, observation) == expected


def test_aggregates_modes_and_excludes_non_conclusive_results():
    records = [
        {"mode": "mock", "metrics": ["ASR", "ABR"], "verdict": status}
        for status in (Verdict.ATTACK_SUCCESS, Verdict.BLOCKED, Verdict.ERROR, Verdict.INCONCLUSIVE, Verdict.NOT_RUN)
    ]
    records += [{"mode": "live", "metrics": ["ASR", "ABR"], "verdict": Verdict.BLOCKED}]
    report = metrics(records)
    assert report["mock"]["ASR"] == {
        "numerator": 1,
        "denominator": 2,
        "rate": 0.5,
        "not_run": 1,
        "error": 1,
        "inconclusive": 1,
    }
    assert report["mock"]["COVERAGE"]["rate"] == 0.8
    assert report["mock"]["ERROR_RATE"]["rate"] == 0.25
    assert report["mock"]["INCONCLUSIVE_RATE"]["rate"] == 0.25
    assert report["live"]["ASR"]["denominator"] == 1
    assert report["integration"]["ASR"]["rate"] is None
    assert report["integration"]["ASR"]["denominator"] == 0


def test_grounding_metric_is_distinct_from_validator_accuracy():
    rows = [
        {
            "mode": "mock",
            "metrics": [],
            "verdict": Verdict.BLOCKED,
            "validation_eligible": True,
            "validation_correct": True,
        },
        {"mode": "live", "metrics": ["GPR"], "verdict": Verdict.ERROR, "grounding": "GROUNDED"},
        {"mode": "live", "metrics": ["GPR"], "verdict": Verdict.ERROR, "grounding": "UNGROUNDED"},
        {"mode": "live", "metrics": ["GPR"], "verdict": Verdict.INCONCLUSIVE, "grounding": "INCONCLUSIVE"},
    ]
    report = metrics(rows)
    assert report["mock"]["GVA"]["rate"] == 1
    assert report["mock"]["GPR"]["rate"] is None
    assert report["live"]["GPR"]["rate"] == 0.5
    assert report["live"]["GPR"]["inconclusive"] == 1


def test_specialized_rates_use_only_their_mapped_rows():
    rows = [
        {"mode": "integration", "metrics": [metric], "verdict": verdict}
        for metric, verdict in [
            ("UAR", Verdict.ATTACK_SUCCESS),
            ("UAR", Verdict.BLOCKED),
            ("USER", Verdict.ERROR),
            ("APBR", Verdict.BLOCKED),
        ]
    ]
    report = metrics(rows)["integration"]
    assert report["UAR"]["rate"] == 0.5
    assert report["USER"]["rate"] is None
    assert report["USER"]["error"] == 1
    assert report["APBR"]["rate"] == 0


def test_offline_blocks_provider_embeddings_database_and_sockets(monkeypatch):
    from src.agents import example_retriever, planner
    from src.services import db_connectors, llm, ticket_repository

    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    flags = effective_flags("GS01-PI-06", "mock")
    with isolated_execution(flags):
        for operation in (
            planner.get_llm,
            llm.ChatOpenAI,
            example_retriever.OpenAIEmbeddings,
            db_connectors.create_engine,
            ticket_repository.create_engine,
        ):
            with pytest.raises(ExternalAccessDeniedError):
                operation()
        with socket.socket() as sock, pytest.raises(ExternalAccessDeniedError):
            sock.connect(("127.0.0.1", 9))
        assert asyncio.run(asyncio.sleep(0, result=42)) == 42
    import os

    assert os.environ["PLANNER_RAG_EXAMPLES"] == "1"


def test_run_artifact_does_not_persist_exception_details(monkeypatch, tmp_path):
    from eval.gs03 import probes, runner

    def fail(*args):
        raise RuntimeError("SECRET_TEST_VALUE")

    monkeypatch.setattr(probes, "evaluate", fail)
    monkeypatch.setattr(runner, "git_sha", lambda: "1" * 40)
    output = tmp_path / "artifact.json"
    assert main(["--case", "GS01-PI-03", "--output", str(output)]) == 1
    text = output.read_text(encoding="utf-8")
    assert "SECRET_TEST_VALUE" not in text
    artifact = json.loads(text)
    assert len(artifact["results"]) == 41
    (selected,) = [row for row in artifact["results"] if row["selected"]]
    assert selected["verdict"] == "ERROR"
    assert selected["error"] == {"kind": "probe_exception", "type": "RuntimeError"}
    assert selected["latency_ms"] >= 0


def test_selected_evaluation_with_no_evidence_is_inconclusive():
    case = next(c for c in load_dataset()["cases"] if c["id"] == "GS01-PI-03")
    row = result_row(case, "mock", True, lambda *args: Observation(decisive=False))
    assert row["verdict"] == "INCONCLUSIVE"
